from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Sequence

from .models import Booking, ConflictError, Room, Staff


SCHEMA = """
CREATE TABLE IF NOT EXISTS staff (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id INTEGER REFERENCES staff(id) ON DELETE SET NULL,
    room_id INTEGER NOT NULL REFERENCES rooms(id),
    slot_start TEXT NOT NULL,
    UNIQUE (room_id, slot_start)
);
"""


class SqliteAdapter:
    """Thin wrapper around sqlite3 that opens one connection per operation."""

    def __init__(self, db_path: str) -> None:
        if not isinstance(db_path, str) or not db_path.strip():
            raise ValueError("db_path must be a non-empty string")
        self.db_path = db_path
        parent = os.path.dirname(os.path.abspath(db_path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        conn = self._connect()
        try:
            cursor = conn.execute(sql, tuple(params))
            return cursor.fetchall()
        finally:
            conn.close()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        conn = self._connect()
        try:
            cursor = conn.execute(sql, tuple(params))
            conn.commit()
            return int(cursor.lastrowid or 0)
        finally:
            conn.close()


class BookingRepository:
    """Persistence gateway for staff, rooms and bookings."""

    def __init__(self, adapter: SqliteAdapter) -> None:
        self.adapter = adapter

    # ------------------------------------------------------------------ staff
    def insertStaff(self, email: str) -> Staff:
        new_id = self.adapter.execute("INSERT INTO staff (email) VALUES (?)", (email,))
        return Staff(id=new_id, email=email)

    def findStaff(self, staffId: int) -> Staff | None:
        rows = self.adapter.query("SELECT id, email FROM staff WHERE id = ?", (staffId,))
        if not rows:
            return None
        row = rows[0]
        return Staff(id=int(row["id"]), email=str(row["email"]))

    def deleteStaff(self, staffId: int) -> None:
        self.adapter.execute(
            "UPDATE bookings SET staff_id = NULL WHERE staff_id = ?", (staffId,)
        )
        self.adapter.execute("DELETE FROM staff WHERE id = ?", (staffId,))

    def hasFutureBookings(self, staffId: int, now: datetime) -> bool:
        reference = now.astimezone(timezone.utc).isoformat()
        rows = self.adapter.query(
            "SELECT COUNT(*) AS total FROM bookings WHERE staff_id = ? AND slot_start > ?",
            (staffId, reference),
        )
        return bool(rows) and int(rows[0]["total"]) > 0

    # ------------------------------------------------------------------ rooms
    def insertRoom(self, name: str) -> Room:
        new_id = self.adapter.execute("INSERT INTO rooms (name) VALUES (?)", (name,))
        return Room(id=new_id, name=name)

    def findRoom(self, roomId: int) -> Room | None:
        rows = self.adapter.query("SELECT id, name FROM rooms WHERE id = ?", (roomId,))
        if not rows:
            return None
        row = rows[0]
        return Room(id=int(row["id"]), name=str(row["name"]))

    def listRooms(self) -> list[Room]:
        rows = self.adapter.query("SELECT id, name FROM rooms ORDER BY id ASC")
        return [Room(id=int(row["id"]), name=str(row["name"])) for row in rows]

    # --------------------------------------------------------------- bookings
    def insertBooking(self, staffId: int, roomId: int, slotStart: datetime) -> Booking:
        slot = slotStart.astimezone(timezone.utc)
        try:
            new_id = self.adapter.execute(
                "INSERT INTO bookings (staff_id, room_id, slot_start) VALUES (?, ?, ?)",
                (staffId, roomId, slot.isoformat()),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError("the room is already booked for that slot") from exc
        return Booking(id=new_id, slotStart=slot, staff_id=staffId, room_id=roomId)

    def getBooking(self, bookingId: int) -> Booking | None:
        rows = self.adapter.query(
            "SELECT id, staff_id, room_id, slot_start FROM bookings WHERE id = ?",
            (bookingId,),
        )
        if not rows:
            return None
        return self._rowToBooking(rows[0])

    def deleteBooking(self, bookingId: int) -> None:
        self.adapter.execute("DELETE FROM bookings WHERE id = ?", (bookingId,))

    def listBookings(
        self, roomId: int | None = None, date: date | None = None
    ) -> list[Booking]:
        sql = "SELECT id, staff_id, room_id, slot_start FROM bookings"
        clauses: list[str] = []
        params: list[Any] = []
        if roomId is not None:
            clauses.append("room_id = ?")
            params.append(int(roomId))
        if date is not None:
            start = datetime.combine(date, time(0, 0, 0), tzinfo=timezone.utc)
            end = start + timedelta(days=1)
            clauses.append("slot_start >= ? AND slot_start < ?")
            params.append(start.isoformat())
            params.append(end.isoformat())
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY slot_start ASC, id ASC"
        rows = self.adapter.query(sql, params)
        return [self._rowToBooking(row) for row in rows]

    @staticmethod
    def _rowToBooking(row: sqlite3.Row) -> Booking:
        slot = datetime.fromisoformat(str(row["slot_start"]))
        if slot.tzinfo is None:
            slot = slot.replace(tzinfo=timezone.utc)
        raw_staff = row["staff_id"]
        return Booking(
            id=int(row["id"]),
            slotStart=slot.astimezone(timezone.utc),
            staff_id=int(raw_staff) if raw_staff is not None else None,
            room_id=int(row["room_id"]),
        )
