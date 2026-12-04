from __future__ import annotations

from datetime import datetime, timedelta, timezone

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    iso_utc,
    parse_json,
    post_booking,
    request,
)


def test_cancel_future_booking(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=1, hour=10)
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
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


def test_cancelled_slot_can_be_rebooked(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=1, hour=11)
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
    booking_id = parse_json(body)["id"]

    status, _h, _b = request(
        "DELETE", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 204

    status, _h, _b = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201


def test_cancel_started_booking_conflict(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    past = (datetime.now(timezone.utc) - timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    booking_id = api.adapter.execute(
        "INSERT INTO bookings (staff_id, room_id, slot_start) VALUES (?, ?, ?)",
        (staff_id, room_id, iso_utc(past)),
    )

    status, headers, body = request(
        "DELETE", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 409
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)

    status, _h, _b = request(
        "GET", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 200


def test_cancel_unknown_booking_404(api):
    status, headers, body = request(
        "DELETE", api.base_url + "/bookings/999999"
    )
    assert status == 404
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)
