# Requirements

## Raw description

"A room booking system where staff reserve meeting rooms by the hour. It needs a web API, persistent storage and a docker deployment."

## User requirements

- UR-1: Staff can create and delete staff records through the web API, with deletion blocked while the staff member has future bookings.
- UR-2: Staff can create and list meeting rooms through the web API.
- UR-3: Staff can create a booking for exactly one hourly slot in a meeting room, only for future slots up to 30 days ahead.
- UR-4: The system prevents two bookings for the same room and slot, returning HTTP 409 to the losing request.
- UR-5: Staff can cancel a booking only while its slot starts at least 2 hours in the future, freeing the slot for rebooking; later cancellation attempts are rejected with HTTP 409 and the booking is kept.
- UR-6: The system persists staff, rooms and bookings in a SQLite database file so that data survives across requests and API process restarts; surviving container restarts by mounting a volume is optional.
- UR-7: The system is deployable as a single Docker container built only from the Python standard library, with the database path configurable by environment variable.
- UR-8: The system operates within the small-office capacity and response-time targets.
- UR-9: The system has no authentication and is documented as suitable only for a trusted internal network.
- UR-10: The system stores only the staff email address as personal data and removes it when an allowed staff deletion occurs.
- UR-11: Operators can check that the service is running through a health endpoint.
- UR-12: The README documents all HTTP endpoints as a plain endpoint list instead of an OpenAPI specification.
- UR-13: Staff can view rooms and bookings and create a booking through a simple server-rendered HTML page at GET /, without a JavaScript framework.
- UR-14: Staff can list all bookings through the web API, optionally filtered by room and by date.

## System requirements

### REQ-1.1 - Create staff record

Refines: UR-1

POST /staff accepts a JSON object with a non-empty string field email. The system creates a staff record with a generated unique id and stores the email as the only personal-data field. It returns HTTP 201 with JSON {id, email}. If email is missing, empty, or not a string, it returns HTTP 400 with a JSON error message. Validation is implemented by hand in application code.

Acceptance criteria:
- POST /staff with {"email":"alice@example.com"} returns HTTP 201 and a JSON body containing a generated id and the same email.
- POST /staff with missing, empty, or non-string email returns HTTP 400 with a JSON error message.
- GET /staff/{id} for the created staff returns HTTP 200 with the same id and email.
- The staff table stores no personal data other than the email address.

### REQ-1.2 - Delete staff record only when no future bookings exist

Refines: UR-1

DELETE /staff/{id} deletes the staff record and its email only if the staff member has no booking with slot_start greater than the current UTC time. If any future booking exists, the API returns HTTP 409 with a JSON error message and deletes nothing. If no future booking exists, the API deletes the staff record, sets staff_id to NULL on any retained past bookings, and returns HTTP 204. An unknown staff id returns HTTP 404 with a JSON error message.

Acceptance criteria:
- DELETE /staff/{id} for a staff member with at least one future booking returns HTTP 409 and the staff record remains retrievable.
- DELETE /staff/{id} for a staff member with no future bookings returns HTTP 204.
- After a successful deletion, GET /staff/{id} returns HTTP 404 and the email is no longer stored.
- Past bookings of a deleted staff member remain stored with staff_id set to NULL.
- DELETE /staff/{id} for an unknown id returns HTTP 404 with a JSON error message.

### REQ-1.3 - Retrieve staff record

Refines: UR-1

GET /staff/{id} returns HTTP 200 with JSON {id, email} for an existing staff member, or HTTP 404 with a JSON error message for an unknown id.

Acceptance criteria:
- GET /staff/{id} for an existing staff member returns HTTP 200 with id and email.
- GET /staff/{id} for an unknown id returns HTTP 404 with a JSON error message.

### REQ-2.1 - Create room

Refines: UR-2

POST /rooms accepts a JSON object with a non-empty string field name. The system creates a room with a generated unique id and returns HTTP 201 with JSON {id, name}. If name is missing, empty, or not a string, it returns HTTP 400 with a JSON error message.

