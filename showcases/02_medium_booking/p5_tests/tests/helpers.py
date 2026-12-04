from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer

from app.cli import BookingRequestHandler
from app.models import SlotValidator
from app.repository import BookingRepository, SqliteAdapter
from app.service import BookingService, RoomService, StaffService


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(method, url, json_body=None, data=None, headers=None):
    hdrs = dict(headers or {})
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    opener = urllib.request.build_opener(NoRedirect)
    try:
        resp = opener.open(req, timeout=10)
        try:
            return resp.status, dict(resp.headers), resp.read()
        finally:
            resp.close()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


def parse_json(body):
    return json.loads(body.decode("utf-8"))


def build_server(db_path):
    adapter = SqliteAdapter(db_path)
    repo = BookingRepository(adapter)
    server = ThreadingHTTPServer(("127.0.0.1", 0), BookingRequestHandler)
    server.staff_service = StaffService(repo)
    server.room_service = RoomService(repo)
    server.booking_service = BookingService(repo, SlotValidator())
    server.adapter = adapter
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


class ServerHandle:
    def __init__(self, server, thread, db_path):
        self.server = server
        self.thread = thread
        self.db_path = db_path
        self.port = server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.adapter = server.adapter
        self._stopped = False

    def stop(self):
        if self._stopped:
            return
        self._stopped = True
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=10)


def create_staff(base_url, email="alice@example.com"):
    status, _h, body = request(
        "POST", base_url + "/staff", json_body={"email": email}
    )
    assert status == 201, body
    return parse_json(body)["id"]


def create_room(base_url, name="Room A"):
    status, _h, body = request(
        "POST", base_url + "/rooms", json_body={"name": name}
    )
    assert status == 201, body
    return parse_json(body)["id"]


def future_slot(days=1, hour=10):
    now = datetime.now(timezone.utc)
    target = (now + timedelta(days=days)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )
    return target


def iso_utc(dt):
    return dt.astimezone(timezone.utc).isoformat()


def post_booking(base_url, staff_id, room_id, slot):
    return request(
        "POST",
        base_url + "/bookings",
        json_body={
            "staff_id": staff_id,
            "room_id": room_id,
            "slot_start": iso_utc(slot),
        },
    )
