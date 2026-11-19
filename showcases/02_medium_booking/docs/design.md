# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: Staff members can reserve a meeting room for a specific hourly slot through a web API.
- UR-2: The system guarantees that a room can never be booked twice for the same date and hour.
- UR-3: Staff members and rooms are recorded with the attributes needed for booking (staff email; room name and capacity).
- UR-4: All bookings, staff and room data are stored persistently and survive application and container restarts.
- UR-5: The system is packaged and deployable as a Docker container with a single documented command.
- UR-6: The system operates entirely self-contained with no external AI services or outbound third-party calls.

### System requirements

- **REQ-1.1 (Create staff member)**: The API exposes POST /staff accepting a JSON body with a required 'email' field. The email must be a syntactically valid address (contains exactly one '@' with non-empty local and domain parts) and is stored case-insensitively normalised to lower case. Email must be unique across all staff. On success the API returns HTTP 201 with the created staff record including a generated integer 'id' and the stored 'email'. A duplicate email returns HTTP 409 with a JSON error body. A missing or malformed email returns HTTP 422.
- **REQ-1.2 (Read staff members)**: The API exposes GET /staff returning HTTP 200 with a JSON array of all staff records, and GET /staff/{id} returning HTTP 200 with a single staff record or HTTP 404 with a JSON error body when the id does not exist.
- **REQ-2.1 (Create room)**: The API exposes POST /rooms accepting a JSON body with a required non-empty 'name' (1-100 characters) and a required integer 'capacity' greater than 0. Room names are unique (case-insensitive). On success the API returns HTTP 201 with the created room including a generated integer 'id', 'name' and 'capacity'. A duplicate name returns HTTP 409; an invalid capacity (0, negative, non-integer) returns HTTP 422.
- **REQ-2.2 (Read rooms)**: The API exposes GET /rooms returning HTTP 200 with a JSON array of all rooms, and GET /rooms/{id} returning HTTP 200 with a single room or HTTP 404 when the id does not exist.
- **REQ-3.1 (Create hourly booking)**: The API exposes POST /bookings accepting a JSON body with 'room_id' (integer), 'staff_id' (integer) and 'slot_start' (ISO-8601 date-time that must be aligned to a whole hour, i.e. minutes, seconds and microseconds are zero, and must include an explicit timezone offset or be interpreted as UTC). The booking covers exactly one hour starting at 'slot_start'. On success the API returns HTTP 201 with the booking record containing a generated integer 'id', 'room_id', 'staff_id', 'slot_start' and 'slot_end' (slot_start + 1 hour).
- **REQ-3.2 (Reject double bookings)**: A booking is a duplicate when an existing booking has the same 'room_id' and the same 'slot_start' (compared as UTC instants). The system must reject any duplicate with HTTP 409 and a JSON error body, and must not create or modify any record. Different rooms at the same slot, and the same room at different slots, are both permitted.
- **REQ-3.3 (Atomic conflict handling under concurrent requests)**: Uniqueness of (room_id, slot_start) must be enforced by a database-level UNIQUE constraint on the bookings table, not only by an application-level pre-check. When multiple concurrent requests target the same room and slot, exactly one must succeed with HTTP 201 and all others must fail with HTTP 409; the database must contain exactly one booking row for that room and slot.
- **REQ-3.4 (Query bookings)**: The API exposes GET /bookings returning HTTP 200 with a JSON array of bookings, supporting optional query filters 'room_id', 'staff_id' and 'date' (ISO date, YYYY-MM-DD, matched against the UTC date of slot_start). Filters combine with AND semantics. An unknown room_id or staff_id filter returns HTTP 200 with an empty array.
- **REQ-3.5 (Cancel a booking)**: The API exposes DELETE /bookings/{id}. On success it returns HTTP 204 with an empty body and removes the booking, freeing the slot for a new booking. A non-existent id returns HTTP 404.
- **REQ-4.1 (Persistent SQLite storage)**: All staff, room and booking data must be stored in a single SQLite database file whose path is configurable via the environment variable DATABASE_URL (default sqlite:///./data/bookings.db). The schema (tables staff, rooms, bookings with the uniqueness constraint from REQ-3.3) must be created automatically at application startup if absent. Data must be committed before the API returns a success response.
- **REQ-4.2 (Docker deployment)**: The repository must contain a Dockerfile that builds the FastAPI application on a pinned Python base image and starts it with a Uvicorn server on port 8000, plus a docker-compose.yml that mounts a named volume or host directory at the database directory so data survives container recreation. The service must be startable with the single command 'docker compose up --build'.
- **REQ-5.1 (API documentation and error format)**: The API must expose interactive OpenAPI documentation at GET /docs and the machine-readable schema at GET /openapi.json, covering all endpoints in REQ-1 to REQ-3. All error responses (4xx and 5xx) must be JSON objects containing a 'detail' field.
- **REQ-6.1 (No external AI or third-party services)**: The application must not call any external AI service or any third-party network endpoint at runtime. All logic (validation, conflict detection, persistence) is implemented locally in the FastAPI application and SQLite. The only runtime dependencies are the Python packages declared in the project's dependency file.

### Non-functional requirements

- **NFR-1** [Performance]: With a seeded dataset of 50 rooms, 500 staff and 1,000 bookings per day, POST /bookings and GET /bookings must have a 95th-percentile response time below 300 ms and a 99th-percentile below 800 ms, measured over 1,000 sequential requests on the reference container (1 vCPU, 1 GB RAM).
- **NFR-2** [Performance]: The service must sustain at least 20 concurrent booking requests per second for 60 seconds without returning HTTP 5xx responses and without exceeding the NFR-1 latency targets.
- **NFR-3** [Availability]: The container must pass a health check at GET /health with HTTP 200 within 10 seconds of start, and must restart automatically (compose restart policy) after an unexpected process exit.
- **NFR-4** [Security]: All database access must use parameterised queries or an ORM; a test payload containing SQL metacharacters (e.g. "'; DROP TABLE bookings; --") in any string field must be stored or rejected without altering the schema. All request bodies must be validated by Pydantic models, and malformed input must return 4xx, never 5xx.
- **NFR-5** [Privacy/GDPR]: The only personal data stored is the staff email address; no names, phone numbers, IP addresses or request logs containing email addresses are persisted. No data leaves the deployment host: zero outbound network calls at runtime, and no external AI services are used.
- **NFR-6** [Usability]: Every endpoint must be documented in the OpenAPI schema with request and response models, and a developer must be able to create a staff member, a room and a booking using only the /docs UI in under 5 minutes without reading source code.
- **NFR-7** [Availability]: The built Docker image must be smaller than 500 MB and the deployment must require no external database server, message broker or cloud service.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Fully self-contained boundary: no AI or external services | The system boundary encloses only the FastAPI application and its SQLite database. No LLM, AI provider, payment provider, message broker or third-party API sits inside or outside the boundary as a collaborator; the only actors are the human Staff Member and the Operations Engineer. | REQ-6.1, UR-6 and NFR-7 forbid outbound third-party calls and external AI services, and NFR-5 requires that no data leaves the deployment host. Keeping every capability (validation, conflict detection, persistence) local means the only network edge is the inbound HTTP interface, so privacy is structural rather than policy-based and there is no external latency or availability dependency to model. |
| AD-2 | Database-level UNIQUE constraint is the single source of truth for double-booking rejection | Uniqueness of (room_id, slot_start) is enforced by a UNIQUE constraint in the bookings table. The application performs no read-then-write pre-check that would create a race window; it attempts the INSERT and maps the resulting IntegrityError to HTTP 409. | REQ-3.3 requires that 20 simultaneous requests yield exactly one 201, nineteen 409 and no 500. An application-level pre-check cannot guarantee this under concurrency without coarse locking; the constraint makes atomicity the database's responsibility and keeps the transaction short, which also protects the NFR-1 latency budget and the NFR-2 20 req/s target. |
| AD-3 | Single SQLite file with DATABASE_URL configuration, auto-created schema and a mounted volume | All state lives in one SQLite file whose path comes from DATABASE_URL (default sqlite:///./data/bookings.db). The schema is created at startup if absent, data is committed before the success response is returned, and docker compose mounts a named volume or host directory at the database directory. | Satisfies REQ-4.1 (survives restart, configurable path, committed-before-response) and REQ-4.2 (data survives docker compose down/up) while meeting NFR-7's 'no external database server'. A single-file store keeps the container small, keeps the deployment command single ('docker compose up --build'), and avoids any network hop to a database, which is the largest single latency saving for the booking endpoint. |
| AD-4 | All input normalisation and validation at the API edge, before any persistence | Pydantic models validate every request body; slot_start is normalised to a UTC instant and checked for hour alignment in the service layer before any INSERT or SELECT of business data. Malformed input is rejected with 422 and never reaches the repository. | REQ-3.2 compares slots as UTC instants (the +02:00 case must collide with the Z case) and REQ-3.1 rejects non-hour-aligned times; doing this before persistence keeps the stored representation canonical. NFR-4 requires malformed input to produce 4xx and never 5xx, and NFR-5 wants no request logs containing email addresses, so validation failures are answered before any logging or storage of personal data. |
| AD-5 | Uniform JSON error contract and health endpoint owned by the API layer | Every 4xx/5xx response is a JSON object with a non-empty 'detail' field, produced centrally by FastAPI exception handlers; /docs, /openapi.json and /health are served by the same application process. The health endpoint reports liveness only (it performs no writes) and is wired to the compose restart policy. | REQ-5.1 and NFR-6 demand a documented, uniform error format so a developer can drive the whole flow from /docs; NFR-3 requires a 200 from GET /health within 10 seconds and an automatic restart after failure. Centralising this in one process avoids a second deployable artifact and keeps the image under the 500 MB budget of NFR-7. |

### Consistency audit

- Consistent: True
- Checks performed: 9
  - State names: classDiagram BookingStatus literals Confirmed and Cancelled match stateDiagram-v2 states word for word (Lakeside Rule 4).
  - Use case vs API surface: UC1/UC2 -> /staff, UC3/UC4 -> /rooms, UC5/UC6/UC7 -> /bookings, UC11 -> /docs and /openapi.json, UC12 -> docker compose; no use case lacks a requirement and no REQ-1..REQ-5 endpoint lacks a use case.
  - Double-booking rule appears identically five times: REQ-3.2/3.3, AD-2 (DB UNIQUE constraint), activity D4 (UNIQUE conflict), sequence alt (IntegrityError -> 409) and class multiplicity Room 1 --> 0..* Booking.
  - Every decision node in the activity diagram (D1, D2, D3, D4, D5, D6) has both outgoing edges labelled, and all branches terminate in an end node (S6, S9 or S10).
  - Sequence participant set is closed: BookingRouter, BookingRequestSchema, BookingService, BookingRepository and SQLite all correspond to components in the component diagram; no non-human participant is unrepresented (Lakeside Rule 2).
  - No AI/LLM participant or AIAssessment class exists in any diagram, consistent with REQ-6.1 and AD-1; the AI-confidence guard is therefore correctly omitted.
  - Validation, permission-equivalent checks (referential 404s) and hour alignment are ordered BEFORE the INSERT in the sequence diagram, so the business argument is visible.
  - Deployment paths are labelled with both protocol and payload: HTTP JSON to the container, parameterised SQL file I/O to bookings.db, healthcheck call to compose.
  - Component diagram hides the database file behind the SQLite Adapter, so no component outside the adapter touches persistence directly.

Suggestions:
- The requirements define no authentication or roles (the Q5 answer was not specific), so the use case diagram has one human actor. If staff vs. room-administrator roles are later required, UC3/UC4 need an authorisation actor and the activity diagram needs a 401/403 branch.
- Cancellation is modelled as Confirmed -> Cancelled followed by physical deletion, because REQ-3.5 says the booking is removed and the slot is freed. If audit history is later required, add a persisted Expired/Archived state instead of the derived 'slot_end reached' final transition.
- The sequence diagram details only POST /bookings; GET /bookings and DELETE /bookings/{id} follow the same validate -> repository -> status-code pattern and were omitted for readability, not because they are unmodelled.
- The activity diagram maps an unreachable database to a 5xx with a detail body. NFR-4 forbids 5xx only for malformed input, so this is a deliberate choice for infrastructure failure, not a contradiction.
- REQ-2.1's case-insensitive room-name uniqueness is an invariant of Create Room rather than its own use case; if reviewers expect it visible, add a 'Register Room Catalogue' business rule note.
- SQLite write concurrency under the NFR-2 20 req/s load may warrant WAL journal mode and a short busy timeout in the SQLite Adapter; this is a tuning detail, not a diagram change.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  ActorStaff(["Staff Member"])
  ActorOps(["Operations Engineer"])
  subgraph SystemBoundary["Room Booking System"]
    UC1(["Create Staff Member"])
    UC2(["View Staff Members"])
    UC3(["Create Room"])
    UC4(["View Rooms"])
    UC5(["Create Hourly Booking"])
    UC6(["Query Bookings"])
    UC7(["Cancel Booking"])
    UC8(["Validate Booking Request"])
    UC9(["Enforce Slot Uniqueness"])
    UC10(["Persist Booking Data"])
    UC11(["View API Documentation"])
    UC12(["Deploy as Docker Container"])
  end
  ActorStaff --> UC1
  ActorStaff --> UC2
  ActorStaff --> UC3
  ActorStaff --> UC4
  ActorStaff --> UC5
  ActorStaff --> UC6
  ActorStaff --> UC7
  ActorStaff --> UC11
  ActorOps --> UC12
  UC5 -.->|"<<include>>"| UC8
  UC5 -.->|"<<include>>"| UC9
  UC5 -.->|"<<include>>"| UC10
  UC7 -.->|"<<include>>"| UC10
  UC1 -.->|"<<include>>"| UC10
  UC3 -.->|"<<include>>"| UC10
  UC9 -.->|"<<extend>>"| UC5
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  subgraph LStaff["Staff Member"]
    S1(["Start booking"])
    S2["Submit POST /bookings (room_id, staff_id, slot_start)"]
    S3["Correct the request and resubmit"]
    S4["Pick another room or another hour"]
    S5["Receive 201 with id, slot_start and slot_end"]
    S6(["Booking created"])
    S7(["Start cancellation"])
    S8["Submit DELETE /bookings/{id}"]
    S9(["Booking cancelled"])
    S10(["Request failed"])
  end
  subgraph LApi["API / Booking Service"]
    V1["Validate JSON body with Pydantic schema"]
    D1{"Body valid?"}
    V2["Normalise slot_start to a UTC instant"]
    D2{"Hour-aligned?"}
    V3["Look up room_id and staff_id"]
    D3{"Room and staff exist?"}
    D6{"Database reachable?"}
    V4["INSERT booking (UNIQUE room_id, slot_start)"]
    D4{"UNIQUE conflict?"}
    V5["Commit transaction and build 201 response"]
    E422["Return 422 with JSON detail"]
    E404["Return 404 with JSON detail"]
    E409["Return 409 with JSON detail"]
    E500["Rollback and return 5xx with JSON detail"]
    C1["Delete booking row"]
    D5{"Booking id exists?"}
    C2["Return 204 with empty body"]
    C3["Return 404 with JSON detail"]
  end
  subgraph LDb["SQLite Database"]
    DBW[("Insert row / rollback")]
    DBX[("Delete row")]
  end
  S1 --> S2
  S2 --> V1
  V1 --> D1
  D1 -->|no| E422
  D1 -->|yes| V2
  E422 --> S3
  S3 --> S2
  V2 --> D2
  D2 -->|no| E422
  D2 -->|yes| V3
  V3 --> D3
  D3 -->|no| E404
  E404 --> S3
  D3 -->|yes| D6
  D6 -->|no| E500
  E500 --> S10
  D6 -->|yes| V4
  V4 --> DBW
  DBW --> D4
  D4 -->|yes| E409
  E409 --> S4
  S4 --> S2
  D4 -->|no| V5
  V5 --> S5
  S5 --> S6
  S7 --> S8
  S8 --> D5
  D5 -->|no| C3
  C3 --> S10
  D5 -->|yes| C1
  C1 --> DBX
  DBX --> C2
  C2 --> S9
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class Staff {
    +int id
    +String email
    +create(email) Staff
    +normaliseEmail(email) String
  }
  class Room {
    +int id
    +String name
    +int capacity
    +create(name, capacity) Room
    +isValidCapacity(capacity) bool
  }
  class Booking {
    +int id
    +DateTime slotStart
    +DateTime slotEnd
    +reserve(room, staff, slotStart) Booking
    +cancel() void
    +isHourAligned(slotStart) bool
  }
  class BookingStatus {
    <<enumeration>>
    Confirmed
    Cancelled
  }
  Staff "1" --> "0..*" Booking : makes
  Room "1" --> "0..*" Booking : hosts
  Booking "0..*" --> "1" BookingStatus : has status
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
  [*] --> Confirmed : POST /bookings [body valid AND hour-aligned AND room and staff exist AND slot free in DB]
  Confirmed --> Cancelled : DELETE /bookings/{id} [booking exists]
  Cancelled --> [*] : row deleted, slot freed
  Confirmed --> [*] : slot_end reached [record retained for history]
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  actor Staff
  participant API as BookingRouter (FastAPI)
  participant Schema as BookingRequestSchema
  participant Service as BookingService
  participant Repo as BookingRepository
  participant DB as SQLite

  Staff->>API: POST /bookings (room_id, staff_id, slot_start)
  API->>Schema: validate(body)
  alt invalid body (missing field or bad type)
    Schema-->>API: ValidationError
    API-->>Staff: 422 {detail} (no DB write)
  else valid body
    API->>Service: createBooking(room_id, staff_id, slot_start)
    Service->>Service: normaliseToUtc(slot_start) and checkHourAligned()
    alt slot_start not hour-aligned
      Service-->>API: ValidationError
      API-->>Staff: 422 {detail: slot_start must be hour-aligned} (no DB write)
    else hour-aligned
      Service->>Repo: checkReferences(room_id, staff_id)
      Repo->>DB: SELECT room WHERE id=? ; SELECT staff WHERE id=?
      DB-->>Repo: rows
      alt room or staff missing
        Repo-->>Service: NotFound
        Service-->>API: NotFound
        API-->>Staff: 404 {detail} (no DB write)
      else references exist
        Service->>Repo: insert(room_id, staff_id, slot_start, slot_end)
        Repo->>DB: INSERT booking (UNIQUE room_id, slot_start)
        alt UNIQUE constraint violated
          DB-->>Repo: IntegrityError
          Repo-->>Service: Conflict
          Service-->>API: Conflict
          API-->>Staff: 409 {detail: slot already booked} (transaction rolled back)
        else insert committed
          DB-->>Repo: committed row (id)
          Repo-->>Service: Booking
          Service-->>API: Booking
          API-->>Staff: 201 (id, room_id, staff_id, slot_start, slot_end)
        end
      end
    end
  end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  subgraph Svc["booking-api service"]
    Router["<<component>>\nHTTP Router (FastAPI)"]
    Schema["<<component>>\nPydantic Schemas"]
    BookingSvc["<<component>>\nBooking Service"]
    ConflictGuard["<<component>>\nConflict Guard"]
    Repo["<<component>>\nRepository Layer"]
    Adapter["<<component>>\nSQLite Adapter"]
    Config["<<component>>\nConfig (DATABASE_URL)"]
    Docs["<<component>>\nOpenAPI Docs (/docs, /openapi.json)"]
    Health["<<component>>\nHealth Check (/health)"]
  end
  IApi(["<<interface>>\nIBookingAPI"])
  IStore(["<<interface>>\nIBookingStore"])
  DbFile[("<<artifact>>\nbookings.db file")]
  Router -.->|"<<provide>>"| IApi
  Repo -.->|"<<provide>>"| IStore
  Router -.->|"<<use>>"| Schema
  Router -.->|"<<use>>"| BookingSvc
  Router -.->|"<<use>>"| Docs
  Router -.->|"<<use>>"| Health
  BookingSvc -.->|"<<use>>"| ConflictGuard
  BookingSvc -.->|"<<use>>"| Repo
  ConflictGuard -.->|"<<use>>"| Repo
  Repo -.->|"<<use>>"| Adapter
  Adapter -.->|"<<use>>"| DbFile
  BookingSvc -.->|"<<use>>"| Config
  Adapter -.->|"<<use>>"| Config
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  subgraph Client["<<device>> Staff Workstation"]
    Browser["<<artifact>>\nHTTP client / browser using /docs UI"]
  end
  subgraph DockerHost["<<device>> Docker Host (1 vCPU, 1 GB RAM)"]
    subgraph Compose["<<executionEnvironment>> docker compose project"]
      subgraph Container["<<executionEnvironment>> booking-api container (pinned python:3.12-slim)"]
        Uvicorn["<<artifact>>\nuvicorn app.main:app on port 8000"]
        AppCode["<<artifact>>\nFastAPI application + SQLite driver"]
      end
      Volume[("<<artifact>>\nHost dir / named volume mounted at /app/data")]
      DbFile["<<artifact>>\nbookings.db (staff, rooms, bookings)"]
    end
  end
  Browser -->|"HTTP: JSON requests and responses (staff email, room, slot_start)"| Uvicorn
  Uvicorn --> AppCode
  AppCode -->|"file I/O: parameterised SQL reads and writes of staff, rooms, bookings"| DbFile
  Volume -->|"host filesystem mount: single SQLite file survives container recreation"| DbFile
  AppCode -->|"HTTP: GET /health 200 for compose healthcheck"| Compose
```

---

_Design status: approved_
