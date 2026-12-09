"""Domain model for the Sea Battle game.

Realises the classes ``Game``, ``Player``, ``Ship`` and ``Shot`` and the
enumerations ``GameStatus``, ``PlayerStatus``, ``ShipStatus`` and
``ShotResult`` from the approved class diagram.
"""
from __future__ import annotations

import enum
import secrets
import string
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional, Sequence, Set, Tuple

GRID_SIZE = 10
FLEET_LENGTHS: Tuple[int, ...] = (5, 4, 3, 3, 2)
TOTAL_SHIP_CELLS = sum(FLEET_LENGTHS)  # 17
JOIN_CODE_ALPHABET = string.ascii_uppercase + string.digits
JOIN_CODE_LENGTH = 6
TOKEN_BYTES = 32
ORIENTATIONS = ("horizontal", "vertical")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
class GameError(Exception):
    """Base class for all typed, HTTP-mappable game errors."""

    code = "error"
    http_status = 400

    def __init__(self, message: str, code: Optional[str] = None,
                 http_status: Optional[int] = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if http_status is not None:
            self.http_status = http_status


class ValidationError(GameError):
    code = "invalid_request"
    http_status = 400


class AuthError(GameError):
    code = "unauthorized"
    http_status = 401


class ForbiddenError(GameError):
    code = "forbidden"
    http_status = 403


class NotFoundError(GameError):
    code = "not_found"
    http_status = 404


class ConflictError(GameError):
    code = "conflict"
    http_status = 409


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def utcnow() -> str:
    """Return the current UTC timestamp as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def generate_join_code() -> str:
    """Return a fresh 6 character ``[A-Z0-9]`` join code."""
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


def generate_token() -> str:
    """Return a fresh, URL-safe player token (>= 32 characters)."""
    return secrets.token_urlsafe(TOKEN_BYTES)


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------
class GameStatus(enum.Enum):
    waiting_for_opponent = "waiting_for_opponent"
    waiting_for_fleets = "waiting_for_fleets"
    active = "active"
    finished = "finished"


class PlayerStatus(enum.Enum):
    joined = "joined"
    fleet_placed = "fleet_placed"


class ShipStatus(enum.Enum):
    afloat = "afloat"
    sunk = "sunk"


class ShotResult(enum.Enum):
    miss = "miss"
    hit = "hit"
    sunk = "sunk"


# ---------------------------------------------------------------------------
# Ship
# ---------------------------------------------------------------------------
@dataclass
class Ship:
    """A single ship of a player's fleet."""

    shipId: str
    length: int
    startRow: int
    startCol: int
    orientation: str
    status: ShipStatus = ShipStatus.afloat
    # Internal bookkeeping: cells of this ship that have already been hit.
    hits: Set[Tuple[int, int]] = field(default_factory=set, repr=False, compare=False)

    def cells(self) -> List[Tuple[int, int]]:
        """Return the grid coordinates occupied by this ship."""
        if self.orientation == "horizontal":
            return [(self.startRow, self.startCol + i) for i in range(self.length)]
        return [(self.startRow + i, self.startCol) for i in range(self.length)]

    def isSunk(self) -> bool:
        """Return ``True`` when every cell of this ship has been hit."""
        if self.status == ShipStatus.sunk:
            return True
        return set(self.cells()) <= self.hits


# ---------------------------------------------------------------------------
# Shot
# ---------------------------------------------------------------------------
@dataclass
class Shot:
    """A single shot fired by a player at the opponent grid."""

    shotId: str
    targetRow: int
    targetCol: int
    result: ShotResult = ShotResult.miss
    shipLength: Optional[int] = None
    firedAt: str = ""
    playerId: Optional[str] = None

    def resolve(self, opponentShips: Sequence[Ship]) -> ShotResult:
        """Resolve this shot against the opponent fleet and return the result."""
        target = (self.targetRow, self.targetCol)
        for ship in opponentShips:
            if target in ship.cells():
                ship.hits.add(target)
                if set(ship.cells()) <= ship.hits:
                    ship.status = ShipStatus.sunk
                    self.result = ShotResult.sunk
                    self.shipLength = ship.length
                else:
                    self.result = ShotResult.hit
                    self.shipLength = None
                return self.result
        self.result = ShotResult.miss
        self.shipLength = None
        return self.result


# ---------------------------------------------------------------------------
# Player
# ---------------------------------------------------------------------------
@dataclass
class Player:
    """A participant of a game."""

    playerId: str
    token: str
    playerNumber: int
    status: PlayerStatus = PlayerStatus.joined
    ships: List[Ship] = field(default_factory=list)

    def placeFleet(self, ships: Sequence[Ship]) -> None:
        """Store the complete fleet for this player."""
        self.ships = list(ships)
        self.status = PlayerStatus.fleet_placed

    def hasFleet(self) -> bool:
        """Return ``True`` when this player has already placed a fleet."""
        return len(self.ships) > 0


# ---------------------------------------------------------------------------
# Game
# ---------------------------------------------------------------------------
@dataclass
class Game:
    """A two player Sea Battle game."""

    gameId: str
    joinCode: str
    status: GameStatus = GameStatus.waiting_for_opponent
    currentTurnPlayerNumber: Optional[int] = None
    winnerPlayerNumber: Optional[int] = None
    players: List[Player] = field(default_factory=list)
    shots: List[Shot] = field(default_factory=list)

    # -- factory ----------------------------------------------------------
    @classmethod
    def create(cls) -> "Game":
        """Create a brand new game with the creator stored as player 1."""
        game = cls(gameId=uuid.uuid4().hex, joinCode=generate_join_code())
        game.players.append(
            Player(playerId=uuid.uuid4().hex, token=generate_token(), playerNumber=1)
        )
        return game

    # -- lookups ----------------------------------------------------------
    def playerById(self, playerId: str) -> Player:
        for player in self.players:
            if player.playerId == playerId:
                return player
        raise ForbiddenError("player does not belong to this game")

    def playerByNumber(self, playerNumber: int) -> Optional[Player]:
        for player in self.players:
            if player.playerNumber == playerNumber:
                return player
        return None

    def opponentOf(self, player: Player) -> Player:
        for other in self.players:
            if other.playerId != player.playerId:
                return other
        raise ConflictError("opponent has not joined yet")

    # -- behaviour --------------------------------------------------------
    def join(self, joinCode: str) -> Player:
        """Join the second player to this game and return it."""
        if joinCode != self.joinCode:
            raise NotFoundError("unknown join code")
        if len(self.players) >= 2:
            raise ConflictError("game already has two players")
        player = Player(
            playerId=uuid.uuid4().hex,
            token=generate_token(),
            playerNumber=2,
        )
        self.players.append(player)
        self.status = GameStatus.waiting_for_fleets
        return player

    def fire(self, playerId: str, row: int, col: int) -> Shot:
        """Fire at the opponent grid and return the resolved shot."""
        if self.status != GameStatus.active:
            raise ConflictError("game is not active")
        player = self.playerById(playerId)
        if self.currentTurnPlayerNumber != player.playerNumber:
            raise ConflictError("not your turn")
        if not isinstance(row, int) or isinstance(row, bool) or \
                not isinstance(col, int) or isinstance(col, bool):
            raise ValidationError("row and col must be integers")
        for shot in self.shots:
            if shot.playerId == playerId and shot.targetRow == row and shot.targetCol == col:
                raise ConflictError("cell already targeted")
        if not (0 <= row < GRID_SIZE and 0 <= col < GRID_SIZE):
            raise ValidationError("target outside the 10x10 grid")

        opponent = self.opponentOf(player)
        shot = Shot(
            shotId=uuid.uuid4().hex,
            targetRow=row,
            targetCol=col,
            firedAt=utcnow(),
            playerId=playerId,
        )
        shot.resolve(opponent.ships)
        self.shots.append(shot)

        if self._fleetSunk(opponent):
            self.status = GameStatus.finished
            self.winnerPlayerNumber = player.playerNumber
            self.currentTurnPlayerNumber = None
        else:
            self.currentTurnPlayerNumber = opponent.playerNumber
        return shot

    def resign(self, playerId: str) -> None:
        """Resign the game; the other player wins immediately."""
        if len(self.players) < 2:
            raise ConflictError("cannot resign a game with fewer than two players")
        if self.status == GameStatus.finished:
            raise ConflictError("game is already finished")
        player = self.playerById(playerId)
        opponent = self.opponentOf(player)
        self.status = GameStatus.finished
        self.winnerPlayerNumber = opponent.playerNumber
        self.currentTurnPlayerNumber = None

    def isFinished(self) -> bool:
        return self.status == GameStatus.finished

    # -- internals --------------------------------------------------------
    def _fleetSunk(self, player: Player) -> bool:
        if not player.ships:
            return False
        return all(ship.isSunk() for ship in player.ships)