Acceptance criteria:
- POST /rooms with {"name":"Meeting Room A"} returns HTTP 201 and a JSON body containing a generated id and the same name.
- POST /rooms with missing, empty, or non-string name returns HTTP 400 with a JSON error message.
- The created room is persisted and appears in GET /rooms.

### REQ-2.2 - List rooms

Refines: UR-2

GET /rooms returns HTTP 200 with a JSON array of room objects, each containing id and name.

Acceptance criteria:
- GET /rooms returns HTTP 200 and a JSON array.
- Each array element contains id and name.
- A room created with POST /rooms appears in the returned array.

### REQ-3.1 - Create single hourly booking

Refines: UR-3

POST /bookings accepts JSON {staff_id, room_id, slot_start}. slot_start must be an ISO-8601 UTC timestamp on a full hour (minutes, seconds and fractional seconds are zero), strictly greater than the current UTC time, and no more than 30 days after the current UTC time. staff_id and room_id must reference existing records. On success the system creates one booking with a generated id and returns HTTP 201 with JSON {id, staff_id, room_id, slot_start}. An invalid slot_start returns HTTP 400 with a JSON error message. An unknown staff_id or room_id returns HTTP 404 with a JSON error message. Validation is implemented by hand in application code.

Acceptance criteria:
- POST /bookings with a valid future full-hour slot within 30 days returns HTTP 201 and a booking id.
- POST /bookings with slot_start having non-zero minutes or seconds returns HTTP 400 with a JSON error message.
- POST /bookings with slot_start less than or equal to the current UTC time returns HTTP 400 with a JSON error message.
- POST /bookings with slot_start more than 30 days after the current UTC time returns HTTP 400 with a JSON error message.
- POST /bookings with an unknown staff_id or room_id returns HTTP 404 with a JSON error message.
- The created booking is persisted and retrievable via GET /bookings/{id}.

### REQ-3.2 - Prevent double booking of the same room and slot

Refines: UR-4

The SQLite schema enforces UNIQUE(room_id, slot_start) on bookings. When an insert would violate this constraint, the API returns HTTP 409 with a JSON error message and does not create a second booking. The first successful request wins. The rule applies to sequential and concurrent requests.

Acceptance criteria:
- Two sequential POST /bookings requests for the same room_id and slot_start result in one HTTP 201 and one HTTP 409.
- Two concurrent POST /bookings requests for the same room_id and slot_start result in exactly one HTTP 201 and one HTTP 409.
- POST /bookings for the same room and a different slot succeeds with HTTP 201.
- POST /bookings for a different room and the same slot succeeds with HTTP 201.

### REQ-3.3 - No recurring bookings

Refines: UR-3

The API supports only single-slot bookings. No recurrence fields or recurring-booking endpoints exist. Each POST /bookings creates exactly one booking for one hourly slot. A longer meeting requires multiple POST /bookings requests for consecutive slots.

Acceptance criteria:
- POST /bookings creates exactly one booking row per request.
- A two-hour meeting requires two successful POST /bookings requests for consecutive hourly slots.
- No API endpoint creates or accepts a recurring booking pattern.

### REQ-4.1 - Cancel booking with two-hour minimum notice

Refines: UR-5

DELETE /bookings/{id} deletes the booking row and returns HTTP 204 only if the booking exists and its slot_start is at least 2 hours after the current UTC time. If slot_start is less than 2 hours after the current UTC time (including slots that have already started), the API returns HTTP 409 with a JSON error message and leaves the booking unchanged. An unknown booking id returns HTTP 404 with a JSON error message. After a successful cancellation, the same room and slot can be booked again. The two-hour minimum cancellation notice is enforced in the booking service (BookingService.cancelBooking) by raising a conflict error that maps to HTTP 409.

