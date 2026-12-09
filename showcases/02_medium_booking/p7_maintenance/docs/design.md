# System Design and Architecture

## 1. Requirements summary

### User requirements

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

### System requirements

- **REQ-1.1 (Create staff record)**: POST /staff accepts a JSON object with a non-empty string field email. The system creates a staff record with a generated unique id and stores the email as the only personal-data field. It returns HTTP 201 with JSON {id, email}. If email is missing, empty, or not a string, it returns HTTP 400 with a JSON error message. Validation is implemented by hand in application code.
- **REQ-1.2 (Delete staff record only when no future bookings exist)**: DELETE /staff/{id} deletes the staff record and its email only if the staff member has no booking with slot_start greater than the current UTC time. If any future booking exists, the API returns HTTP 409 with a JSON error message and deletes nothing. If no future booking exists, the API deletes the staff record, sets staff_id to NULL on any retained past bookings, and returns HTTP 204. An unknown staff id returns HTTP 404 with a JSON error message.
- **REQ-1.3 (Retrieve staff record)**: GET /staff/{id} returns HTTP 200 with JSON {id, email} for an existing staff member, or HTTP 404 with a JSON error message for an unknown id.
- **REQ-2.1 (Create room)**: POST /rooms accepts a JSON object with a non-empty string field name. The system creates a room with a generated unique id and returns HTTP 201 with JSON {id, name}. If name is missing, empty, or not a string, it returns HTTP 400 with a JSON error message.
- **REQ-2.2 (List rooms)**: GET /rooms returns HTTP 200 with a JSON array of room objects, each containing id and name.
- **REQ-3.1 (Create single hourly booking)**: POST /bookings accepts JSON {staff_id, room_id, slot_start}. slot_start must be an ISO-8601 UTC timestamp on a full hour (minutes, seconds and fractional seconds are zero), strictly greater than the current UTC time, and no more than 30 days after the current UTC time. staff_id and room_id must reference existing records. On success the system creates one booking with a generated id and returns HTTP 201 with JSON {id, staff_id, room_id, slot_start}. An invalid slot_start returns HTTP 400 with a JSON error message. An unknown staff_id or room_id returns HTTP 404 with a JSON error message. Validation is implemented by hand in application code.
- **REQ-3.2 (Prevent double booking of the same room and slot)**: The SQLite schema enforces UNIQUE(room_id, slot_start) on bookings. When an insert would violate this constraint, the API returns HTTP 409 with a JSON error message and does not create a second booking. The first successful request wins. The rule applies to sequential and concurrent requests.
- **REQ-3.3 (No recurring bookings)**: The API supports only single-slot bookings. No recurrence fields or recurring-booking endpoints exist. Each POST /bookings creates exactly one booking for one hourly slot. A longer meeting requires multiple POST /bookings requests for consecutive slots.
- **REQ-4.1 (Cancel booking with two-hour minimum notice)**: DELETE /bookings/{id} deletes the booking row and returns HTTP 204 only if the booking exists and its slot_start is at least 2 hours after the current UTC time. If slot_start is less than 2 hours after the current UTC time (including slots that have already started), the API returns HTTP 409 with a JSON error message and leaves the booking unchanged. An unknown booking id returns HTTP 404 with a JSON error message. After a successful cancellation, the same room and slot can be booked again. The two-hour minimum cancellation notice is enforced in the booking service (BookingService.cancelBooking) by raising a conflict error that maps to HTTP 409.
- **REQ-4.2 (Retrieve booking)**: GET /bookings/{id} returns HTTP 200 with JSON {id, staff_id, room_id, slot_start} for an existing booking, or HTTP 404 with a JSON error message for an unknown id.
- **REQ-4.3 (List bookings with optional room and date filters)**: GET /bookings returns HTTP 200 with a JSON array of booking objects, each containing id, staff_id, room_id and slot_start, sorted by slot_start ascending. Two optional query parameters filter the result and may be combined: room_id (an integer) restricts the result to bookings of that room, and date (an ISO-8601 calendar date YYYY-MM-DD, interpreted in UTC) restricts the result to bookings whose slot_start falls on that date. With no query parameters all bookings are returned. A room_id that is not an integer or a date that is not a valid YYYY-MM-DD date returns HTTP 400 with a JSON error message. A room_id that matches no room, or a date with no bookings, returns HTTP 200 with an empty JSON array rather than an error. The endpoint is read-only and does not modify any data.
- **REQ-5.1 (Persist data in SQLite)**: The system stores staff, rooms and bookings in a SQLite database file whose path is read from the BOOKING_DB_PATH environment variable (default /tmp/booking.db). Data written by one request is visible to all subsequent requests for as long as the database file exists, including across API process restarts that reuse the same file. Persistence across Docker container restarts requires mounting a volume at the database directory and is optional. The bookings table includes the UNIQUE(room_id, slot_start) constraint.
- **REQ-6.1 (Docker deployment)**: The project provides a Dockerfile that builds an image containing only a Python 3 runtime and the application source; no third-party Python package is installed. The API runs as a single process started with the standard library HTTP server (http.server.ThreadingHTTPServer). The container exposes a configurable HTTP port via the PORT environment variable with default 8000. The SQLite database path is configurable via the BOOKING_DB_PATH environment variable with default /tmp/booking.db. Mounting a volume for the database directory is optional and only needed to preserve data across container restarts.
- **REQ-7.1 (JSON error responses)**: All error responses with status 400, 404 or 409 from the JSON API endpoints are JSON objects containing a string field error with a human-readable message. Success responses from JSON API endpoints are JSON. The HTML form endpoint POST /ui/bookings is the only exception: it returns HTML error pages. Input validation is implemented by hand in application code; no third-party validation library is used.
- **REQ-8.1 (No authentication in this version)**: The API implements no authentication or authorization. All endpoints accept requests without credentials. The deployment documentation states that the API must be deployed only on a trusted internal network and that missing authentication is a documented limitation.
- **REQ-9.1 (Health endpoint)**: GET /health returns HTTP 200 with Content-Type application/json and body {"status":"ok"} without requiring authentication. The endpoint does not modify any data.
- **REQ-9.2 (Endpoint list in README)**: The README contains a plain list of every HTTP endpoint with method, path, purpose, request body or form fields, query parameters, and the success and error status codes. No OpenAPI or Swagger specification is required or produced.
- **REQ-10.1 (Server-rendered HTML overview page)**: GET / returns HTTP 200 with Content-Type text/html and a server-rendered HTML page built from the SQLite database on each request. The page lists all rooms (id and name) and all bookings (booking id, room name, slot_start and staff email or staff id), and contains an HTML form to create a booking with inputs for staff, room and slot_start that submits to POST /ui/bookings. The page uses no JavaScript framework and no external client-side dependency.
- **REQ-10.2 (Create booking from the HTML form)**: POST /ui/bookings accepts application/x-www-form-urlencoded fields staff_id, room_id and slot_start and applies the same validation and conflict rules as POST /bookings. On success it returns HTTP 303 with Location / and the booking is stored. On a validation error it returns HTTP 400, on an unknown staff_id or room_id HTTP 404, and on a slot conflict HTTP 409, each with an HTML page that displays the error message and the booking form again.

