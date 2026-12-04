from __future__ import annotations

from tests.helpers import parse_json, request


def test_health_returns_200_json_ok(api):
    status, headers, body = request("GET", api.base_url + "/health")
    assert status == 200
    assert "application/json" in headers.get("Content-Type", "")
    assert parse_json(body) == {"status": "ok"}


def test_health_needs_no_credentials(api):
    status, headers, body = request("GET", api.base_url + "/health")
    assert status == 200
    assert parse_json(body)["status"] == "ok"