Acceptance criteria:
- DELETE /bookings/{id} for a booking whose slot_start is 2 hours or more in the future returns HTTP 204.
- DELETE /bookings/{id} for a booking whose slot_start is exactly 2 hours in the future returns HTTP 204.
- DELETE /bookings/{id} for a booking whose slot_start is less than 2 hours in the future (for example 1 hour 59 minutes) returns HTTP 409 with a JSON error message and the booking remains retrievable.
- DELETE /bookings/{id} at or after slot_start returns HTTP 409 with a JSON error message and the booking remains retrievable.
- After successful cancellation, GET /bookings/{id} returns HTTP 404.
- After successful cancellation, POST /bookings for the same room_id and slot_start returns HTTP 201.
- DELETE /bookings/{id} for an unknown id returns HTTP 404 with a JSON error message.

### REQ-4.2 - Retrieve booking

Refines: UR-5

GET /bookings/{id} returns HTTP 200 with JSON {id, staff_id, room_id, slot_start} for an existing booking, or HTTP 404 with a JSON error message for an unknown id.

Acceptance criteria:
- GET /bookings/{id} for an existing booking returns HTTP 200 with id, staff_id, room_id and slot_start.
- GET /bookings/{id} for an unknown id returns HTTP 404 with a JSON error message.

### REQ-4.3 - List bookings with optional room and date filters

Refines: UR-14

GET /bookings returns HTTP 200 with a JSON array of booking objects, each containing id, staff_id, room_id and slot_start, sorted by slot_start ascending. Two optional query parameters filter the result and may be combined: room_id (an integer) restricts the result to bookings of that room, and date (an ISO-8601 calendar date YYYY-MM-DD, interpreted in UTC) restricts the result to bookings whose slot_start falls on that date. With no query parameters all bookings are returned. A room_id that is not an integer or a date that is not a valid YYYY-MM-DD date returns HTTP 400 with a JSON error message. A room_id that matches no room, or a date with no bookings, returns HTTP 200 with an empty JSON array rather than an error. The endpoint is read-only and does not modify any data.

Acceptance criteria:
- GET /bookings returns HTTP 200 with a JSON array containing every stored booking, each with id, staff_id, room_id and slot_start.
- GET /bookings?room_id={id} returns only bookings whose room_id equals the given value.
- GET /bookings?date=YYYY-MM-DD returns only bookings whose slot_start falls on that UTC date.
- GET /bookings?room_id={id}&date=YYYY-MM-DD applies both filters together.
- GET /bookings?room_id=abc or GET /bookings?date=not-a-date returns HTTP 400 with a JSON error message.
- GET /bookings?room_id={unknown_id} returns HTTP 200 with an empty JSON array.
- A booking created with POST /bookings appears in the GET /bookings result.
- GET /bookings does not create, modify or delete any booking.

### REQ-5.1 - Persist data in SQLite

Refines: UR-6

The system stores staff, rooms and bookings in a SQLite database file whose path is read from the BOOKING_DB_PATH environment variable (default /tmp/booking.db). Data written by one request is visible to all subsequent requests for as long as the database file exists, including across API process restarts that reuse the same file. Persistence across Docker container restarts requires mounting a volume at the database directory and is optional. The bookings table includes the UNIQUE(room_id, slot_start) constraint.

Acceptance criteria:
- Create a room, staff member and booking, then read them back with GET requests; all data is returned.
- Restart the API process with the same BOOKING_DB_PATH and the previously created data is still returned.
- After restart, a duplicate booking for the same room and slot still returns HTTP 409.
- Changing BOOKING_DB_PATH to a new file path results in an empty database at that path.

### REQ-6.1 - Docker deployment

Refines: UR-7

The project provides a Dockerfile that builds an image containing only a Python 3 runtime and the application source; no third-party Python package is installed. The API runs as a single process started with the standard library HTTP server (http.server.ThreadingHTTPServer). The container exposes a configurable HTTP port via the PORT environment variable with default 8000. The SQLite database path is configurable via the BOOKING_DB_PATH environment variable with default /tmp/booking.db. Mounting a volume for the database directory is optional and only needed to preserve data across container restarts.

