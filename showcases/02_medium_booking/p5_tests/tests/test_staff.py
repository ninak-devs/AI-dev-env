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


def test_create_staff_happy_path(api):
    status, headers, body = request(
        "POST", api.base_url + "/staff", json_body={"email": "alice@example.com"}
    )
    assert status == 201
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data["id"], int)
    assert data["email"] == "alice@example.com"


def test_create_staff_missing_email(api):
    status, headers, body = request("POST", api.base_url + "/staff", json_body={})
    assert status == 400
    assert "application/json" in headers.get("Content-Type", "")
    assert isinstance(parse_json(body)["error"], str)


def test_create_staff_empty_email(api):
    status, _h, body = request(
        "POST", api.base_url + "/staff", json_body={"email": ""}
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_create_staff_non_string_email(api):
    status, _h, body = request(
        "POST", api.base_url + "/staff", json_body={"email": 123}
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_create_staff_invalid_json(api):
    status, _h, body = request(
        "POST",
        api.base_url + "/staff",
        data=b"not-json",
        headers={"Content-Type": "application/json"},
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_get_staff_happy_path(api):
    staff_id = create_staff(api.base_url, "bob@example.com")
    status, _h, body = request("GET", f"{api.base_url}/staff/{staff_id}")
    assert status == 200
    data = parse_json(body)
    assert data["id"] == staff_id
    assert data["email"] == "bob@example.com"


def test_get_unknown_staff_404(api):
    status, headers, body = request("GET", api.base_url + "/staff/999999")
    assert status == 404
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_delete_staff_with_future_booking_conflict(api):
    staff_id = create_staff(api.base_url, "carla@example.com")
    room_id = create_room(api.base_url)
    slot = future_slot(days=2, hour=9)
    status, _h, _b = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201

    status, headers, body = request("DELETE", f"{api.base_url}/staff/{staff_id}")
    assert status == 409
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)

    status, _h, _b = request("GET", f"{api.base_url}/staff/{staff_id}")
    assert status == 200


def test_delete_staff_without_future_bookings(api):
    staff_id = create_staff(api.base_url, "dave@example.com")
    status, _h, _b = request("DELETE", f"{api.base_url}/staff/{staff_id}")
    assert status == 204
    status, _h, body = request("GET", f"{api.base_url}/staff/{staff_id}")
    assert status == 404
    assert "error" in parse_json(body)
    rows = api.adapter.query("SELECT email FROM staff WHERE id = ?", (staff_id,))
    assert rows == []


def test_delete_unknown_staff_404(api):
    status, headers, body = request("DELETE", api.base_url + "/staff/999999")
    assert status == 404
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_past_bookings_retained_with_null_staff_after_delete(api):
    staff_id = create_staff(api.base_url, "erin@example.com")
    room_id = create_room(api.base_url)
    past = (datetime.now(timezone.utc) - timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    booking_id = api.adapter.execute(
        "INSERT INTO bookings (staff_id, room_id, slot_start) VALUES (?, ?, ?)",
        (staff_id, room_id, iso_utc(past)),
    )

    status, _h, _b = request("DELETE", f"{api.base_url}/staff/{staff_id}")
    assert status == 204

    rows = api.adapter.query(
        "SELECT staff_id FROM bookings WHERE id = ?", (booking_id,)
    )
    assert len(rows) == 1
    assert rows[0]["staff_id"] is None
