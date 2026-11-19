# Requirements

## Raw description

"A room booking system where staff reserve meeting rooms by the hour. It needs a web API, persistent storage and a docker deployment."

## User requirements

- UR-1: Staff members can reserve a meeting room for a specific hourly slot through a web API.
- UR-2: The system guarantees that a room can never be booked twice for the same date and hour.
- UR-3: Staff members and rooms are recorded with the attributes needed for booking (staff email; room name and capacity).
- UR-4: All bookings, staff and room data are stored persistently and survive application and container restarts.
- UR-5: The system is packaged and deployable as a Docker container with a single documented command.
- UR-6: The system operates entirely self-contained with no external AI services or outbound third-party calls.

## System requirements

### REQ-1.1 - Create staff member

Refines: UR-3

The API exposes POST /staff accepting a JSON body with a required 'email' field. The email must be a syntactically valid address (contains exactly one '@' with non-empty local and domain parts) and is stored case-insensitively normalised to lower case. Email must be unique across all staff. On success the API returns HTTP 201 with the created staff record including a generated integer 'id' and the stored 'email'. A duplicate email returns HTTP 409 with a JSON error body. A missing or malformed email returns HTTP 422.

Acceptance criteria:
- POST /staff with {"email": "alice@example.com"} returns 201 and a body containing an integer id and email "alice@example.com".
- POST /staff with the same email again returns 409 and no second staff record is created.
- POST /staff with {"email": "Alice@Example.com"} after "alice@example.com" exists returns 409 (case-insensitive uniqueness).
- POST /staff with {"email": "not-an-email"} returns 422.
- POST /staff with an empty body returns 422.

### REQ-1.2 - Read staff members

Refines: UR-3

The API exposes GET /staff returning HTTP 200 with a JSON array of all staff records, and GET /staff/{id} returning HTTP 200 with a single staff record or HTTP 404 with a JSON error body when the id does not exist.

Acceptance criteria:
- GET /staff returns 200 and a JSON array whose length equals the number of staff created.
- GET /staff/{id} for an existing id returns 200 with the matching email.
- GET /staff/999999 for a non-existent id returns 404 with a JSON body containing an 'detail' field.

### REQ-2.1 - Create room

Refines: UR-3

The API exposes POST /rooms accepting a JSON body with a required non-empty 'name' (1-100 characters) and a required integer 'capacity' greater than 0. Room names are unique (case-insensitive). On success the API returns HTTP 201 with the created room including a generated integer 'id', 'name' and 'capacity'. A duplicate name returns HTTP 409; an invalid capacity (0, negative, non-integer) returns HTTP 422.

Acceptance criteria:
- POST /rooms with {"name": "Boardroom", "capacity": 12} returns 201 with id, name "Boardroom" and capacity 12.
- POST /rooms with the same name again returns 409.
- POST /rooms with {"name": "Small", "capacity": 0} returns 422.
- POST /rooms with {"name": "Small", "capacity": -3} returns 422.
- POST /rooms with {"name": "", "capacity": 4} returns 422.

### REQ-2.2 - Read rooms

Refines: UR-3

The API exposes GET /rooms returning HTTP 200 with a JSON array of all rooms, and GET /rooms/{id} returning HTTP 200 with a single room or HTTP 404 when the id does not exist.

Acceptance criteria:
- GET /rooms returns 200 and a JSON array containing every created room with its name and capacity.
- GET /rooms/{id} for an existing room returns 200 with the correct name and capacity.
- GET /rooms/999999 returns 404.

### REQ-3.1 - Create hourly booking

Refines: UR-1

The API exposes POST /bookings accepting a JSON body with 'room_id' (integer), 'staff_id' (integer) and 'slot_start' (ISO-8601 date-time that must be aligned to a whole hour, i.e. minutes, seconds and microseconds are zero, and must include an explicit timezone offset or be interpreted as UTC). The booking covers exactly one hour starting at 'slot_start'. On success the API returns HTTP 201 with the booking record containing a generated integer 'id', 'room_id', 'staff_id', 'slot_start' and 'slot_end' (slot_start + 1 hour).

Acceptance criteria:
- POST /bookings with a valid room_id, staff_id and slot_start "2025-06-02T09:00:00Z" returns 201 with slot_start "2025-06-02T09:00:00Z" and slot_end "2025-06-02T10:00:00Z".
- POST /bookings with slot_start "2025-06-02T09:30:00Z" returns 422 because the slot is not hour-aligned.
- POST /bookings with a non-existent room_id returns 404 and creates no booking.
- POST /bookings with a non-existent staff_id returns 404 and creates no booking.
- POST /bookings with a missing field returns 422.

