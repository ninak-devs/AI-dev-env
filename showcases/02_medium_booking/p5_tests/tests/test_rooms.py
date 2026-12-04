from __future__ import annotations

from tests.helpers import parse_json, request


def test_create_room_happy_path(api):
    status, headers, body = request(
        "POST", api.base_url + "/rooms", json_body={"name": "Meeting Room A"}
    )
    assert status == 201
    assert "application/json" in headers.get("Content-Type", "")
    data = parse_json(body)
    assert isinstance(data["id"], int)
    assert data["name"] == "Meeting Room A"


def test_create_room_missing_name(api):
    status, headers, body = request("POST", api.base_url + "/rooms", json_body={})
    assert status == 400
    assert "application/json" in headers.get("Content-Type", "")
    assert "error" in parse_json(body)


def test_create_room_empty_name(api):
    status, _h, body = request(
        "POST", api.base_url + "/rooms", json_body={"name": "   "}
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_create_room_non_string_name(api):
    status, _h, body = request(
        "POST", api.base_url + "/rooms", json_body={"name": 5}
    )
    assert status == 400
    assert "error" in parse_json(body)


def test_list_rooms_returns_array(api):
    status, headers, body = request("GET", api.base_url + "/rooms")
    assert status == 200
    assert "application/json" in headers.get("Content-Type", "")
    assert isinstance(parse_json(body), list)


def test_created_room_appears_in_list(api):
    status, _h, body = request(
        "POST", api.base_url + "/rooms", json_body={"name": "Sky Room"}
    )
    assert status == 201
    room_id = parse_json(body)["id"]

    status, _h, body = request("GET", api.base_url + "/rooms")
    assert status == 200
    rooms = parse_json(body)
    match = [r for r in rooms if r["id"] == room_id]
    assert len(match) == 1
    assert match[0]["name"] == "Sky Room"
    for room in rooms:
        assert "id" in room and "name" in room
