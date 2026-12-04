from __future__ import annotations

from datetime import timedelta

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    parse_json,
    post_booking,
    request,
)


def _create(api, staff_id, room_id, slot):
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
    return parse_json(body)["id"]


def test_list_all_bookings(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot1 = future_slot(days=1, hour=10)
    slot2 = future_slot(days=2, hour=11)
    bid1 = _create(api, staff_id, room_id, slot1)
    bid2 = _create(api, staff_id, room_id, slot2)

    status, headers, body = request("GET", api.base_url + "/bookings")
    assert status == 200
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data, list)
    ids = {b["id"] for b in data}
    assert {bid1, bid2} <= ids
    for booking in data:
        assert {"id", "staff_id", "room_id", "slot_start"} <= set(booking)
    slots = [b["slot_start"] for b in data]
    assert slots == sorted(slots)


def test_filter_by_room(api):
    staff_id = create_staff(api.base_url)
    room_a = create_room(api.base_url, "Room A")
    room_b = create_room(api.base_url, "Room B")
    bid_a = _create(api, staff_id, room_a, future_slot(days=1, hour=9))
    bid_b = _create(api, staff_id, room_b, future_slot(days=1, hour=10))

    status, _h, body = request(
        "GET", api.base_url + f"/bookings?room_id={room_a}"
    )
    assert status == 200
    data = parse_json(body)
    assert {b["id"] for b in data} == {bid_a}
    assert all(b["room_id"] == room_a for b in data)
    assert bid_b not in {b["id"] for b in data}


def test_filter_by_date(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot1 = future_slot(days=3, hour=9)
    slot2 = future_slot(days=4, hour=9)
    bid1 = _create(api, staff_id, room_id, slot1)
    bid2 = _create(api, staff_id, room_id, slot2)

    date_str = slot1.date().isoformat()
    status, _h, body = request(
        "GET", api.base_url + f"/bookings?date={date_str}"
    )
    assert status == 200
    data = parse_json(body)
    ids = {b["id"] for b in data}
    assert bid1 in ids
    assert bid2 not in ids


def test_filter_room_and_date_combined(api):
    staff_id = create_staff(api.base_url)
    room_a = create_room(api.base_url, "Room A")
    room_b = create_room(api.base_url, "Room B")
    slot_a = future_slot(days=5, hour=9)
    slot_b = future_slot(days=6, hour=9)
    bid_match = _create(api, staff_id, room_a, slot_a)
    bid_wrong_room = _create(api, staff_id, room_b, slot_a)
    bid_wrong_date = _create(api, staff_id, room_a, slot_b)

    date_str = slot_a.date().isoformat()
    status, _h, body = request(
        "GET",
        api.base_url + f"/bookings?room_id={room_a}&date={date_str}",
    )
    assert status == 200
    ids = {b["id"] for b in parse_json(body)}
    assert ids == {bid_match}
    assert bid_wrong_room not in ids
    assert bid_wrong_date not in ids


def test_invalid_room_id_returns_400(api):
    status, headers, body = request(
        "GET", api.base_url + "/bookings?room_id=abc"
    )
    assert status == 400
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_invalid_date_returns_400(api):
    status, headers, body = request(
        "GET", api.base_url + "/bookings?date=not-a-date"
    )
    assert status == 400
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_unknown_room_filter_returns_empty(api):
    status, _h, body = request(
        "GET", api.base_url + "/bookings?room_id=999999"
    )
    assert status == 200
    assert parse_json(body) == []


def test_date_with_no_bookings_returns_empty(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=2, hour=9)
    _create(api, staff_id, room_id, slot)

    empty_date = (slot + timedelta(days=10)).date().isoformat()
    status, _h, body = request(
        "GET", api.base_url + f"/bookings?date={empty_date}"
    )
    assert status == 200
    assert parse_json(body) == []


def test_created_booking_appears_in_list(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    bid = _create(api, staff_id, room_id, future_slot(days=1, hour=15))

    status, _h, body = request("GET", api.base_url + "/bookings")
    assert status == 200
    assert bid in {b["id"] for b in parse_json(body)}


def test_list_is_read_only(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    _create(api, staff_id, room_id, future_slot(days=1, hour=16))

    status1, _h, body1 = request("GET", api.base_url + "/bookings")
    status2, _h, body2 = request("GET", api.base_url + "/bookings")
    assert status1 == 200
    assert status2 == 200
    assert parse_json(body1) == parse_json(body2)
