from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .models import (
    Booking,
    ConflictError,
    NotFoundError,
    Room,
    SlotValidator,
    Staff,
    ValidationError,
    parse_slot_start,
)
from .repository import BookingRepository


class StaffService:
    """Business logic for staff records."""

    def __init__(self, repository: BookingRepository) -> None:
        self.repository = repository

    def createStaff(self, email: str) -> Staff:
        if not isinstance(email, str) or not email.strip():
            raise ValidationError("email must be a non-empty string")
        return self.repository.insertStaff(email.strip())

    def deleteStaff(self, staffId: int) -> None:
        staff = self.repository.findStaff(staffId)
        if staff is None:
            raise NotFoundError(f"staff {staffId} not found")
        if self.repository.hasFutureBookings(staffId, datetime.now(timezone.utc)):
            raise ConflictError(
                "staff member has future bookings and cannot be deleted"
            )
        self.repository.deleteStaff(staffId)

    def getStaff(self, staffId: int) -> Staff:
        staff = self.repository.findStaff(staffId)
        if staff is None:
            raise NotFoundError(f"staff {staffId} not found")
        return staff


class RoomService:
    """Business logic for meeting rooms."""

    def __init__(self, repository: BookingRepository) -> None:
        self.repository = repository

    def createRoom(self, name: str) -> Room:
        if not isinstance(name, str) or not name.strip():
            raise ValidationError("name must be a non-empty string")
        return self.repository.insertRoom(name.strip())

    def listRooms(self) -> list[Room]:
        return self.repository.listRooms()


class BookingService:
    """Business logic for single hourly bookings."""

    MIN_CANCELLATION_NOTICE = timedelta(hours=2)

    def __init__(
        self, repository: BookingRepository, validator: SlotValidator | None = None
    ) -> None:
        self.repository = repository
        self.validator = validator or SlotValidator()

    def createBooking(
        self, staffId: int, roomId: int, slotStart: datetime | str
    ) -> Booking:
        slot = self._coerceSlot(slotStart)
        if not self.validator.isFullHour(slot):
            raise ValidationError("slot_start must be on a full hour")
        now = datetime.now(timezone.utc)
        if not self.validator.isFuture(slot, now):
            raise ValidationError("slot_start must be in the future")
        if not self.validator.isWithin30Days(slot, now):
            raise ValidationError("slot_start must be at most 30 days in the future")

        staff_id = self._coerceId(staffId, "staff_id")
        room_id = self._coerceId(roomId, "room_id")

        if self.repository.findStaff(staff_id) is None:
            raise NotFoundError(f"staff {staff_id} not found")
        if self.repository.findRoom(room_id) is None:
            raise NotFoundError(f"room {room_id} not found")

        return self.repository.insertBooking(staff_id, room_id, slot)

    def cancelBooking(self, bookingId: int) -> None:
        booking = self.repository.getBooking(bookingId)
        if booking is None:
            raise NotFoundError(f"booking {bookingId} not found")
        if not booking.isFuture():
            raise ConflictError("booking has already started and cannot be cancelled")
        now = datetime.now(timezone.utc)
        slot = booking.slotStart
        if slot is None or slot < now + self.MIN_CANCELLATION_NOTICE:
            raise ConflictError(
                "booking starts in less than 2 hours and cannot be cancelled"
            )
        self.repository.deleteBooking(bookingId)

    def listBookings(
        self, roomId: int | None = None, date: date | None = None
    ) -> list[Booking]:
        return self.repository.listBookings(roomId, date)

    def deleteStaff(self, staffId: int) -> None:
        staff = self.repository.findStaff(staffId)
        if staff is None:
            raise NotFoundError(f"staff {staffId} not found")
        if self.repository.hasFutureBookings(staffId, datetime.now(timezone.utc)):
            raise ConflictError(
                "staff member has future bookings and cannot be deleted"
            )
        self.repository.deleteStaff(staffId)

    @staticmethod
    def _coerceSlot(value: datetime | str) -> datetime:
        if isinstance(value, datetime):
            slot = value
        elif isinstance(value, str):
            slot = parse_slot_start(value)
        else:
            raise ValidationError("slot_start must be an ISO-8601 UTC timestamp")
        if slot.tzinfo is None:
            slot = slot.replace(tzinfo=timezone.utc)
        return slot.astimezone(timezone.utc)

    @staticmethod
    def _coerceId(value: object, field: str) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(f"{field} must be an integer")
        return value
