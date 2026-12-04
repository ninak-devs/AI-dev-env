# Meeting Room Booking API

A small single-process HTTP service for booking meeting rooms in one-hour
slots. It is built **only from the Python standard library**
(`http.server.ThreadingHTTPServer`, `sqlite3`, `json`) and stores its data in a
SQLite file.

## Security limitation

**This API has no authentication and no authorization.** Every endpoint accepts
anonymous requests. It must be deployed **only on a trusted internal network**.
This is a documented limitation of this version.

## Configuration

| Environment variable | Default            | Meaning                          |
| -------------------- | ------------------ | -------------------------------- |
| `PORT`               | `8000`             | HTTP listening port              |
| `HOST`               | `0.0.0.0`          | HTTP listening address           |
| `BOOKING_DB_PATH`    | `/tmp/booking.db`  | Path of the SQLite database file |

## Running

```bash
python -m app.cli
```

## Endpoints

### `GET /`

Server-rendered HTML overview page (no JavaScript framework, no external
client-side dependency). Lists all rooms and all bookings and contains a form
that submits to `POST /ui/bookings`.

* Success: `200` `text/html`

### `GET /health`

Health check. Does not modify any data.

* Success: `200` `application/json` `{"status": "ok"}`

### `POST /staff`

Create a staff record.

* Request body (JSON): `{"email": "alice@example.com"}`
* Success: `201` `application/json` `{"id": 1, "email": "alice@example.com"}`
* Errors: `400` (missing, empty or non-string `email`)

### `GET /staff/{id}`

Retrieve a staff record.

* Success: `200` `application/json` `{"id": 1, "email": "alice@example.com"}`
* Errors: `404` (unknown id)

### `DELETE /staff/{id}`

Delete a staff record and its email address. Blocked while the staff member has
at least one future booking. Past bookings are retained with `staff_id` set to
`NULL`.

* Success: `204` (no body)
* Errors: `404` (unknown id), `409` (staff member has future bookings)

### `POST /rooms`

Create a meeting room.

* Request body (JSON): `{"name": "Meeting Room A"}`
* Success: `201` `application/json` `{"id": 1, "name": "Meeting Room A"}`
* Errors: `400` (missing, empty or non-string `name`)

### `GET /rooms`

List all rooms.

* Success: `200` `application/json` `[{"id": 1, "name": "Meeting Room A"}]`

### `POST /bookings`

Create exactly one booking for one hourly slot.

* Request body (JSON): `{"staff_id": 1, "room_id": 1, "slot_start": "2030-01-01T10:00:00Z"}`
* `slot_start` must be an ISO-8601 UTC timestamp on a full hour, strictly in the
  future and at most 30 days ahead.
* Success: `201` `application/json` `{"id": 1, "staff_id": 1, "room_id": 1, "slot_start": "2030-01-01T10:00:00+00:00"}`
* Errors: `400` (invalid `slot_start`), `404` (unknown `staff_id` or `room_id`),
  `409` (the room is already booked for that slot)

### `GET /bookings`

List all bookings sorted by `slot_start` ascending. Read-only.

* Query parameters (optional, combinable):
  * `room_id` — integer, restricts the result to that room
  * `date` — ISO-8601 calendar date `YYYY-MM-DD`, interpreted in UTC
* Success: `200` `application/json` array of
  `{"id", "staff_id", "room_id", "slot_start"}`
* Errors: `400` (`room_id` not an integer, or `date` not a valid `YYYY-MM-DD`)
* A `room_id` or `date` that matches nothing returns `200` with `[]`.

### `GET /bookings/{id}`

Retrieve a booking.

* Success: `200` `application/json` `{"id", "staff_id", "room_id", "slot_start"}`
* Errors: `404` (unknown id)

### `DELETE /bookings/{id}`

Cancel a booking before its slot starts. The slot becomes bookable again.

* Success: `204` (no body)
* Errors: `404` (unknown id), `409` (slot has already started)

### `POST /ui/bookings`

HTML form endpoint used by `GET /`.

* Request body (`application/x-www-form-urlencoded`): `staff_id`, `room_id`,
  `slot_start`
* Success: `303` with `Location: /`
* Errors: `400` (invalid input), `404` (unknown staff or room), `409` (slot
  conflict) — each rendered as an HTML page containing a visible `Error:`
  message and the booking form again.

## Data model

* `staff(id, email)` — the email address is the only personal data stored.
* `rooms(id, name)`
* `bookings(id, staff_id, room_id, slot_start)` with `UNIQUE(room_id, slot_start)`
  so that two bookings for the same room and slot cannot both succeed.
