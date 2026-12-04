from __future__ import annotations

import html
import json
import os
import re
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from .models import ConflictError, NotFoundError, ValidationError
from .repository import BookingRepository, SqliteAdapter
from .service import BookingService, RoomService, SlotValidator, StaffService


DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
INT_PATTERN = re.compile(r"^-?\d+$")


class BookingRequestHandler(BaseHTTPRequestHandler):
    """HTTP entry point for the JSON API and the server-rendered HTML page."""

    protocol_version = "HTTP/1.1"
    server_version = "BookingAPI/1.0"

    # ------------------------------------------------------------- plumbing
    @property
    def services(self) -> dict:
        server = self.server
        services = getattr(server, "services", None)
        if services is not None:
            return services
        booking_service = server.booking_service  # type: ignore[attr-defined]
        return {
            "staff_service": server.staff_service,  # type: ignore[attr-defined]
            "room_service": server.room_service,  # type: ignore[attr-defined]
            "booking_service": booking_service,
            "repository": booking_service.repository,
            "adapter": getattr(server, "adapter", None),
        }

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def _send_json(self, status: int, payload: object) -> None:
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

    def _send_json_error(self, status: int, message: str) -> None:
        self._send_json(status, {"error": message})

    def _send_html(self, status: int, markup: str) -> None:
        self._send(status, markup.encode("utf-8"), "text/html; charset=utf-8")

    def _send_empty(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _read_body(self) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if not raw_length:
            return b""
        try:
            length = int(raw_length)
        except (TypeError, ValueError) as exc:
            raise ValidationError("invalid Content-Length header") from exc
        if length < 0 or length > 1_000_000:
            raise ValidationError("request body is too large")
        return self.rfile.read(length)

    def _read_json(self) -> dict:
        raw = getattr(self, "_body", b"")
        if not raw:
            raise ValidationError("request body must be a JSON object")
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError("request body must be valid JSON") from exc
        if not isinstance(data, dict):
            raise ValidationError("request body must be a JSON object")
        return data

    @staticmethod
    def _parse_int(value: object) -> int | None:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, str) and INT_PATTERN.match(value.strip()):
            return int(value.strip())
        return None

    @staticmethod
    def _normalise_path(raw_path: str) -> str:
        path = raw_path
        if len(path) > 1 and path.endswith("/"):
            path = path.rstrip("/")
        return path or "/"

    @staticmethod
    def _booking_json(booking) -> dict:
        slot = booking.slotStart
        slot_text = None
        if slot is not None:
            slot_text = slot.astimezone(timezone.utc).isoformat()
        return {
            "id": booking.id,
            "staff_id": booking.staff_id,
            "room_id": booking.room_id,
            "slot_start": slot_text,
        }

    # ------------------------------------------------------------------ GET
    def do_GET(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        parts = urlsplit(self.path)
        path = self._normalise_path(parts.path)
        query = parse_qs(parts.query, keep_blank_values=True)
        try:
            if path == "/":
                self._render_index()
                return
            if path == "/health":
                self._send_json(200, {"status": "ok"})
                return
            if path == "/rooms":
                rooms = self.services["room_service"].listRooms()
                self._send_json(200, [{"id": r.id, "name": r.name} for r in rooms])
                return
            if path == "/bookings":
                self._list_bookings(query)
                return
            match = re.fullmatch(r"/staff/([^/]+)", path)
            if match:
                self._get_staff(match.group(1))
                return
            match = re.fullmatch(r"/bookings/([^/]+)", path)
            if match:
                self._get_booking(match.group(1))
                return
            self._send_json_error(404, f"no such endpoint: {path}")
        except Exception:  # pragma: no cover - defensive safety net
            self._send_json_error(500, "internal server error")

    def _get_staff(self, raw_id: str) -> None:
        staff_id = self._parse_int(raw_id)
        if staff_id is None:
            self._send_json_error(404, f"staff {raw_id} not found")
            return
        try:
            staff = self.services["staff_service"].getStaff(staff_id)
        except NotFoundError as exc:
            self._send_json_error(404, str(exc))
            return
        self._send_json(200, {"id": staff.id, "email": staff.email})

    def _get_booking(self, raw_id: str) -> None:
        booking_id = self._parse_int(raw_id)
        if booking_id is None:
            self._send_json_error(404, f"booking {raw_id} not found")
            return
        booking = self.services["repository"].getBooking(booking_id)
        if booking is None:
            self._send_json_error(404, f"booking {booking_id} not found")
            return
        self._send_json(200, self._booking_json(booking))

    def _list_bookings(self, query: dict) -> None:
        room_raw = query.get("room_id", [None])[0]
        room_id: int | None = None
        if room_raw is not None:
            room_id = self._parse_int(room_raw)
            if room_id is None:
                self._send_json_error(400, "room_id must be an integer")
                return

        date_raw = query.get("date", [None])[0]
        day: date | None = None
        if date_raw is not None:
            if not DATE_PATTERN.match(date_raw):
                self._send_json_error(400, "date must be a valid YYYY-MM-DD date")
                return
            try:
                day = date.fromisoformat(date_raw)
            except ValueError:
                self._send_json_error(400, "date must be a valid YYYY-MM-DD date")
                return

        bookings = self.services["booking_service"].listBookings(room_id, day)
        self._send_json(200, [self._booking_json(b) for b in bookings])

    # ----------------------------------------------------------------- POST
    def do_POST(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        parts = urlsplit(self.path)
        path = self._normalise_path(parts.path)
        is_ui = path == "/ui/bookings"
        try:
            self._body = self._read_body()
        except ValidationError as exc:
            if is_ui:
                self._render_index(error_message=str(exc), status=400)
            else:
                self._send_json_error(400, str(exc))
            return
        try:
            if path == "/staff":
                self._post_staff()
            elif path == "/rooms":
                self._post_room()
            elif path == "/bookings":
                self._post_booking()
            elif path == "/ui/bookings":
                self._post_ui_booking()
            else:
                self._send_json_error(404, f"no such endpoint: {path}")
        except ValidationError as exc:
            if is_ui:
                self._render_index(error_message=str(exc), status=400)
            else:
                self._send_json_error(400, str(exc))
        except NotFoundError as exc:
            if is_ui:
                self._render_index(error_message=str(exc), status=404)
            else:
                self._send_json_error(404, str(exc))
        except ConflictError as exc:
            if is_ui:
                self._render_index(error_message=str(exc), status=409)
            else:
                self._send_json_error(409, str(exc))
        except Exception:  # pragma: no cover - defensive safety net
            if is_ui:
                self._render_index(error_message="internal server error", status=500)
            else:
                self._send_json_error(500, "internal server error")

    def _post_staff(self) -> None:
        data = self._read_json()
        staff = self.services["staff_service"].createStaff(data.get("email"))
        self._send_json(201, {"id": staff.id, "email": staff.email})

    def _post_room(self) -> None:
        data = self._read_json()
        room = self.services["room_service"].createRoom(data.get("name"))
        self._send_json(201, {"id": room.id, "name": room.name})

    def _post_booking(self) -> None:
        data = self._read_json()
        booking = self.services["booking_service"].createBooking(
            data.get("staff_id"), data.get("room_id"), data.get("slot_start")
        )
        self._send_json(201, self._booking_json(booking))

    def _post_ui_booking(self) -> None:
        raw = getattr(self, "_body", b"")
        form = parse_qs(raw.decode("utf-8", errors="replace"), keep_blank_values=True)
        staff_id = self._parse_int(form.get("staff_id", [""])[0])
        room_id = self._parse_int(form.get("room_id", [""])[0])
        slot_raw = form.get("slot_start", [""])[0]
        if staff_id is None:
            raise ValidationError("staff_id must be an integer")
        if room_id is None:
            raise ValidationError("room_id must be an integer")
        self.services["booking_service"].createBooking(staff_id, room_id, slot_raw)
        self.send_response(303)
        self.send_header("Location", "/")
        self.send_header("Content-Length", "0")
        self.end_headers()

    # --------------------------------------------------------------- DELETE
    def do_DELETE(self) -> None:  # noqa: N802 - required by BaseHTTPRequestHandler
        parts = urlsplit(self.path)
        path = self._normalise_path(parts.path)
        try:
            match = re.fullmatch(r"/staff/([^/]+)", path)
            if match:
                staff_id = self._parse_int(match.group(1))
                if staff_id is None:
                    self._send_json_error(404, f"staff {match.group(1)} not found")
                    return
                self.services["staff_service"].deleteStaff(staff_id)
                self._send_empty(204)
                return
            match = re.fullmatch(r"/bookings/([^/]+)", path)
            if match:
                booking_id = self._parse_int(match.group(1))
                if booking_id is None:
                    self._send_json_error(404, f"booking {match.group(1)} not found")
                    return
                self.services["booking_service"].cancelBooking(booking_id)
                self._send_empty(204)
                return
            self._send_json_error(404, f"no such endpoint: {path}")
        except ValidationError as exc:
            self._send_json_error(400, str(exc))
        except NotFoundError as exc:
            self._send_json_error(404, str(exc))
        except ConflictError as exc:
            self._send_json_error(409, str(exc))
        except Exception:  # pragma: no cover - defensive safety net
            self._send_json_error(500, "internal server error")

    # ------------------------------------------------------------------ HTML
    def _render_index(self, error_message: str | None = None, status: int = 200) -> None:
        services = self.services
        rooms = services["room_service"].listRooms()
        bookings = services["booking_service"].listBookings(None, None)
        staff_service = services["staff_service"]

        room_names = {room.id: room.name for room in rooms}

        room_items = "".join(
            f"<li>#{room.id} &mdash; {html.escape(room.name)}</li>" for room in rooms
        ) or "<li><em>No rooms yet.</em></li>"

        booking_rows: list[str] = []
        for booking in bookings:
            room_name = room_names.get(booking.room_id, f"room {booking.room_id}")
            if booking.staff_id is None:
                staff_label = "(deleted staff)"
            else:
                try:
                    staff_label = staff_service.getStaff(booking.staff_id).email
                except NotFoundError:
                    staff_label = f"staff {booking.staff_id}"
            if booking.slotStart is None:
                slot_text = ""
            else:
                slot_text = booking.slotStart.astimezone(timezone.utc).isoformat()
            booking_rows.append(
                "<tr>"
                f"<td>{booking.id}</td>"
                f"<td>{html.escape(room_name)}</td>"
                f"<td>{html.escape(slot_text)}</td>"
                f"<td>{html.escape(staff_label)}</td>"
                "</tr>"
            )
        booking_table = "".join(booking_rows) or (
            '<tr><td colspan="4"><em>No bookings yet.</em></td></tr>'
        )

        room_options = "".join(
            f'<option value="{room.id}">{html.escape(room.name)}</option>'
            for room in rooms
        )

        error_block = ""
        if error_message:
            error_block = (
                '<p class="error" role="alert">'
                f"Error: {html.escape(error_message)}"
                "</p>"
            )

        markup = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Meeting Room Booking</title>
</head>
<body>
<h1>Meeting Room Booking</h1>
{error_block}
<h2>Rooms</h2>
<ul>
{room_items}
</ul>
<h2>Bookings</h2>
<table>
<thead>
<tr><th>Booking id</th><th>Room</th><th>Slot start</th><th>Staff</th></tr>
</thead>
<tbody>
{booking_table}
</tbody>
</table>
<h2>Create a booking</h2>
<form method="post" action="/ui/bookings">
<p><label>Staff id <input type="number" name="staff_id" min="1" required></label></p>
<p><label>Room <select name="room_id" required>{room_options}</select></label></p>
<p><label>Slot start (UTC, full hour) <input type="text" name="slot_start" placeholder="2030-01-01T10:00:00Z" required></label></p>
<p><button type="submit">Book</button></p>
</form>
</body>
</html>
"""
        self._send_html(status, markup)


# --------------------------------------------------------------------- wiring
def build_services(db_path: str) -> dict:
    adapter = SqliteAdapter(db_path)
    repository = BookingRepository(adapter)
    return {
        "adapter": adapter,
        "repository": repository,
        "staff_service": StaffService(repository),
        "room_service": RoomService(repository),
        "booking_service": BookingService(repository, SlotValidator()),
    }


def create_server(
    host: str = "0.0.0.0", port: int = 8000, db_path: str | None = None
) -> ThreadingHTTPServer:
    resolved_db = db_path or os.environ.get("BOOKING_DB_PATH", "/tmp/booking.db")
    server = ThreadingHTTPServer((host, port), BookingRequestHandler)
    server.services = build_services(resolved_db)  # type: ignore[attr-defined]
    return server


def main(argv: list[str] | None = None) -> int:
    host = os.environ.get("HOST", "0.0.0.0")
    try:
        port = int(os.environ.get("PORT", "8000"))
    except ValueError:
        port = 8000
    db_path = os.environ.get("BOOKING_DB_PATH", "/tmp/booking.db")

    server = create_server(host, port, db_path)
    print(f"booking-api listening on http://{host}:{port} (db={db_path})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
