from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone


class ValidationError(Exception):
    """Raised when external input fails validation (HTTP 400)."""


class NotFoundError(Exception):
    """Raised when a referenced resource does not exist (HTTP 404)."""


class ConflictError(Exception):
    """Raised when a request conflicts with existing state (HTTP 409)."""


def parse_slot_start(value: str) -> datetime:
    """Parse an ISO-8601 timestamp into a timezone-aware UTC datetime."""
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("slot_start must be an ISO-8601 UTC timestamp string")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError("slot_start is not a valid ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass
class Staff:
    """A staff member. Only the email address is stored as personal data."""

    id: int | None = None
    email: str = ""

    def create(self) -> None:
        """Hook invoked when the record is created (persistence is done by the repository)."""
        return None

    def delete(self) -> None:
        """Remove the personal data held by this instance."""
        self.email = ""


@dataclass
class Room:
    """A meeting room."""

    id: int | None = None
    name: str = ""

    def create(self) -> None:
        """Hook invoked when the record is created (persistence is done by the repository)."""
        return None

    def list(self) -> None:
        """Listing is performed by RoomService.listRooms()."""
        return None


@dataclass
class Booking:
    """One booking of one room for exactly one hourly slot."""

    id: int | None = None
    slotStart: datetime | None = None
    staff_id: int | None = None
    room_id: int | None = None

    def create(self) -> None:
        """Hook invoked when the record is created (persistence is done by the repository)."""
        return None

    def cancel(self) -> None:
        """Hook invoked when the booking is cancelled (persistence is done by the repository)."""
        return None

    def isFuture(self) -> bool:
        """True when the slot starts strictly after the current UTC time."""
        if self.slotStart is None:
            return False
        slot = self.slotStart
        if slot.tzinfo is None:
            slot = slot.replace(tzinfo=timezone.utc)
        return slot.astimezone(timezone.utc) > datetime.now(timezone.utc)


class SlotValidator:
    """Pure validation rules for a booking slot."""

    MAX_DAYS = 30

    @staticmethod
    def isFullHour(slotStart: datetime) -> bool:
        return (
            slotStart.minute == 0
            and slotStart.second == 0
            and slotStart.microsecond == 0
        )

    @staticmethod
    def isFuture(slotStart: datetime, now: datetime | None = None) -> bool:
        reference = now or datetime.now(timezone.utc)
        return slotStart > reference

    @staticmethod
    def isWithin30Days(slotStart: datetime, now: datetime | None = None) -> bool:
        reference = now or datetime.now(timezone.utc)
        return slotStart <= reference + timedelta(days=SlotValidator.MAX_DAYS)
