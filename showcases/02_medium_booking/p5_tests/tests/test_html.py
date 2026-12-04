from __future__ import annotations

import re

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    parse_json,
    post_booking,
    request,
)


def _home(api):
    status, headers, body = request("GET", api.base_url + "/")
    return status, headers, body.decode("utf-8")


def test_home_returns_html(api):
    status, headers, _html = _home(api)
    assert status == 200
    assert "text/html" in headers.get("Content-Type", "")


def test_home_lists_rooms(api):
    create_room(api.base_url, "Boardroom Zeta")
    _status, _headers, html = _home(api)
    assert "Boardroom Zeta" in html


def test_home_lists_bookings(api):
    staff_id = create_staff(api.base_url, "frank@example.com")
    room_id = create_room(api.base_url, "Room Delta")
    slot = future_slot(days=1, hour=10)
    status, _h, body = post_booking(api.base_url, staff_id, room_id, slot)
    assert status == 201
    booking_id = parse_json(body)["id"]

    _status, _headers, html = _home(api)
    assert "frank@example.com" in html
    assert str(booking_id) in html
    assert "Room Delta" in html


def test_home_contains_booking_form(api):
    create_staff(api.base_url)
    create_room(api.base_url)
    _status, _headers, html = _home(api)
    assert re.search(r"<form[^>]*action=['\"]/ui/bookings['\"]", html)
    assert re.search(r"name=['\"]staff_id['\"]", html)
    assert re.search(r"name=['\"]room_id['\"]", html)
    assert re.search(r"name=['\"]slot_start['\"]", html)


def test_home_uses_no_js_framework(api):
    _status, _headers, html = _home(api)
    lower = html.lower()
    for framework in ["react", "vue", "angular", "jquery", "backbone", "svelte"]:
        assert framework not in lower
    assert "<script src" not in lower
