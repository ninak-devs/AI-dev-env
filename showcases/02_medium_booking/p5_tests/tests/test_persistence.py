from __future__ import annotations

from tests.helpers import (
    create_room,
    create_staff,
    future_slot,
    parse_json,
    post_booking,
    request,
)


def test_data_survives_restart(make_server, tmp_path):
    db_path = str(tmp_path / "persist.db")
    handle1 = make_server(db_path)
    staff_id = create_staff(handle1.base_url, "helen@example.com")
    room_id = create_room(handle1.base_url, "Persisted Room")
    slot = future_slot(days=3, hour=9)
    status, _h, body = post_booking(handle1.base_url, staff_id, room_id, slot)
    assert status == 201
    booking_id = parse_json(body)["id"]
    handle1.stop()

    handle2 = make_server(db_path)
    status, _h, body = request(
        "GET", f"{handle2.base_url}/staff/{staff_id}"
    )
    assert status == 200
    assert parse_json(body)["email"] == "helen@example.com"

    status, _h, body = request(
        "GET", f"{handle2.base_url}/bookings/{booking_id}"
    )
    assert status == 200

    status, _h, body = request("GET", handle2.base_url + "/rooms")
    assert status == 200
    assert any(r["id"] == room_id for r in parse_json(body))


def test_duplicate_after_restart_still_conflicts(make_server, tmp_path):
    db_path = str(tmp_path / "persist2.db")
    handle1 = make_server(db_path)
    staff_id = create_staff(handle1.base_url)
    room_id = create_room(handle1.base_url)
    slot = future_slot(days=4, hour=11)
    status, _h, _b = post_booking(handle1.base_url, staff_id, room_id, slot)
    assert status == 201
    handle1.stop()

    handle2 = make_server(db_path)
    status, _h, _b = post_booking(handle2.base_url, staff_id, room_id, slot)
    assert status == 409


def test_new_db_path_starts_empty(make_server, tmp_path):
    db_path = str(tmp_path / "fresh.db")
    handle = make_server(db_path)
    status, _h, body = request("GET", handle.base_url + "/rooms")
    assert status == 200
    assert parse_json(body) == []
    status, _h, body = request("GET", handle.base_url + "/bookings")
    assert status == 200
    assert parse_json(body) == []
