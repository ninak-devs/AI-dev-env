"""SQLite persistence layer for the Sea Battle domain model."""
from __future__ import annotations

import contextlib
import sqlite3
import threading
from typing import Iterator, List, Optional

from .models import (
    Game,
    GameStatus,
    Player,
    PlayerStatus,
    Ship,
    ShipStatus,
    Shot,
    ShotResult,
)

SCHEMA_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS games (
        game_id                    TEXT PRIMARY KEY,
        join_code                  TEXT NOT NULL UNIQUE,
        status                     TEXT NOT NULL,
        current_turn_player_number INTEGER,
        winner_player_number       INTEGER
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS players (
        player_id     TEXT PRIMARY KEY,
        game_id       TEXT NOT NULL REFERENCES games(game_id),
        token         TEXT NOT NULL UNIQUE,
        player_number INTEGER NOT NULL,
        status        TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS ships (
        ship_id     TEXT PRIMARY KEY,
        player_id   TEXT NOT NULL REFERENCES players(player_id),
        length      INTEGER NOT NULL,
        start_row   INTEGER NOT NULL,
        start_col   INTEGER NOT NULL,
        orientation TEXT NOT NULL,
        status      TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS shots (
        shot_id     TEXT PRIMARY KEY,
        game_id     TEXT NOT NULL REFERENCES games(game_id),
        player_id   TEXT NOT NULL REFERENCES players(player_id),
        target_row  INTEGER NOT NULL,
        target_col  INTEGER NOT NULL,
        result      TEXT NOT NULL,
        ship_length INTEGER,
        fired_at    TEXT NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_players_game ON players(game_id)",
    "CREATE INDEX IF NOT EXISTS idx_ships_player ON ships(player_id)",
    "CREATE INDEX IF NOT EXISTS idx_shots_game ON shots(game_id)",
)


class GameRepository:
    """Stores and reconstructs every game in a local SQLite file.

    A single connection guarded by a re-entrant lock is used so that every
    mutating action is serialised.  Mutating actions additionally run inside
    ``BEGIN IMMEDIATE`` transactions (see :meth:`transaction`).
    """

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            db_path, check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._init_schema()

    # -- connection management -------------------------------------------
    def _init_schema(self) -> None:
        with self._lock:
            for statement in SCHEMA_STATEMENTS:
                self._conn.execute(statement)

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Run a block inside one serialised ``BEGIN IMMEDIATE`` transaction."""
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    @contextlib.contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        """Run a read-only block while holding the connection lock."""
        with self._lock:
            yield self._conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # -- writes -----------------------------------------------------------
    def insert_game(self, conn: sqlite3.Connection, game: Game) -> None:
        conn.execute(
            "INSERT INTO games (game_id, join_code, status, current_turn_player_number,"
            " winner_player_number) VALUES (?, ?, ?, ?, ?)",
            (
                game.gameId,
                game.joinCode,
                game.status.value,
                game.currentTurnPlayerNumber,
                game.winnerPlayerNumber,
            ),
        )

    def update_game(self, conn: sqlite3.Connection, game: Game) -> None:
        conn.execute(
            "UPDATE games SET status = ?, current_turn_player_number = ?,"
            " winner_player_number = ? WHERE game_id = ?",
            (
                game.status.value,
                game.currentTurnPlayerNumber,
                game.winnerPlayerNumber,
                game.gameId,
            ),
        )

    def insert_player(self, conn: sqlite3.Connection, game_id: str, player: Player) -> None:
        conn.execute(
            "INSERT INTO players (player_id, game_id, token, player_number, status)"
            " VALUES (?, ?, ?, ?, ?)",
            (
                player.playerId,
                game_id,
                player.token,
                player.playerNumber,
                player.status.value,
            ),
        )

    def update_player(self, conn: sqlite3.Connection, player: Player) -> None:
        conn.execute(
            "UPDATE players SET status = ? WHERE player_id = ?",
            (player.status.value, player.playerId),
        )

    def insert_ships(self, conn: sqlite3.Connection, player_id: str, ships: List[Ship]) -> None:
        conn.executemany(
            "INSERT INTO ships (ship_id, player_id, length, start_row, start_col,"
            " orientation, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    ship.shipId,
                    player_id,
                    ship.length,
                    ship.startRow,
                    ship.startCol,
                    ship.orientation,
                    ship.status.value,
                )
                for ship in ships
            ],
        )

    def update_ship(self, conn: sqlite3.Connection, ship: Ship) -> None:
        conn.execute(
            "UPDATE ships SET status = ? WHERE ship_id = ?",
            (ship.status.value, ship.shipId),
        )

    def insert_shot(self, conn: sqlite3.Connection, game_id: str, shot: Shot) -> None:
        conn.execute(
            "INSERT INTO shots (shot_id, game_id, player_id, target_row, target_col,"
            " result, ship_length, fired_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                shot.shotId,
                game_id,
                shot.playerId,
                shot.targetRow,
                shot.targetCol,
                shot.result.value,
                shot.shipLength,
                shot.firedAt,
            ),
        )

    # -- reads ------------------------------------------------------------
    def join_code_exists(self, conn: sqlite3.Connection, join_code: str) -> bool:
        row = conn.execute(
            "SELECT 1 FROM games WHERE join_code = ?", (join_code,)
        ).fetchone()
        return row is not None

    def find_game_by_join_code(self, conn: sqlite3.Connection, join_code: str) -> Optional[Game]:
        row = conn.execute(
            "SELECT game_id FROM games WHERE join_code = ?", (join_code,)
        ).fetchone()
        if row is None:
            return None
        return self.load_game(conn, row["game_id"])

    def load_game(self, conn: sqlite3.Connection, game_id: str) -> Optional[Game]:
        row = conn.execute(
            "SELECT * FROM games WHERE game_id = ?", (game_id,)
        ).fetchone()
        if row is None:
            return None

        game = Game(
            gameId=row["game_id"],
            joinCode=row["join_code"],
            status=GameStatus(row["status"]),
            currentTurnPlayerNumber=row["current_turn_player_number"],
            winnerPlayerNumber=row["winner_player_number"],
        )

        player_rows = conn.execute(
            "SELECT * FROM players WHERE game_id = ? ORDER BY player_number", (game_id,)
        ).fetchall()
        for prow in player_rows:
            player = Player(
                playerId=prow["player_id"],
                token=prow["token"],
                playerNumber=prow["player_number"],
                status=PlayerStatus(prow["status"]),
            )
            ship_rows = conn.execute(
                "SELECT * FROM ships WHERE player_id = ? ORDER BY length DESC",
                (player.playerId,),
            ).fetchall()
            for srow in ship_rows:
                player.ships.append(
                    Ship(
                        shipId=srow["ship_id"],
                        length=srow["length"],
                        startRow=srow["start_row"],
                        startCol=srow["start_col"],
                        orientation=srow["orientation"],
                        status=ShipStatus(srow["status"]),
                    )
                )
            game.players.append(player)

        shot_rows = conn.execute(
            "SELECT * FROM shots WHERE game_id = ? ORDER BY fired_at, rowid", (game_id,)
        ).fetchall()
        for srow in shot_rows:
            game.shots.append(
                Shot(
                    shotId=srow["shot_id"],
                    targetRow=srow["target_row"],
                    targetCol=srow["target_col"],
                    result=ShotResult(srow["result"]),
                    shipLength=srow["ship_length"],
                    firedAt=srow["fired_at"],
                    playerId=srow["player_id"],
                )
            )

        # Reconstruct per-ship hit bookkeeping from the shot history.
        for player in game.players:
            incoming = {
                (shot.targetRow, shot.targetCol)
                for shot in game.shots
                if shot.playerId != player.playerId
            }
            for ship in player.ships:
                ship.hits = {cell for cell in ship.cells() if cell in incoming}
                if set(ship.cells()) <= ship.hits:
                    ship.status = ShipStatus.sunk

        return game