### REQ-3.2 - Reject double bookings

Refines: UR-2

A booking is a duplicate when an existing booking has the same 'room_id' and the same 'slot_start' (compared as UTC instants). The system must reject any duplicate with HTTP 409 and a JSON error body, and must not create or modify any record. Different rooms at the same slot, and the same room at different slots, are both permitted.

Acceptance criteria:
- After a successful booking of room 1 at 2025-06-02T09:00:00Z, a second POST /bookings for room 1 at 2025-06-02T09:00:00Z returns 409.
- After the 409, GET /bookings?room_id=1&date=2025-06-02 returns exactly one booking for that slot.
- A booking of room 2 at 2025-06-02T09:00:00Z returns 201 while room 1 is booked at that slot.
- A booking of room 1 at 2025-06-02T10:00:00Z returns 201 while room 1 is booked at 09:00.
- A booking of room 1 at 2025-06-02T09:00:00+02:00 is rejected with 409 when room 1 is already booked at 2025-06-02T07:00:00Z (same instant).

### REQ-3.3 - Atomic conflict handling under concurrent requests

Refines: UR-2

Uniqueness of (room_id, slot_start) must be enforced by a database-level UNIQUE constraint on the bookings table, not only by an application-level pre-check. When multiple concurrent requests target the same room and slot, exactly one must succeed with HTTP 201 and all others must fail with HTTP 409; the database must contain exactly one booking row for that room and slot.

Acceptance criteria:
- Sending 20 simultaneous POST /bookings requests for the same room_id and slot_start yields exactly one 201 response and nineteen 409 responses.
- After the concurrent test, a direct SQLite query 'SELECT COUNT(*) FROM bookings WHERE room_id=? AND slot_start=?' returns 1.
- The bookings table schema contains a UNIQUE constraint covering (room_id, slot_start).
- No HTTP 500 response is returned during the concurrent test.

### REQ-3.4 - Query bookings

Refines: UR-1

The API exposes GET /bookings returning HTTP 200 with a JSON array of bookings, supporting optional query filters 'room_id', 'staff_id' and 'date' (ISO date, YYYY-MM-DD, matched against the UTC date of slot_start). Filters combine with AND semantics. An unknown room_id or staff_id filter returns HTTP 200 with an empty array.

Acceptance criteria:
- GET /bookings returns 200 and all created bookings when no filter is supplied.
- GET /bookings?room_id=1 returns only bookings whose room_id is 1.
- GET /bookings?date=2025-06-02 returns only bookings whose slot_start falls on 2025-06-02 in UTC.
- GET /bookings?room_id=1&date=2025-06-02 returns the intersection of both filters.
- GET /bookings?room_id=999999 returns 200 with an empty array.

### REQ-3.5 - Cancel a booking

Refines: UR-1

The API exposes DELETE /bookings/{id}. On success it returns HTTP 204 with an empty body and removes the booking, freeing the slot for a new booking. A non-existent id returns HTTP 404.

Acceptance criteria:
- DELETE /bookings/{id} for an existing booking returns 204 and the booking no longer appears in GET /bookings.
- After deleting a booking for room 1 at 2025-06-02T09:00:00Z, a new POST /bookings for the same room and slot returns 201.
- DELETE /bookings/999999 returns 404.

### REQ-4.1 - Persistent SQLite storage

Refines: UR-4