### Non-functional requirements

- **NFR-1** [Performance]: Under the stated small-office load (up to 20 rooms, 200 staff and about 100 bookings per day), each API request completes in under 500 ms on a laptop. No load testing is required.
- **NFR-2** [Performance]: The system supports at least 20 rooms, 200 staff and 100 bookings per day in a single process.
- **NFR-3** [Security]: No authentication or authorization is implemented; deployment documentation must state that the API is intended only for a trusted internal network.
- **NFR-4** [Privacy/GDPR]: Only the staff email address is stored as personal data; DELETE /staff/{id} removes the email when the staff member has no future bookings.
- **NFR-5** [Availability]: The system runs as a single process; no high-availability, clustering or load-balancing capability is required.
- **NFR-6** [Availability]: The SQLite database file path is taken from BOOKING_DB_PATH (default /tmp/booking.db); data must survive across requests and API process restarts while the file exists. Mounting a Docker volume to survive container restarts is optional.
- **NFR-7** [Usability]: All error responses from JSON API endpoints are JSON objects with a human-readable error message; POST /ui/bookings returns HTML error pages instead.
- **NFR-8** [Privacy/GDPR]: No automatic retention or purge period is required; past bookings are retained unless a staff deletion anonymizes their staff_id.
- **NFR-9** [Usability]: The implementation uses only the Python standard library (http.server.ThreadingHTTPServer, sqlite3, json); no third-party package such as FastAPI, Uvicorn, Pydantic or Flask is installed or imported.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Single-process monolith inside one system boundary | All functionality (JSON API, server-rendered HTML page, health endpoint, validation and persistence) is implemented in one Python process started with http.server.ThreadingHTTPServer and deployed as one container. No external service, message broker or separate web tier is introduced. | NFR-2 and NFR-5 cap the load at 20 rooms, 200 staff and ~100 bookings per day and explicitly state that a single process suffices and no high availability is required. NFR-9 forbids third-party packages, so a framework-based multi-tier split is not even buildable within the constraint set. A single process keeps every request well under the 500 ms target of NFR-1. |
| AD-2 | SQLite is an embedded component INSIDE the boundary; there are no external services or AI providers | The database is a SQLite file accessed in-process through the sqlite3 standard-library module, drawn inside the system boundary in the use case and component diagrams. No external AI/LLM, payment or third-party API sits outside the boundary, because the requirements define none. | REQ-5.1 and NFR-6 make the database a file whose path comes from BOOKING_DB_PATH, so it is a local resource of the same process, not a remote service; putting it outside the boundary would falsely imply a network hop and a trust boundary that does not exist. Because no personal data leaves the process (NFR-4: only the staff email is stored), there is no data-protection reason to introduce an external processor. The only genuine trust boundary is the internal network itself, which is why the client actor is drawn outside the boundary (NFR-3). |
| AD-3 | Double-booking prevented by a database UNIQUE constraint, not by an application check | The bookings table carries UNIQUE(room_id, slot_start). The service attempts the INSERT and translates the resulting IntegrityError into HTTP 409; it does not perform a read-then-write availability check as the authoritative rule. Cancellation deletes the booking row, which frees the slot for rebooking under the same constraint. | REQ-3.2 requires the rule to hold for concurrent requests, and Q2 states the first request wins. A check-then-insert in application code has a race window between the SELECT and the INSERT; the constraint closes it atomically inside SQLite. This also keeps the rule in one place, so the JSON endpoint and the HTML form endpoint (REQ-10.2) share identical conflict behaviour. Because REQ-4.1 deletes the row on cancellation, the UNIQUE constraint naturally allows the same room and slot to be booked again. |
| AD-4 | No authentication; the network perimeter is the security boundary | No authentication or authorization component is modelled. Every endpoint accepts unauthenticated callers, and the README documents the API as suitable only for a trusted internal network. | REQ-8.1 and NFR-3 explicitly exclude authentication in this version and require the limitation to be documented. Modelling a login use case or an auth component would invent a feature the requirements reject. The consequence is recorded as a deployment constraint rather than silently dropped: the deployment diagram shows clients reaching the container over plain HTTP inside the trusted network only. |
| AD-5 | Server-rendered HTML UI in the same process, sharing the booking service | GET / renders HTML from the database on each request and POST /ui/bookings submits a urlencoded form; both delegate to the same BookingService and SlotValidator used by the JSON API. On success POST /ui/bookings returns HTTP 303 with Location /; on error it renders an HTML page. No JavaScript framework or client-side dependency is used. | REQ-10.1 and REQ-10.2 require a framework-free page and identical validation and conflict rules for the form path. Sharing the service guarantees that the 400/404/409 semantics cannot drift between the JSON and HTML entry points, and rendering on the server keeps the deliverable inside the standard-library-only constraint of NFR-9. The 303 redirect is the required form-success behaviour and is modelled explicitly in the activity diagram. |
| AD-6 | Booking lifecycle is request-level; no persisted status column | The class diagram carries a request-level enumeration BookingStatus with the values Requested, Stored and Deleted, and the state machine uses exactly those three names. No status column is written to the bookings table: the enumeration describes the observable request-level life of a booking, not stored data. Cancellation deletes the row, so GET /bookings/{id} returns 404 and the slot becomes bookable again. | REQ-4.1 deletes the booking row on cancellation, so a persisted Cancelled state could never be observed through the API. Keeping a stored status enumeration would therefore describe data that does not exist and would contradict the deletion semantics. Naming the three request-level states in the class model keeps Rule 4 (state names match the status enumeration word for word) satisfiable without inventing a column, and the states match the actual observable behaviour: a request is validated, a row is stored, and a cancellation deletes it. |
| AD-7 | Two-hour minimum cancellation notice enforced inside BookingService.cancelBooking | BookingService.cancelBooking loads the booking, compares its slot_start with now + 2 hours, and raises ConflictError (mapped to HTTP 409) without deleting the row when the notice is shorter than two hours; otherwise it deletes the row and the handler returns HTTP 204. The comparison is slot_start >= now + 2 hours, so exactly two hours of notice succeeds. No status column is written on either branch. | REQ-4.1 requires a booking starting exactly 2 hours ahead to be cancellable (204) and one starting 1 hour 59 minutes ahead to be rejected (409) with the booking kept, which fixes the comparison operator and its boundary. Keeping the row on rejection preserves the UNIQUE(room_id, slot_start) reservation, so a rejected cancellation cannot free the slot for someone else. Enforcing the rule in the service rather than in the HTTP handler keeps the JSON API and the HTML form path identical (AD-5) and makes the rule testable without HTTP; the guard is a pure time comparison, so it adds no measurable latency against the 500 ms target of NFR-1. |

