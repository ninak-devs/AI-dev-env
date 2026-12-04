from __future__ import annotations

import threading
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


def test_create_valid_booking(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot()
    status, headers, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data["id"], int)
    assert data["staff_id"] == staff_id
    assert data["room_id"] == room_id
    assert "slot_start" in data


def test_booking_not_full_hour_minutes(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot().replace(minute=15)
    status, headers, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 400
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_booking_not_full_hour_seconds(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot().replace(second=30)
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 400
    assert "error" in parse_json(body)


def test_booking_in_past_rejected(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(
        minute=0, second=0, microsecond=0
    )
    status, _h, body = post_booking(api.base_url, staff_id, room_id, past)
    assert status == 400
    assert "error" in parse_json(body)


def test_booking_beyond_30_days_rejected(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=31, hour=10)
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 400
    assert "error" in parse_json(body)


def test_booking_unknown_staff_404(api):
    room_id = create_room(api.base_url)
    status, headers, body = post_booking(
        api.base_url, 999999, room_id, future_slot()
    )
    assert status == 404
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_booking_unknown_room_404(api):
    staff_id = create_staff(api.base_url)
    status, _h, body = post_booking(
        api.base_url, staff_id, 999999, future_slot()
    )
    assert status == 404
    assert "error" in parse_json(body)


def test_booking_non_integer_ids_400(api):
    status, _h, body = request(
        "POST",
        api.base_url + "/bookings",
        json_body={
            "staff_id": "abc",
            "room_id": 1,
            "slot_start": iso_utc(future_slot()),
        },
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_booking_invalid_slot_format_400(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    status, _h, body = request(
        "POST",
        api.base_url + "/bookings",
        json_body={
            "staff_id": staff_id,
            "room_id": room_id,
            "slot_start": "not-a-timestamp",
        },
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_booking_persisted_and_retrievable(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot()
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
    booking_id = parse_json(body)["id"]

    status, _h, body = request(
        "GET", f"{api.base_url}/bookings/{booking_id}"
    )
    assert status == 200
    data = parse_json(body)
    assert data["id"] == booking_id
    assert data["staff_id"] == staff_id
    assert data["room_id"] == room_id
    assert "slot_start" in data


def test_get_unknown_booking_404(api):
    status, headers, body = request(
        "GET", api.base_url + "/bookings/999999"
    )
    assert status == 404
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_double_booking_sequential_conflict(api):
    staff_a = create_staff(api.base_url, "a@example.com")
    staff_b = create_staff(api.base_url, "b@example.com")
    room_id = create_room(api.base_url)
    slot = future_slot(days=1, hour=11)

    s1, _h, _b = post_booking(api.base_url, staff_a, room_id, slot)
    assert s1 == 201
    s2, headers, body = post_booking(api.base_url, staff_b, room_id, slot)
    assert s2 == 409
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)

    status, _h, body = request("GET", api.base_url + "/bookings")
    assert status == 200
    bookings = parse_json(body)
    assert len(bookings) == 1


def test_double_booking_concurrent_conflict(api):
    staff_a = create_staff(api.base_url, "ca@example.com")
    staff_b = create_staff(api.base_url, "cb@example.com")
    room_id = create_room(api.base_url)
    slot = future_slot(days=2, hour=13)

    results = []

    def book(staff_id):
        results.append(post_booking(api.base_url, staff_id, room_id, slot))

    threads = [
        threading.Thread(target=book, args=(staff_a,)),
        threading.Thread(target=book, args=(staff_b,)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=15)

    assert len(results) == 2
    statuses = sorted(r[0] for r in results)
    assert statuses == [201, 409]


def test_same_room_different_slot_succeeds(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot1 = future_slot(days=1, hour=9)
    slot2 = future_slot(days=1, hour=10)
    s1, _h, _b = post_booking(api.base_url, staff_id, room_id, slot1)
    s2, _h, _b = post_booking(api.base_url, staff_id, room_id, slot2)
    assert s1 == 201
    assert s2 == 201


def test_different_room_same_slot_succeeds(api):
    staff_id = create_staff(api.base_url)
    room_a = create_room(api.base_url, "Room A")
    room_b = create_room(api.base_url, "Room B")
    slot = future_slot(days=1, hour=14)
    s1, _h, _b = post_booking(api.base_url, staff_id, room_a, slot)
    s2, _h, _b = post_booking(api.base_url, staff_id, room_b, slot)
    assert s1 == 201
    assert s2 == 201


def test_two_hour_meeting_is_two_bookings(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot1 = future_slot(days=1, hour=9)
    slot2 = slot1 + timedelta(hours=1)

    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot1)
    assert status == 201
    booking_id_1 = parse_json(body)["id"]
    status, _h, _b = post_booking(api.base_url, staff_id, room_id, slot2)
    assert status == 201
    status, _h, body = request("GET", api.base_url + "/bookings")
    assert status == 200
    assert len(parse_json(body)) == 2

    status, _h, _b = request(
        "GET", f"{api.base_url}/bookings/{booking_id_1}"
    )
    assert status == 200


def test_one_post_creates_one_row(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    rows_before = api.adapter.query("SELECT id FROM bookings")
    status, _h, _b = post_booking(
        api.base_url, staff_id, room_id, future_slot()
    )
    assert status == 201
    rows_after = api.adapter.query("SELECT id FROM bookings")
    assert len(rows_after) == len(rows_before) + 1


def test_no_recurring_booking_endpoint(api):
    status, _h, body = request(
        "POST",
        api.base_url + "/bookings/recurring",
        json_body={"staff_id": 1, "room_id": 1, "slot_start": "x"},
    )
    assert status == 404
    assert "error" in parse_json(body)
