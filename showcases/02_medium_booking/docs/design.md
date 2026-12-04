# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: Staff can create and delete staff records through the web API, with deletion blocked while the staff member has future bookings.
- UR-2: Staff can create and list meeting rooms through the web API.
- UR-3: Staff can create a booking for exactly one hourly slot in a meeting room, only for future slots up to 30 days ahead.
- UR-4: The system prevents two bookings for the same room and slot, returning HTTP 409 to the losing request.
- UR-5: Staff can cancel a booking before its slot starts, freeing the slot for rebooking.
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
- **REQ-4.1 (Cancel booking before slot start)**: DELETE /bookings/{id} deletes the booking row and returns HTTP 204 if the booking exists and slot_start is greater than the current UTC time. If slot_start is less than or equal to the current UTC time, the API returns HTTP 409 with a JSON error message and leaves the booking unchanged. An unknown booking id returns HTTP 404 with a JSON error message. After a successful cancellation, the same room and slot can be booked again.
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
| AD-6 | Booking lifecycle is request-level; no persisted status column | BookingStatus and the status attribute are removed from the class diagram. The state machine models only the request-level life of a booking: Requested, Stored and Deleted. Cancellation deletes the row, so GET /bookings/{id} returns 404 and the slot becomes bookable again. | REQ-4.1 deletes the booking row on cancellation, so a persisted Cancelled state could never be observed through the API. Keeping a status enumeration would therefore describe data that does not exist and would contradict the deletion semantics. The request-level states match the actual observable behaviour: a request is validated, a row is stored, and a cancellation deletes it. |

### Consistency audit

- Consistent: False
- Checks performed: 10
  - Mapped every system requirement to the use-case diagram and to at least one activity or sequence path.
  - Compared booking-creation guards across Activity (full hour; future and <= 30 days), Sequence (isFullHour; isFuture and isWithin30Days) and State Machine (validation passed AND slot free AND row inserted).
  - Compared the cancellation guard in the State Machine with REQ-4.1 (DELETE only when slot_start > now; otherwise 409).
  - Checked all Sequence lifelines against Class Diagram classes and Component Diagram components.
  - Checked that every Component Diagram component is deployed inside the single booking_api.py artifact on the Python 3 stdlib runtime.
  - Checked data paths for NFR-4 privacy, NFR-1/NFR-2 latency and NFR-6 persistence; no external service or third-party processor appears.
  - Checked Rule 4 state names against the class model; AD-6 documents that there is no persisted status enumeration, so the absence of a status enum is treated as a documented simplification rather than an automatic contradiction.
  - Checked Rule 5 actors: Staff Member and Operator appear in Activity lanes; Staff appears as a Sequence actor.
  - Checked unhappy paths for the decision points present in the Activity and Sequence diagrams.
  - Checked the HTML form success path (303 Location /), health path, and staff-deletion nullable staff_id semantics.

Issues:
- Activity and Sequence diagrams only contain paths for booking creation (JSON and HTML form) and health. REQ-1.1, REQ-1.2, REQ-1.3, REQ-2.1, REQ-2.2, REQ-4.1, REQ-4.2, REQ-4.3 and REQ-10.1 are represented by use cases but have no path in either the Activity or Sequence diagram, so the requirement-to-path coverage check fails for those requirements.
- REQ-4.1's rejected-cancellation path (DELETE /bookings/{id} at or after slot_start returns 409 and leaves the booking unchanged) is not represented in the Activity or Sequence diagrams; the State Machine only shows Stored -> Deleted when slot_start > now and has no transition/branch for a rejected late cancellation.
- Class Diagram has no <<enumeration>> for the primary status.
- State 'Deleted' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'Requested' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'Stored' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).

