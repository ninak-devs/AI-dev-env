from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    parse_json,
    post_booking,
    request,
)


def _slot_less_than_two_hours_away():
    """Return a full-hour slot that is safely in the future but less than 2 hours away."""
    now = datetime.now(timezone.utc)
    earliest = now + timedelta(minutes=5)
    target = earliest.replace(minute=0, second=0, microsecond=0)
    if target < earliest:
        target += timedelta(hours=1)
    return target


def test_cancel_booking_within_two_hours_returns_409_and_keeps_booking(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = _slot_less_than_two_hours_away()

    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201, body
    booking_id = parse_json(body)["id"]

    status, headers, body = request(
        "DELETE", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 409
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data, dict)
    assert isinstance(data["error"], str)

    # The booking must still exist and be unchanged.
    status, _h, body = request(
        "GET", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 200
    data = parse_json(body)
    assert data["id"] == booking_id
    assert data["staff_id"] == staff_id
    assert data["room_id"] == room_id
    returned_slot = datetime.fromisoformat(data["slot_start"].replace("Z", "+00:00"))
    assert returned_slot == slot.astimezone(timezone.utc)


def test_cancel_booking_more_than_two_hours_away_succeeds(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=1, hour=10)  # clearly more than 2 hours away

    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201, body
    booking_id = parse_json(body)["id"]

    status, _h, _b = request(
        "DELETE", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 204

    status, _h, body = request(
        "GET", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 404
    assert "error" in parse_json(body)
