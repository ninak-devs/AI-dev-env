from __future__ import annotations

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    parse_json,
    post_booking,
    request,
)


def test_validation_error_is_json(api):
    status, headers, body = request("POST", api.base_url + "/staff", json_body={})
    assert status == 400
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data, dict)
    assert isinstance(data["error"], str)


def test_not_found_error_is_json(api):
    status, headers, body = request("GET", api.base_url + "/staff/999999")
    assert status == 404
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data, dict)
    assert isinstance(data["error"], str)


def test_conflict_error_is_json(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=1, hour=9)
    status, _h, _b = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
    status, headers, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 409
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data, dict)
    assert isinstance(data["error"], str)


def test_ui_error_is_html(api):
    status, headers, body = request(
        "POST",
        api.base_url + "/ui/bookings",
        data=b"staff_id=&room_id=&slot_start=",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert status == 400
    assert "text/html" in headers.get("Content-Type", "")
    text = body.decode("utf-8")
    assert "error" in text.lower()
    assert "{\"error\"" not in text
