from __future__ import annotations

import os
import re

README_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "README.md")
)

ENDPOINTS = [
    ("GET", "/"),
    ("GET", "/health"),
    ("POST", "/staff"),
    ("GET", "/staff/{id}"),
    ("DELETE", "/staff/{id}"),
    ("POST", "/rooms"),
    ("GET", "/rooms"),
    ("POST", "/bookings"),
    ("GET", "/bookings"),
    ("GET", "/bookings/{id}"),
    ("DELETE", "/bookings/{id}"),
    ("POST", "/ui/bookings"),
]


def _read_readme():
    with open(README_PATH, "r", encoding="utf-8") as fh:
        return fh.read()


def _line_has_endpoint(content, method, path):
    pattern = r"(?:^|[\s|`])" + re.escape(path) + r"(?:[\s|`]|$)"
    for line in content.splitlines():
        if method not in line:
            continue
        cleaned = line.replace("`", " ")
        if re.search(pattern, cleaned):
            return True
    return False


def test_readme_lists_every_endpoint():
    content = _read_readme()
    missing = [
        (method, path)
        for method, path in ENDPOINTS
        if not _line_has_endpoint(content, method, path)
    ]
    assert missing == [], f"README missing endpoints: {missing}"


def test_readme_documents_booking_query_parameters():
    content = _read_readme().lower()
    assert "room_id" in content
    assert "date" in content
    assert "yyyy-mm-dd" in content


def test_readme_documents_no_authentication():
    content = _read_readme().lower()
    assert "no authentication" in content
    assert "trusted internal network" in content
