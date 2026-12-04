from __future__ import annotations

import urllib.parse

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    iso_utc,
    post_booking,
    request,
)


def _post_form(base_url, fields):
    data = urllib.parse.urlencode(fields).encode("utf-8")
    return request(
        "POST",
        base_url + "/ui/bookings",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )


def test_ui_booking_redirects_on_success(api):
    staff_id = create_staff(api.base_url, "gina@example.com")
    room_id = create_room(api.base_url, "Room UI")
    slot = future_slot(days=1, hour=10)

    status, headers, _body = _post_form(
        api.base_url,
        {
            "staff_id": staff_id,
            "room_id": room_id,
            "slot_start": iso_utc(slot),
        },
    )
    assert status == 303
    assert headers.get("Location") == "/"

    status, _h, body = request("GET", api.base_url + "/")
    assert status == 200
    html = body.decode("utf-8")
    assert "gina@example.com" in html


def test_ui_booking_conflict_returns_html_409(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)
    slot = future_slot(days=1, hour=11)
    status, _h, _b = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201

    status, headers, body = _post_form(
        api.base_url,
        {
            "staff_id": staff_id,
            "room_id": room_id,
            "slot_start": iso_utc(slot),
        },
    )
    assert status == 409
    assert "text/html" in headers.get("Content-Type", "")
    text = body.decode("utf-8")
    assert "error" in text.lower()


def test_ui_booking_invalid_slot_returns_html_400(api):
    staff_id = create_staff(api.base_url)
    room_id = create_room(api.base_url)

    status, headers, body = _post_form(
        api.base_url,
        {
            "staff_id": staff_id,
            "room_id": room_id,
            "slot_start": "not-a-timestamp",
        },
    )
    assert status == 400
    assert "text/html" in headers.get("Content-Type", "")
    assert "error" in body.decode("utf-8").lower()


def test_ui_booking_unknown_staff_returns_html_404(api):
    room_id = create_room(api.base_url)
    status, headers, body = _post_form(
        api.base_url,
        {
            "staff_id": 999999,
            "room_id": room_id,
            "slot_start": iso_utc(future_slot()),
        },
    )
    assert status == 404
    assert "text/html" in headers.get("Content-Type", "")
    assert "error" in body.decode("utf-8").lower()


def test_ui_booking_unknown_room_returns_html_404(api):
    staff_id = create_staff(api.base_url)
    status, _headers, body = _post_form(
        api.base_url,
        {
            "staff_id": staff_id,
            "room_id": 999999,
            "slot_start": iso_utc(future_slot()),
        },
    )
    assert status == 404
    assert "error" in body.decode("utf-8").lower()