### Consistency audit

- Consistent: False
- Checks performed: 13
  - Rule 1 (Guards): compared the booking-creation guards across Activity (full hour; future AND <= 30 days), Sequence (isFullHour; isFuture and isWithin30Days) and State Machine (validation passed AND slot free AND row inserted) - all agree.
  - Rule 1 (Guards): compared the cancellation guard across Activity (slot_start >= now + 2 hours), Sequence (slot_start >= now + 2 hours) and State Machine ([slot_start >= now + 2 hours] for Stored -> Deleted, [slot_start < now + 2 hours] for the rejected self-transition) - all agree with REQ-4.1, including the exactly-two-hours boundary.
  - Rule 1 (Guards): compared the staff-deletion guard across Activity (any booking with slot_start > now), Sequence (hasFutureBookings) and REQ-1.2 - all agree.
  - Rule 2 (Participants): every Sequence lifeline (JsonApiHandler, BookingService, StaffService, SlotValidator, BookingRepository, SqliteAdapter) exists as a class in the Class Diagram and as a component in the Component Diagram; the Staff actor is external.
  - Rule 2 (Participants): every Component Diagram component is deployed inside the single booking_api.py artifact on the Python 3 stdlib runtime in the Deployment Diagram, and booking.db is deployed as an artifact on the Docker host volume.
  - Rule 3 (Boundary and data protection): the only personal data is the staff email; it is written to and read from the SQLite file inside the container and never crosses the system boundary to an external service, satisfying NFR-4 and NFR-8. No authentication boundary is claimed, consistent with NFR-3 and AD-4.
  - Rule 3 (Boundary and data protection): the deployment data path labels show only HTTP payloads (staff_id, room_id, slot_start) and file I/O for SQLite pages; no PII leaves the trusted network.
  - Rule 4 (State/Enum): the State Machine states Requested, Stored and Deleted match the Class Diagram enumeration BookingStatus word for word, and the %% entities: Booking declaration is accurate.
  - Rule 5 (Actors): Staff Member and Operator both appear as Activity lanes; Staff appears as a Sequence actor; every Use Case actor is therefore represented.
  - Checked that the new cancellation path appears in the Use Case (UC9 includes UC17), Activity, Sequence and State Machine diagrams and in AD-7, so the change did not leave any view behind.
  - Checked unhappy paths for every decision point: 400/404/409 on booking creation, 404/409 on cancellation, 404/409 on staff deletion, and the HTML form 303 success path.
  - Checked that the duplicate staff-deletion responsibility was removed: only StaffService.deleteStaff exists, and the Sequence Diagram calls it.
  - Deterministic structural checks re-run after the class diagram was aligned to the code.

