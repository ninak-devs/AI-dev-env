"""Business logic for the Sea Battle game."""
from __future__ import annotations

import secrets
import uuid
from typing import Any, Dict, List, Optional, Sequence

from .models import (
    FLEET_LENGTHS,
    GRID_SIZE,
    ORIENTATIONS,
    ConflictError,
    Game,
    GameStatus,
    NotFoundError,
    Player,
    Ship,
    ValidationError,
    AuthError,
)
from .repository import GameRepository


def _as_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer")
    return value


def _pick(item: Dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in item:
            return item[name]
    return None


class FleetValidator:
    """Validates a complete fleet submission (all-or-nothing)."""

    @staticmethod
    def validate(payload: Any) -> List[Ship]:
        if not isinstance(payload, list):
            raise ValidationError("fleet must be a list of five ships")
        if len(payload) != len(FLEET_LENGTHS):
            raise ValidationError("fleet must contain exactly five ships")

        ships: List[Ship] = []
        for index, item in enumerate(payload):
            if not isinstance(item, dict):
                raise ValidationError(f"ship {index + 1} must be an object")

            length = _as_int(_pick(item, "length"), f"ship {index + 1} length")
            start_row = _as_int(
                _pick(item, "start_row", "startRow"), f"ship {index + 1} start_row"
            )
            start_col = _as_int(
                _pick(item, "start_col", "startCol"), f"ship {index + 1} start_col"
            )
            orientation = _pick(item, "orientation")
            if orientation not in ORIENTATIONS:
                raise ValidationError(
                    f"ship {index + 1} orientation must be 'horizontal' or 'vertical'"
                )
            if not (0 <= start_row < GRID_SIZE and 0 <= start_col < GRID_SIZE):
                raise ValidationError(f"ship {index + 1} start cell is outside the grid")

            ship = Ship(
                shipId=uuid.uuid4().hex,
                length=length,
                startRow=start_row,
                startCol=start_col,
                orientation=orientation,
            )
            for row, col in ship.cells():
                if not (0 <= row < GRID_SIZE and 0 <= col < GRID_SIZE):
                    raise ValidationError(f"ship {index + 1} extends outside the grid")
            ships.append(ship)

        if sorted(ship.length for ship in ships) != sorted(FLEET_LENGTHS):
            raise ValidationError("fleet must have ship lengths 5, 4, 3, 3 and 2")

        occupied = set()
        for ship in ships:
            for cell in ship.cells():
                if cell in occupied:
                    raise ValidationError("ships may not overlap")
                occupied.add(cell)

        return ships


class TokenAuthenticator:
    """Resolves a player token to the owning player of a game."""

    @staticmethod
    def authenticate(game: Game, token: Optional[str]) -> Player:
        if not token or not isinstance(token, str):
            raise AuthError("missing player token")
        for player in game.players:
            if secrets.compare_digest(player.token, token):
                return player
        raise AuthError("invalid player token")


class BattleResolver:
    """Resolves a shot against the opponent fleet."""

    @staticmethod
    def resolve(shot, opponent_ships: Sequence[Ship]):
        return shot.resolve(opponent_ships)


class GameService:
    """Application service coordinating validation, transactions and views."""

    def __init__(self, repository: GameRepository) -> None:
        self.repository = repository
        self.validator = FleetValidator()
        self.authenticator = TokenAuthenticator()
        self.resolver = BattleResolver()

    # -- commands ---------------------------------------------------------
    def create_game(self) -> Dict[str, Any]:
        with self.repository.transaction() as conn:
            game = None
            for _ in range(50):
                candidate = Game.create()
                if not self.repository.join_code_exists(conn, candidate.joinCode):
                    game = candidate
                    break
            if game is None:
                raise ConflictError("could not allocate a unique join code")
            self.repository.insert_game(conn, game)
            self.repository.insert_player(conn, game.gameId, game.players[0])

        creator = game.players[0]
        return {
            "game_id": game.gameId,
            "join_code": game.joinCode,
            "player_token": creator.token,
            "player_number": creator.playerNumber,
            "status": game.status.value,
        }

    def join_game(self, join_code: str) -> Dict[str, Any]:
        if not isinstance(join_code, str) or not join_code.strip():
            raise ValidationError("join code is required")
        code = join_code.strip().upper()

        with self.repository.transaction() as conn:
            game = self.repository.find_game_by_join_code(conn, code)
            if game is None:
                raise NotFoundError("unknown join code")
            player = game.join(code)
            self.repository.insert_player(conn, game.gameId, player)
            self.repository.update_game(conn, game)

        return {
            "game_id": game.gameId,
            "player_token": player.token,
            "player_number": player.playerNumber,
            "status": game.status.value,
        }

    def place_fleet(self, game_id: str, token: Optional[str], payload: Any) -> Dict[str, Any]:
        with self.repository.transaction() as conn:
            game = self.repository.load_game(conn, game_id)
            if game is None:
                raise NotFoundError("unknown game")
            player = self.authenticator.authenticate(game, token)

            if player.hasFleet():
                raise ConflictError("fleet already placed")
            if game.status not in (GameStatus.waiting_for_opponent, GameStatus.waiting_for_fleets):
                raise ConflictError("fleets cannot be placed now")

            ships = self.validator.validate(payload)
            player.placeFleet(ships)
            self.repository.insert_ships(conn, player.playerId, ships)
            self.repository.update_player(conn, player)

            if len(game.players) == 2 and all(p.hasFleet() for p in game.players):
                game.status = GameStatus.active
                game.currentTurnPlayerNumber = 1
            self.repository.update_game(conn, game)

        return {
            "status": game.status.value,
            "current_turn": game.currentTurnPlayerNumber,
            "ships_placed": len(player.ships),
        }

    def fire(self, game_id: str, token: Optional[str], row: Any, col: Any) -> Dict[str, Any]:
        with self.repository.transaction() as conn:
            game = self.repository.load_game(conn, game_id)
            if game is None:
                raise NotFoundError("unknown game")
            player = self.authenticator.authenticate(game, token)

            shot = game.fire(player.playerId, row, col)
            self.repository.insert_shot(conn, game.gameId, shot)
            for participant in game.players:
                for ship in participant.ships:
                    self.repository.update_ship(conn, ship)
            self.repository.update_game(conn, game)

        return {
            "row": shot.targetRow,
            "col": shot.targetCol,
            "result": shot.result.value,
            "ship_length": shot.shipLength,
            "status": game.status.value,
            "current_turn": game.currentTurnPlayerNumber,
            "winner": game.winnerPlayerNumber,
            "game_over": game.status == GameStatus.finished,
        }

    def resign(self, game_id: str, token: Optional[str]) -> Dict[str, Any]:
        with self.repository.transaction() as conn:
            game = self.repository.load_game(conn, game_id)
            if game is None:
                raise NotFoundError("unknown game")
            player = self.authenticator.authenticate(game, token)
            game.resign(player.playerId)
            self.repository.update_game(conn, game)

        return {
            "status": game.status.value,
            "winner": game.winnerPlayerNumber,
        }

    # -- queries ----------------------------------------------------------
    def state(self, game_id: str, token: Optional[str]) -> Dict[str, Any]:
        with self.repository.read() as conn:
            game = self.repository.load_game(conn, game_id)
            if game is None:
                raise NotFoundError("unknown game")
            player = self.authenticator.authenticate(game, token)
            opponent = None
            for other in game.players:
                if other.playerId != player.playerId:
                    opponent = other
                    break

            own_shots = [s for s in game.shots if s.playerId == player.playerId]
            incoming = [s for s in game.shots if s.playerId != player.playerId]

            sunk_enemy_cells: List[List[int]] = []
            if opponent is not None:
                for ship in opponent.ships:
                    if ship.isSunk():
                        for row, col in ship.cells():
                            sunk_enemy_cells.append([row, col])

            return {
                "game_id": game.gameId,
                "join_code": game.joinCode,
                "status": game.status.value,
                "current_turn": game.currentTurnPlayerNumber,
                "winner": game.winnerPlayerNumber,
                "your_player_number": player.playerNumber,
                "your_turn": (
                    game.status == GameStatus.active
                    and game.currentTurnPlayerNumber == player.playerNumber
                ),
                "players_joined": len(game.players),
                "opponent_has_fleet": bool(opponent and opponent.hasFleet()),
                "your_fleet": [self._ship_view(ship) for ship in player.ships],
                "your_shots": [self._shot_view(shot) for shot in own_shots],
                "opponent_shots": [
                    {
                        "row": shot.targetRow,
                        "col": shot.targetCol,
                        "result": shot.result.value,
                        "ship_length": shot.shipLength,
                    }
                    for shot in incoming
                ],
                "sunk_enemy_cells": sunk_enemy_cells,
            }

    # -- view helpers -----------------------------------------------------
    @staticmethod
    def _ship_view(ship: Ship) -> Dict[str, Any]:
        return {
            "ship_id": ship.shipId,
            "length": ship.length,
            "start_row": ship.startRow,
            "start_col": ship.startCol,
            "orientation": ship.orientation,
            "status": ship.status.value,
            "cells": [[row, col] for row, col in ship.cells()],
        }

    @staticmethod
    def _shot_view(shot) -> Dict[str, Any]:
        return {
            "shot_id": shot.shotId,
            "row": shot.targetRow,
            "col": shot.targetCol,
            "result": shot.result.value,
            "ship_length": shot.shipLength,
            "fired_at": shot.firedAt,
        }
