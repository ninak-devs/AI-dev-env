import hashlib, secrets
from dataclasses import dataclass
from datetime import date
from enum import Enum

class RoomStatus(Enum):
    Open = 'Open'
    Closed = 'Closed'

def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()

@dataclass
class Staff:
    id: int | None = None
    name: str = ''
    email: str = ''
    tokenHash: str = ''
    role: str = 'staff'
    def authenticate(self, token: str):
        return self if self.tokenHash and self.tokenHash == hash_token(token) else None
    def issueToken(self) -> str:
        t = secrets.token_urlsafe(32)
        self.tokenHash = hash_token(t)
        return t
    def delete(self) -> None:
        self.id = None

@dataclass
class Room:
    id: int | None = None
    name: str = ''
    status: RoomStatus = RoomStatus.Open
    def rename(self, newName: str) -> None:
        self.name = newName
    def close(self) -> None:
        self.status = RoomStatus.Closed

@dataclass
class Booking:
    id: int | None = None
    bookingDate: date | None = None
    startHour: int = 0
    endHour: int = 0
    roomId: int | None = None
    staffId: int | None = None
    title: str = ''
    def create(self):
        return self
    def cancel(self) -> None:
        self.id = None
    def overlaps(self, other) -> bool:
        return self.bookingDate == other.bookingDate and self.startHour < other.endHour and other.startHour < self.endHour

@dataclass
class BookingConflict:
    code: str = 'ROOM_ALREADY_BOOKED'
    message: str = 'room already booked'
    nextFreeHour: int | None = None

class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, next_free_hour: int | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.next_free_hour = next_free_hour