Acceptance criteria:
- docker build completes successfully without installing any third-party Python package.
- docker run -p 8000:8000 <image> starts the API and GET /health responds on port 8000.
- Setting the PORT environment variable changes the listening port.
- Setting the BOOKING_DB_PATH environment variable changes the database file location.
- Restarting the container with a volume mounted at the database directory preserves all data (optional capability).

### REQ-7.1 - JSON error responses

Refines: UR-4

All error responses with status 400, 404 or 409 from the JSON API endpoints are JSON objects containing a string field error with a human-readable message. Success responses from JSON API endpoints are JSON. The HTML form endpoint POST /ui/bookings is the only exception: it returns HTML error pages. Input validation is implemented by hand in application code; no third-party validation library is used.

Acceptance criteria:
- A validation failure on a JSON API endpoint returns HTTP 400 with Content-Type application/json and an error field.
- An unknown resource on a JSON API endpoint returns HTTP 404 with Content-Type application/json and an error field.
- A booking conflict on a JSON API endpoint returns HTTP 409 with Content-Type application/json and an error field.
- A cancellation attempt within the two-hour minimum notice on DELETE /bookings/{id} returns HTTP 409 with Content-Type application/json and an error field.
- An error from POST /ui/bookings returns an HTML page containing the error message, not JSON.

### REQ-8.1 - No authentication in this version

Refines: UR-9

The API implements no authentication or authorization. All endpoints accept requests without credentials. The deployment documentation states that the API must be deployed only on a trusted internal network and that missing authentication is a documented limitation.

Acceptance criteria:
- POST /staff, POST /rooms and POST /bookings succeed without any authentication header or credential.
- The README or deployment documentation contains a statement that the API has no authentication and must be used only on a trusted internal network.

### REQ-9.1 - Health endpoint

Refines: UR-11

GET /health returns HTTP 200 with Content-Type application/json and body {"status":"ok"} without requiring authentication. The endpoint does not modify any data.

Acceptance criteria:
- GET /health returns HTTP 200 with Content-Type application/json.
- The response body contains the field status with value ok.
- GET /health succeeds without any credential or request body.

### REQ-9.2 - Endpoint list in README

Refines: UR-12

The README contains a plain list of every HTTP endpoint with method, path, purpose, request body or form fields, query parameters, and the success and error status codes. No OpenAPI or Swagger specification is required or produced.

Acceptance criteria:
- The README lists GET /, GET /health, POST /staff, GET /staff/{id}, DELETE /staff/{id}, POST /rooms, GET /rooms, POST /bookings, GET /bookings, GET /bookings/{id}, DELETE /bookings/{id} and POST /ui/bookings.
- Each listed endpoint states its method, path and success status code.
- The README entry for GET /bookings documents the optional room_id and date query parameters.
- The README entry for DELETE /bookings/{id} documents the two-hour minimum cancellation notice and the HTTP 409 response for later cancellation attempts.
- No OpenAPI or Swagger document is required for the deliverable.

### REQ-10.1 - Server-rendered HTML overview page

Refines: UR-13

GET / returns HTTP 200 with Content-Type text/html and a server-rendered HTML page built from the SQLite database on each request. The page lists all rooms (id and name) and all bookings (booking id, room name, slot_start and staff email or staff id), and contains an HTML form to create a booking with inputs for staff, room and slot_start that submits to POST /ui/bookings. The page uses no JavaScript framework and no external client-side dependency.

Acceptance criteria:
- GET / returns HTTP 200 with Content-Type text/html.
- The returned HTML lists every room currently stored.
- The returned HTML lists every booking currently stored.
- The returned HTML contains a form with inputs for staff, room and slot_start that submits to POST /ui/bookings.
- The page contains no JavaScript framework and no external client-side dependency.

### REQ-10.2 - Create booking from the HTML form

Refines: UR-13