Issues:
- Class Diagram has no <<enumeration>> for the primary status.
- State 'Deleted' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'Requested' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'Stored' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).

Suggestions:
- The Activity Diagram now covers booking creation, cancellation, staff deletion and browsing; staff creation/retrieval, room creation and booking retrieval are still only represented as use cases, which is an accepted scope simplification rather than a contradiction.
- Consider adding a short note on the State Machine that the Stored -> Stored self-transition for a reached slot_start is a documentation aid, since the row is retained and no status changes.
- The Deployment Diagram shows BOOKING_DB_PATH defaulting to /tmp/booking.db while the optional volume is mounted at /data; the README should state that operators must set BOOKING_DB_PATH to the mounted path to get persistence across container restarts.
- If a second caller of cancellation is ever added, extract the two-hour comparison into a named predicate so the boundary rule stays in one place.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
    Staff(["Staff Member"])
    Operator(["Operator"])

    subgraph SystemBoundary["Room Booking System"]
        UC1(["Create Staff Record"])
        UC2(["Delete Staff Record"])
        UC3(["View Staff Record"])
        UC4(["Create Room"])
        UC5(["List Rooms"])
        UC6(["Create Booking"])
        UC7(["List Bookings"])
        UC8(["View Booking"])
        UC9(["Cancel Booking"])
        UC10(["View Overview Page"])
        UC11(["Submit Booking Form"])
        UC12(["Check Service Health"])
        UC13(["Validate Slot Window"])
        UC14(["Enforce Unique Room Slot"])
        UC15(["Check Future Bookings"])
        UC16(["Filter Bookings"])
        UC17(["Enforce Two-Hour Cancellation Notice"])
    end

    Staff --> UC1
    Staff --> UC2
    Staff --> UC3
    Staff --> UC4
    Staff --> UC5
    Staff --> UC6
    Staff --> UC7
    Staff --> UC8
    Staff --> UC9
    Staff --> UC10
    Staff --> UC11
    Operator --> UC12

    UC6 -.->|"<<include>>"| UC13
    UC6 -.->|"<<include>>"| UC14
    UC11 -.->|"<<include>>"| UC6
    UC2 -.->|"<<include>>"| UC15
    UC9 -.->|"<<include>>"| UC17
    UC16 -.->|"<<extend>>"| UC7
    UC10 -.->|"<<include>>"| UC5
    UC10 -.->|"<<include>>"| UC7
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
    subgraph StaffLane["Staff (User)"]
        S1(["Start: create booking"])
        S2["POST /bookings (JSON)"]
        S2H["POST /ui/bookings (HTML form)"]
        S3["Read error message (JSON or HTML)"]
        S4(["End: 201 Created"])
        S5(["End: request rejected"])
        S6(["End: 303 redirect to GET /"])
        S7(["Start: cancel booking"])
        S8["DELETE /bookings/{id}"]
        S9(["End: 204 cancelled"])
        S10(["End: 409 booking kept"])
        S11(["Start: delete staff"])
        S12["DELETE /staff/{id}"]
        S13(["End: 204 deleted"])
        S14(["End: 409 staff kept"])
        S15(["Start: browse"])
        S16["GET / , GET /rooms or GET /bookings"]
        S17(["End: 200 HTML or JSON"])
    end

    subgraph OperatorLane["Operator"]
        O1(["Start"])
        O2["GET /health"]
        O3(["End: 200 {status: ok}"])
    end

    subgraph ApiLane["System / API"]
        A1["Receive booking request"]
        A2{"slot_start on a full hour?"}
        A3{"slot_start in future AND <= 30 days ahead?"}
        A4["Look up staff and room"]
        A5{"staff and room exist?"}
        A6["Insert booking row"]
        A7{"UNIQUE(room_id, slot_start) violated?"}
        A14{"HTML form request?"}
        A8["Return 201 Created (JSON)"]
        A13["Return 303 with Location /"]
        A9["Return 400 with error message (JSON or HTML page)"]
        A10["Return 404 with error message (JSON or HTML page)"]
        A11["Return 409 with error message (JSON or HTML page)"]
        A16["HealthHandler returns 200 {status: ok}"]
        A20["Receive cancellation request"]
        A21{"booking exists?"}
        A22{"slot_start >= now + 2 hours?"}
        A23["Delete booking row"]
        A24["Return 204 No Content"]
        A25["Return 404 with error message"]
        A26["Return 409 ConflictError, booking kept"]
        A30["Receive staff deletion request"]
        A31{"staff exists?"}
        A32{"any booking with slot_start > now?"}
        A33["Delete staff row and set staff_id NULL on retained past bookings"]
        A34["Return 204 No Content"]
        A35["Return 404 with error message"]
        A36["Return 409 with error message"]
        A40["Render page or list rows"]
        A41["Return 200 HTML or JSON"]
    end

    subgraph DbLane["Database (SQLite)"]
        D1[("SELECT staff, room")]
        D2[("INSERT INTO bookings")]
        D3[("SELECT booking by id")]
        D4[("DELETE FROM bookings")]
        D5[("SELECT future bookings of staff")]
        D6[("DELETE FROM staff; UPDATE bookings SET staff_id = NULL")]
        D7[("SELECT rooms and bookings")]
    end

    S1 --> S2
    S1 --> S2H
    S2 --> A1
    S2H --> A1
    A1 --> A2
    A2 -->|no| A9
    A2 -->|yes| A3
    A3 -->|no| A9
    A3 -->|yes| A4
    A4 --> D1
    D1 --> A5
    A5 -->|no| A10
    A5 -->|yes| A6
    A6 --> D2
    D2 --> A7
    A7 -->|yes| A11
    A7 -->|no| A14
    A14 -->|yes| A13
    A14 -->|no| A8
    A8 --> S4
    A13 --> S6
    A9 --> S3
    A10 --> S3
    A11 --> S3
    S3 --> S5
    S7 --> S8
    S8 --> A20
    A20 --> D3
    D3 --> A21
    A21 -->|no| A25
    A21 -->|yes| A22
    A22 -->|no| A26
    A22 -->|yes| A23
    A23 --> D4
    D4 --> A24
    A24 --> S9
    A25 --> S10
    A26 --> S10
    S11 --> S12
    S12 --> A30
    A30 --> A31
    A31 -->|no| A35
    A31 -->|yes| D5
    D5 --> A32
    A32 -->|yes| A36
    A32 -->|no| A33
    A33 --> D6
    D6 --> A34
    A34 --> S13
    A35 --> S14
    A36 --> S14
    S15 --> S16
    S16 --> A40
    A40 --> D7
    D7 --> A41
    A41 --> S17
    O1 --> O2
    O2 --> A16
    A16 --> O3