Suggestions:
- Add Activity/Sequence paths for staff create/delete/retrieve, room create/list, booking retrieve/list/filter and the GET / overview page, or explicitly narrow the diagram scope in the documentation.
- Model the staff-deletion flow (UC2 including UC15): future-booking check, 409/204 outcomes, and setting staff_id to NULL on retained past bookings.
- Model the late-cancellation 409 branch explicitly in the Activity/Sequence diagrams, in addition to the successful Stored -> Deleted transition.
- Align component names with class names (BookingSvc vs BookingService, StaffSvc vs StaffService, RoomSvc vs RoomService) to make traceability easier.
- Clarify why BookingService.deleteStaff and StaffService.deleteStaff both exist; either remove the duplicate responsibility or document the delegation.
- Show PORT and BOOKING_DB_PATH on the deployment diagram; the default /tmp/booking.db and optional /data volume are configurable, so the diagram should not imply a fixed path.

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
    UC16 -.->|"<<extend>>"| UC7
    UC10 -.->|"<<include>>"| UC5
    UC10 -.->|"<<include>>"| UC7
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
    subgraph StaffLane["Staff (User)"]
        S1(["Start"])
        S2["Submit booking via POST /bookings (JSON)"]
        S2H["Submit booking via POST /ui/bookings (HTML form)"]
        S3["Read error message (JSON or HTML)"]
        S4(["End: booking created (201)"])
        S5(["End: request rejected"])
        S6(["End: redirected to GET / (303)"])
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
    end

    subgraph DbLane["Database (SQLite)"]
        D1[("SELECT staff, room")]
        D2[("INSERT INTO bookings")]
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
        +deleteBooking(bookingId)
        +listBookings(roomId, date)
    }

    class SqliteAdapter {
        +query(sql, params)
        +execute(sql, params)
    }

    Booking "0..*" --> "0..1" Staff : reserved by
    Room "1" --> "0..*" Booking : hosts
    StaffService "1" --> "0..*" Staff : manages
    RoomService "1" --> "0..*" Room : manages
    BookingService "1" --> "0..*" Booking : manages
    BookingService --> SlotValidator : uses
    BookingService --> BookingRepository : uses
    BookingRepository --> SqliteAdapter : uses
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
    %% entities: Booking
    [*] --> Requested : POST /bookings or POST /ui/bookings received
    Requested --> Stored : validation passed AND slot free AND row inserted
    Requested --> [*] : validation failed or conflict (400/404/409)
    Stored --> Deleted : DELETE /bookings/{id} [slot_start > now]
    Stored --> [*] : slot_start reached (row retained)
    Deleted --> [*]
    note right of Requested
        Guards: full hour AND future AND <= 30 days AND slot free.
    end note
    note right of Stored
        Row exists; GET /bookings/{id} returns 200.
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
    participant VAL as SlotValidator
    participant REPO as BookingRepository
    participant DB as SqliteAdapter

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
            REPO->>DB: SELECT id, email FROM staff
            DB-->>REPO: row or none
            REPO-->>SVC: Staff or none
            SVC->>REPO: findRoom(room_id)
            REPO->>DB: SELECT id, name FROM rooms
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
    Note over API,Staff: POST /ui/bookings uses the same validation and conflict branches; success returns 303 Location / (see Activity Diagram).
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
        subgraph Container["<<executionEnvironment>> Container booking-api"]
            ApiArtifact["<<artifact>><br/>booking_api.py"]
            Runtime["<<artifact>><br/>Python 3 stdlib runtime"]
        end
        subgraph Volume["<<executionEnvironment>> Mounted volume /data"]
            DbFile["<<artifact>><br/>booking.db"]
        end
    end

    Browser -->|"HTTP: HTML form fields (staff_id, room_id, slot_start) and JSON payloads"| ApiArtifact
    OperatorDevice -->|"HTTP: GET /health, no payload"| ApiArtifact
    ApiArtifact -->|"file I/O: SQLite pages containing staff email, room name and booking rows"| DbFile
    Runtime -.->|"in-process library calls: http.server, sqlite3, json"| ApiArtifact
```

---

_Design status: approved_