All staff, room and booking data must be stored in a single SQLite database file whose path is configurable via the environment variable DATABASE_URL (default sqlite:///./data/bookings.db). The schema (tables staff, rooms, bookings with the uniqueness constraint from REQ-3.3) must be created automatically at application startup if absent. Data must be committed before the API returns a success response.

Acceptance criteria:
- After creating a staff member, a room and a booking, restarting the application process leaves all three retrievable via GET endpoints.
- Deleting the database file and starting the application recreates the schema and the API responds successfully to GET /rooms with an empty array.
- Setting DATABASE_URL to an alternative file path causes the database file to be created at that path.
- A booking returned with HTTP 201 is present in the database file immediately after the response is received.

### REQ-4.2 - Docker deployment

Refines: UR-5

The repository must contain a Dockerfile that builds the FastAPI application on a pinned Python base image and starts it with a Uvicorn server on port 8000, plus a docker-compose.yml that mounts a named volume or host directory at the database directory so data survives container recreation. The service must be startable with the single command 'docker compose up --build'.

Acceptance criteria:
- Running 'docker compose up --build' starts the service and GET http://localhost:8000/rooms returns HTTP 200 within 30 seconds.
- Creating a booking, then running 'docker compose down' followed by 'docker compose up', leaves the booking retrievable via GET /bookings.
- The container exposes port 8000 and the host port is configurable via an environment variable or compose port mapping.
- The Dockerfile contains no hard-coded credentials or secrets.

### REQ-5.1 - API documentation and error format

Refines: UR-1

The API must expose interactive OpenAPI documentation at GET /docs and the machine-readable schema at GET /openapi.json, covering all endpoints in REQ-1 to REQ-3. All error responses (4xx and 5xx) must be JSON objects containing a 'detail' field.

Acceptance criteria:
- GET /docs returns HTTP 200 and an HTML page.
- GET /openapi.json returns HTTP 200 and lists paths /staff, /rooms and /bookings.
- Every tested 4xx response body parses as JSON and contains a non-empty 'detail' field.

### REQ-6.1 - No external AI or third-party services

Refines: UR-6

The application must not call any external AI service or any third-party network endpoint at runtime. All logic (validation, conflict detection, persistence) is implemented locally in the FastAPI application and SQLite. The only runtime dependencies are the Python packages declared in the project's dependency file.

Acceptance criteria:
- The source tree contains no references to external AI provider SDKs or API keys.
- Running the full test suite with outbound network access disabled passes all tests.
- The container's declared dependencies contain no AI/LLM client libraries.

## Non-functional requirements

- **NFR-1** [Performance]: With a seeded dataset of 50 rooms, 500 staff and 1,000 bookings per day, POST /bookings and GET /bookings must have a 95th-percentile response time below 300 ms and a 99th-percentile below 800 ms, measured over 1,000 sequential requests on the reference container (1 vCPU, 1 GB RAM).
- **NFR-2** [Performance]: The service must sustain at least 20 concurrent booking requests per second for 60 seconds without returning HTTP 5xx responses and without exceeding the NFR-1 latency targets.
- **NFR-3** [Availability]: The container must pass a health check at GET /health with HTTP 200 within 10 seconds of start, and must restart automatically (compose restart policy) after an unexpected process exit.
- **NFR-4** [Security]: All database access must use parameterised queries or an ORM; a test payload containing SQL metacharacters (e.g. "'; DROP TABLE bookings; --") in any string field must be stored or rejected without altering the schema. All request bodies must be validated by Pydantic models, and malformed input must return 4xx, never 5xx.
- **NFR-5** [Privacy/GDPR]: The only personal data stored is the staff email address; no names, phone numbers, IP addresses or request logs containing email addresses are persisted. No data leaves the deployment host: zero outbound network calls at runtime, and no external AI services are used.
- **NFR-6** [Usability]: Every endpoint must be documented in the OpenAPI schema with request and response models, and a developer must be able to create a staff member, a room and a booking using only the /docs UI in under 5 minutes without reading source code.
- **NFR-7** [Availability]: The built Docker image must be smaller than 500 MB and the deployment must require no external database server, message broker or cloud service.

## Clarification questions

- **Q1** [Scope] Which booking rules must the system enforce: maximum booking duration, how far in advance a booking may be made, minimum notice, and whether recurring bookings are supported?
  - Answer: "FastAPI REST API, SQLite for persistence, bookings are hourly slots, users are staff members with an email, rooms have a name and a capacity, double bookings must be rejected, and no external AI services are used."
- **Q2** [Error Handling] When two staff members attempt to book the same room for the same hour at the same time, what should the system do with the second request?
  - Answer: "FastAPI REST API, SQLite for persistence, bookings are hourly slots, users are staff members with an email, rooms have a name and a capacity, double bookings must be rejected, and no external AI services are used."
- **Q3** [Data Persistence] How long must past bookings and staff data be retained, and must a staff member be able to have their personal data deleted on request?
  - Answer: "FastAPI REST API, SQLite for persistence, bookings are hourly slots, users are staff members with an email, rooms have a name and a capacity, double bookings must be rejected, and no external AI services are used."
- **Q4** [NFR] What usage level must the system support (number of staff, rooms and bookings per day) and what response time is acceptable for a booking request?
  - Answer: "FastAPI REST API, SQLite for persistence, bookings are hourly slots, users are staff members with an email, rooms have a name and a capacity, double bookings must be rejected, and no external AI services are used."
- **Q5** [Security] How do staff authenticate to the web API, and which distinct roles (for example staff versus room administrator) must exist with different permissions?
  - Answer: "FastAPI REST API, SQLite for persistence, bookings are hourly slots, users are staff members with an email, rooms have a name and a capacity, double bookings must be rejected, and no external AI services are used."

_Status: approved; ambiguous: False_