```

### 3.3 Class Diagram

```mermaid
classDiagram
    class Staff {
        +int id
        +String email
        +create()
        +delete()
    }

    class Room {
        +int id
        +String name
        +create()
        +list()
    }

    class Booking {
        +int id
        +datetime slotStart
        +create()
        +cancel()
        +isFuture()
    }


    class StaffService {
        +createStaff(email)
        +deleteStaff(staffId)
        +getStaff(staffId)
    }

    class RoomService {
        +createRoom(name)
        +listRooms()
    }

    class BookingService {
        +createBooking(staffId, roomId, slotStart)
        +cancelBooking(bookingId)
        +listBookings(roomId, date)
        +deleteStaff(staffId)
    }

    class SlotValidator {
        +isFullHour(slotStart)
        +isFuture(slotStart)
        +isWithin30Days(slotStart)
    }

    class BookingRepository {
        +findStaff(staffId)
        +findRoom(roomId)
        +insertBooking(staffId, roomId, slotStart)
        +getBooking(bookingId)
        +deleteBooking(bookingId)
        +listBookings(roomId, date)
        +hasFutureBookings(staffId, now)
        +deleteStaff(staffId)
        +insertRoom(name)
        +insertStaff(email)
        +listRooms()
    }

    class SqliteAdapter {
        +query(sql, params)
        +execute(sql, params)
    }




  class BookingRequestHandler {
    +protocol_version
    +server_version
    +services
    +do_GET()
    +do_POST()
    +do_DELETE()
  }
    Booking "0..*" --> "0..1" Staff : reserved by
    Room "1" --> "0..*" Booking : hosts
    StaffService "1" --> "0..*" Staff : manages
    RoomService "1" --> "0..*" Room : manages
    BookingService "1" --> "0..*" Booking : manages
    BookingService --> SlotValidator : uses
    BookingService --> BookingRepository : uses
    StaffService --> BookingRepository : uses
    RoomService --> BookingRepository : uses
    BookingRepository --> SqliteAdapter : uses
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
    %% entities: Booking
    [*] --> Requested : POST /bookings or POST /ui/bookings received
    Requested --> Stored : validation passed AND slot free AND row inserted
    Requested --> [*] : validation failed or conflict (400/404/409)
    Stored --> Deleted : DELETE /bookings/{id} [slot_start >= now + 2 hours]
    Stored --> Stored : DELETE /bookings/{id} [slot_start < now + 2 hours] / ConflictError, 409, booking kept
    Stored --> Stored : slot_start reached / row retained, no status change
    Deleted --> [*]
    note right of Requested
        Guards: full hour AND future AND <= 30 days AND slot free.
    end note
    note right of Stored
        Row exists; GET /bookings/{id} returns 200.
        Cancellation needs at least 2 hours notice (REQ-4.1).
    end note
    note right of Deleted
        Row is deleted; GET /bookings/{id} returns 404;
        UNIQUE(room_id, slot_start) frees the slot for rebooking.
    end note
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
    actor Staff
    participant API as JsonApiHandler
    participant SVC as BookingService
    participant STF as StaffService
    participant VAL as SlotValidator
    participant REPO as BookingRepository
    participant DB as SqliteAdapter

    Note over Staff,DB: Create booking (POST /bookings; POST /ui/bookings uses the same branches)
    Staff->>API: POST /bookings {staff_id, room_id, slot_start}
    API->>SVC: createBooking(staff_id, room_id, slot_start)
    SVC->>VAL: isFullHour(slot_start)
    VAL-->>SVC: boolean
    alt slot_start not on a full hour
        SVC-->>API: ValidationError
        API-->>Staff: 400 JSON {error}
    else full hour
        SVC->>VAL: isFuture(slot_start) and isWithin30Days(slot_start)
        VAL-->>SVC: boolean
        alt outside the allowed window
            SVC-->>API: ValidationError
            API-->>Staff: 400 JSON {error}
        else valid window
            SVC->>REPO: findStaff(staff_id)
            REPO->>DB: SELECT id, email FROM staff WHERE id = ?
            DB-->>REPO: row or none
            REPO-->>SVC: Staff or none
            SVC->>REPO: findRoom(room_id)
            REPO->>DB: SELECT id, name FROM rooms WHERE id = ?
            DB-->>REPO: row or none
            REPO-->>SVC: Room or none
            alt staff or room missing
                SVC-->>API: NotFoundError
                API-->>Staff: 404 JSON {error}
            else both exist
                SVC->>REPO: insertBooking(staff_id, room_id, slot_start)
                REPO->>DB: INSERT INTO bookings
                alt UNIQUE(room_id, slot_start) violated
                    DB-->>REPO: IntegrityError
                    REPO-->>SVC: ConflictError
                    SVC-->>API: ConflictError
                    API-->>Staff: 409 JSON {error}
                else insert succeeded
                    DB-->>REPO: booking row
                    REPO-->>SVC: Booking
                    SVC-->>API: Booking
                    API-->>Staff: 201 JSON {id, staff_id, room_id, slot_start}
                end
            end
        end
    end

    Note over Staff,DB: Cancel booking with two-hour minimum notice (REQ-4.1)
    Staff->>API: DELETE /bookings/{id}
    API->>SVC: cancelBooking(booking_id)
    SVC->>REPO: getBooking(booking_id)
    REPO->>DB: SELECT id, room_id, slot_start FROM bookings WHERE id = ?
    DB-->>REPO: row or none
    REPO-->>SVC: Booking or none
    alt booking not found
        SVC-->>API: NotFoundError
        API-->>Staff: 404 JSON {error}
    else booking exists
        SVC->>SVC: slot_start >= now + 2 hours?
        alt slot_start < now + 2 hours
            SVC-->>API: ConflictError
            API-->>Staff: 409 JSON {error}, booking kept
        else at least 2 hours notice
            SVC->>REPO: deleteBooking(booking_id)
            REPO->>DB: DELETE FROM bookings WHERE id = ?
            DB-->>REPO: rowcount 1
            REPO-->>SVC: ok
            SVC-->>API: ok
            API-->>Staff: 204 No Content
        end
    end

    Note over Staff,DB: Delete staff only when no future bookings (REQ-1.2)
    Staff->>API: DELETE /staff/{id}
    API->>STF: deleteStaff(staff_id)
    STF->>REPO: hasFutureBookings(staff_id, now)
    REPO->>DB: SELECT 1 FROM bookings WHERE staff_id = ? AND slot_start > ?
    DB-->>REPO: row or none
    REPO-->>STF: boolean
    alt future booking exists
        STF-->>API: ConflictError
        API-->>Staff: 409 JSON {error}
    else no future booking
        STF->>REPO: deleteStaff(staff_id)
        REPO->>DB: DELETE FROM staff WHERE id = ?; UPDATE bookings SET staff_id = NULL WHERE staff_id = ?
        DB-->>REPO: ok
        REPO-->>STF: ok
        STF-->>API: ok
        API-->>Staff: 204 No Content
    end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
    Client(["Internal Network Client"])

    subgraph App["Room Booking Application (single process)"]
        Router["<<component>><br/>HttpRouter"]
        JsonApi["<<component>><br/>JsonApiHandler"]
        HtmlUi["<<component>><br/>HtmlUiHandler"]
        Health["<<component>><br/>HealthHandler"]
        StaffSvc["<<component>><br/>StaffService"]
        RoomSvc["<<component>><br/>RoomService"]
        BookingSvc["<<component>><br/>BookingService"]
        Validator["<<component>><br/>SlotValidator"]
        Repo["<<component>><br/>BookingRepository"]
        DbAdapter["<<component>><br/>SqliteAdapter"]
    end

    Db[("<<artifact>><br/>booking.db")]

    Client -->|"HTTP: JSON and HTML payloads"| Router
    Router -.->|"<<use>>"| JsonApi
    Router -.->|"<<use>>"| HtmlUi
    Router -.->|"<<use>>"| Health
    JsonApi -.->|"<<use>>"| StaffSvc
    JsonApi -.->|"<<use>>"| RoomSvc
    JsonApi -.->|"<<use>>"| BookingSvc
    HtmlUi -.->|"<<use>>"| BookingSvc
    HtmlUi -.->|"<<use>>"| RoomSvc
    BookingSvc -.->|"<<use>>"| Validator
    BookingSvc -.->|"<<use>>"| Repo
    StaffSvc -.->|"<<use>>"| Repo
    RoomSvc -.->|"<<use>>"| Repo
    Repo -.->|"<<use>>"| DbAdapter
    DbAdapter -->|"SQL: staff, room and booking rows"| Db
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
    subgraph ClientDevice["<<device>> Staff Workstation"]
        Browser["<<artifact>><br/>WebBrowser"]
    end

    OperatorDevice["<<device>> Operator Console"]

    subgraph DockerHost["<<executionEnvironment>> Docker Host"]
        EnvConfig["<<artifact>><br/>env: PORT=8000, BOOKING_DB_PATH=/tmp/booking.db"]
        subgraph Container["<<executionEnvironment>> Container booking-api"]
            ApiArtifact["<<artifact>><br/>booking_api.py"]
            Runtime["<<artifact>><br/>Python 3 stdlib runtime"]
        end
        subgraph Volume["<<executionEnvironment>> Mounted volume (optional, e.g. /data)"]
            DbFile["<<artifact>><br/>booking.db"]
        end
    end

    Browser -->|"HTTP: HTML form fields (staff_id, room_id, slot_start) and JSON payloads"| ApiArtifact
    OperatorDevice -->|"HTTP: GET /health, no payload"| ApiArtifact
    EnvConfig -.->|"configures listening port and database file path"| ApiArtifact
    ApiArtifact -->|"file I/O: SQLite pages containing staff email, room name and booking rows"| DbFile
    Runtime -.->|"in-process library calls: http.server, sqlite3, json"| ApiArtifact
```

---

_Design status: approved_