POST /ui/bookings accepts application/x-www-form-urlencoded fields staff_id, room_id and slot_start and applies the same validation and conflict rules as POST /bookings. On success it returns HTTP 303 with Location / and the booking is stored. On a validation error it returns HTTP 400, on an unknown staff_id or room_id HTTP 404, and on a slot conflict HTTP 409, each with an HTML page that displays the error message and the booking form again.

Acceptance criteria:
- Submitting the form with valid values returns HTTP 303 with Location / and the booking appears on GET /.
- Submitting a slot that is already booked returns HTTP 409 with an HTML page containing an error message.
- Submitting an invalid slot_start returns HTTP 400 with an HTML page containing an error message.
- Submitting an unknown staff_id or room_id returns HTTP 404 with an HTML page containing an error message.

## Non-functional requirements

- **NFR-1** [Performance]: Under the stated small-office load (up to 20 rooms, 200 staff and about 100 bookings per day), each API request completes in under 500 ms on a laptop. No load testing is required.
- **NFR-2** [Performance]: The system supports at least 20 rooms, 200 staff and 100 bookings per day in a single process.
- **NFR-3** [Security]: No authentication or authorization is implemented; deployment documentation must state that the API is intended only for a trusted internal network.
- **NFR-4** [Privacy/GDPR]: Only the staff email address is stored as personal data; DELETE /staff/{id} removes the email when the staff member has no future bookings.
- **NFR-5** [Availability]: The system runs as a single process; no high-availability, clustering or load-balancing capability is required.
- **NFR-6** [Availability]: The SQLite database file path is taken from BOOKING_DB_PATH (default /tmp/booking.db); data must survive across requests and API process restarts while the file exists. Mounting a Docker volume to survive container restarts is optional.
- **NFR-7** [Usability]: All error responses from JSON API endpoints are JSON objects with a human-readable error message; POST /ui/bookings returns HTML error pages instead.
- **NFR-8** [Privacy/GDPR]: No automatic retention or purge period is required; past bookings are retained unless a staff deletion anonymizes their staff_id.
- **NFR-9** [Usability]: The implementation uses only the Python standard library (http.server.ThreadingHTTPServer, sqlite3, json); no third-party package such as FastAPI, Uvicorn, Pydantic or Flask is installed or imported.

## Clarification questions

- **Q1** [Scope] Which booking rules must the system enforce: maximum booking duration, how far in advance a booking may be made, minimum notice, and whether recurring bookings are supported?
  - Answer: One booking is exactly one hourly slot on the full hour; longer meetings need several bookings. Bookings are allowed only for future slots and at most 30 days in advance. No recurring bookings. A booking can be cancelled only while its slot starts at least 2 hours in the future (version 2.0.0 minimum cancellation notice); later cancellation attempts return HTTP 409 and keep the booking.
- **Q2** [Error Handling] When two staff members attempt to book the same room for the same hour at the same time, what should the system do with the second request?
  - Answer: The first request wins. The second receives HTTP 409 Conflict with a JSON error message. The rule is enforced by a UNIQUE constraint on (room_id, slot_start) in SQLite, so it also holds under concurrent requests.
- **Q3** [Data Persistence] How long must past bookings and staff data be retained, and must a staff member be able to have their personal data deleted on request?
  - Answer: No automatic retention period. A staff member can be deleted with DELETE /staff/{id}, but only if they have no future bookings; otherwise the API returns 409. Only the email address is stored as personal data.
- **Q4** [NFR] What usage level must the system support (number of staff, rooms and bookings per day) and what response time is acceptable for a booking request?
  - Answer: Small office: up to 20 rooms, 200 staff and about 100 bookings per day. A single process is enough. Each request should be answered in under 500 ms on a laptop. No load testing is required.
- **Q5** [Security] How do staff authenticate to the web API, and which distinct roles (for example staff versus room administrator) must exist with different permissions?
  - Answer: No authentication in this version (internal network only, documented as a limitation). There is one role; any caller may create staff, rooms and bookings.

_Status: approved; ambiguous: False_
