# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: Staff can reserve meeting rooms by whole hour on weekdays within the allowed booking window and constraints.
- UR-2: Staff can cancel their own bookings.
- UR-3: The system prevents double-booking and tells the requester that the room is already booked and which hour is next free.
- UR-4: Room administrators can create, rename and close rooms.
- UR-5: Administrators can delete a staff member on request, removing all of that person's future bookings.
- UR-6: The system automatically deletes bookings older than one year.
- UR-7: Staff authenticate with a personal API token and role-based permissions are enforced.
- UR-8: The system exposes a web API, stores data persistently and is deployable with Docker.
- UR-9: Staff can book and cancel rooms through a small HTML page served by the same application, in addition to the JSON API.
- UR-10: The system is implemented using only the Python standard library (http.server and sqlite3) so it runs in the sandbox without installing any packages.

### System requirements

- **REQ-1.1 (API token authentication)**: Every API request except the health check must include the staff member's personal API token in a request header. The API maps the token to exactly one active staff member and role. Missing, invalid or deleted-staff tokens are rejected with HTTP 401 and a JSON error containing a machine-readable code and human-readable message. Tokens must not be accepted after the staff member is deleted.
- **REQ-1.2 (Role-based authorization)**: Normal staff may create bookings only for themselves and cancel only their own bookings. Room administrators may additionally create rooms, rename rooms, close rooms and delete staff members. Normal staff must receive HTTP 403 when attempting administrator actions or when attempting to cancel another staff member's booking.
- **REQ-2.1 (Booking time and duration validation)**: A booking consists of a room, a staff member, a date, a start hour and an end hour. Start and end must be whole hours. The booking must be on a weekday (Monday through Friday). The start hour must be at least 07:00 and the end hour must be at most 20:00. The duration must be between 1 and 4 hours inclusive. The booking start datetime must be strictly after the current time, so an hour that has already started cannot be booked. The booking start date must be no more than 30 calendar days after the current date. Recurring bookings are not supported and must be rejected. Invalid requests return HTTP 400 with a JSON error code and message. The same validation rules apply to bookings submitted through the HTML page (REQ-4.5).
- **REQ-2.2 (Atomic conflict prevention and next-free-hour response)**: When a booking is created, the system must atomically check for any overlapping booking in the same room. The first committed request wins. If the requested room is already booked for any part of the requested interval, the second request must be rejected with HTTP 409, a JSON error code ROOM_ALREADY_BOOKED, a human-readable message stating 'room already booked', and a next_free_hour field. The next_free_hour must be the earliest whole hour on the same weekday within 07:00-20:00 that starts after the requested start hour and is not booked for that room; if no such hour exists, next_free_hour is null and the message states that no free hour remains. No partial booking may be persisted. The same conflict rules and next-free-hour information apply to bookings submitted through the HTML page (REQ-4.5).
- **REQ-2.3 (Booking cancellation)**: A staff member can cancel a booking by its identifier only if the booking belongs to that staff member. A successful cancellation deletes the booking and immediately frees the reserved hours for new bookings. Cancelling a non-existent booking returns HTTP 404. Cancelling another staff member's booking returns HTTP 403. Cancellation is available both through the JSON API and through the HTML page (REQ-4.5).
- **REQ-3.1 (Room administration)**: Room administrators can create a room with a unique name, rename an existing room, and close an existing room. A closed room cannot be used for new bookings. Closing a room does not automatically cancel existing future bookings. Creating a room with a duplicate name returns HTTP 409. Renaming to a duplicate name returns HTTP 409.
- **REQ-3.2 (Staff deletion and future-booking removal)**: An administrator can delete a staff member by identifier. In one transaction, the system must delete the staff record and all future bookings belonging to that staff member (bookings whose start datetime is after the current time). Past bookings must remain for the one-year retention period, with the staff reference anonymized so the deleted staff member is no longer identifiable from them. After deletion, the staff member's API token must be invalid.
- **REQ-4.1 (Persistent storage)**: Rooms, staff members and bookings must be stored in a persistent SQLite database file accessed through the Python sqlite3 module. Confirmed bookings must survive restart of the API container and the database container when the configured persistent volume is retained. The system must not rely on in-memory storage for any booking, room or staff record.
- **REQ-4.2 (Docker deployment)**: The system must be deployable with Docker. A Dockerfile must build the web API from a plain Python 3 base image without any package installation step, and a Docker Compose configuration must start the API and mount the persistent SQLite volume. Configuration must be supplied through environment variables. The API must expose a health-check endpoint that returns HTTP 200 when the API and database connection are ready. The application serves plain HTTP inside its container; HTTPS is terminated by the company reverse proxy in front of it, so no TLS certificate or TLS listener is configured in the application or the container.
- **REQ-4.3 (Automatic one-year booking retention deletion)**: A scheduled job must run at least once per day and delete bookings whose end datetime is older than one year from the current time. The job must be idempotent, must not delete future bookings, and must log the number of deleted bookings. The job must be scheduled using standard-library facilities (for example sched or threading) or an OS cron entry, without third-party dependencies.
- **REQ-4.4 (Web API contract and error format)**: The system must expose a JSON REST web API with at least these operations: create booking, cancel booking, list the authenticated staff member's bookings, create room, rename room, close room, and delete staff member. All error responses must be JSON objects containing a machine-readable code and a human-readable message. Conflict responses must additionally contain next_free_hour as specified in REQ-2.2. The API must be served by the Python standard-library HTTP server (http.server) in the same process that serves the HTML page.
- **REQ-4.5 (HTML booking page)**: The application must serve a small server-rendered HTML page at GET / in addition to the JSON API. The page lets a staff member authenticate by pasting their personal API token into a form field; the token is kept in an HttpOnly session cookie for subsequent page requests and is never rendered into the HTML. The page lists the open rooms and, for a chosen room and weekday, the free whole hours between 07:00 and 20:00. Submitting the form creates a booking through the same validation and conflict rules as the JSON API (REQ-2.1, REQ-2.2). On success the page shows the confirmed booking; on a conflict it shows the 'room already booked' message together with the next free hour; on validation errors it shows the error message and creates nothing. The page also lists the authenticated staff member's own bookings with a cancel action. The page must be plain HTML generated by the standard library with no external assets, no CDN references and no third-party JavaScript.
- **REQ-4.6 (Standard-library-only implementation)**: The web API, the HTML page and the retention job must be implemented using only the Python 3 standard library: http.server (or socketserver) for HTTP, sqlite3 for persistence, plus standard modules such as json, sched, threading and logging. No third-party package may be imported at runtime or required at build time, and there is no pip install step. The application must start with a single documented command (for example python3 -m app) in an offline sandbox that has only CPython installed.

### Non-functional requirements

- **NFR-1** [Performance]: Under a load profile of 200 staff, 20 rooms and up to 500 bookings per day, the 95th percentile response time for a booking request must be below 1000 ms.
- **NFR-2** [Security]: API tokens must be stored hashed at rest and must never appear in application logs or in rendered HTML; every request except the health check must present a valid token that maps to exactly one active staff member and role. TLS is out of scope for the application: it serves plain HTTP inside its container and HTTPS is terminated by the company reverse proxy in front of it.
- **NFR-3** [Privacy/GDPR]: When an administrator deletes a staff member, the staff record and all future bookings must be removed in a single transaction, and past bookings must be anonymized so the deleted staff member is not identifiable; retained bookings must be deleted no later than one year after their end datetime.
- **NFR-4** [Availability]: Committed bookings must have zero data loss across API or database container restarts when the persistent volume is retained; the recovery point objective for committed transactions is 0.
- **NFR-5** [Usability]: Every API error response must include a machine-readable code and a human-readable message; a room-conflict response must name the next free hour or explicitly state that no free hour remains.
- **NFR-6** [Usability]: The HTML booking page must be usable without JavaScript and without external assets: it renders as server-side HTML, every action is reachable by a plain form submit, and the page must render within 1000 ms on the sandbox host.
- **NFR-7** [Portability]: The application must run on a plain CPython 3 installation with only the standard library available: zero third-party runtime dependencies, no pip install step, and successful startup in an offline sandbox.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Single-process standard-library monolith | The whole system (JSON API, HTML page, retention job) runs as one Python process built only on http.server, sqlite3, json, sched, threading and logging, started with a single command such as python3 -m app. The behaviour is organised into BookingHttpHandler, TokenAuthenticator, SessionStore, BookingService, RoomService, StaffService, SqliteRepository and RetentionJob. | REQ-4.6 and NFR-7 forbid any third-party package and require startup in an offline sandbox with only CPython installed; REQ-4.4 additionally requires the API and the HTML page to be served by the same http.server process. A single process also keeps the 500 bookings/day, 200 staff, 20 rooms load profile (NFR-1) far below any scaling limit, so no service split is justified. |
| AD-2 | SQLite on a Docker volume as the only persistence, with BEGIN IMMEDIATE for conflict checks | All rooms, staff and bookings live in one SQLite file on a mounted Docker volume; the overlap check and the insert of a booking are executed inside a single BEGIN IMMEDIATE transaction so the first committed request wins. Staff creation inserts the staff row with only the hashed token in the same transaction, and staff deletion runs in one transaction that removes the staff record, removes all future bookings and anonymizes past bookings. | REQ-4.1 and NFR-4 demand zero data loss for committed bookings across container restarts, which a volume-backed SQLite file satisfies without an external database server. REQ-2.2 requires an atomic overlap check with no partial booking persisted; SQLite's write lock acquired at transaction start serialises concurrent booking attempts and yields exactly one 201 and one 409. REQ-3.2 and NFR-3 require the staff record, the future bookings and the anonymization of past bookings to happen atomically, which the same transaction boundary provides. |
| AD-3 | TokenAuthenticator in front of every business call, tokens stored hashed | Every request except the health check passes through a TokenAuthenticator that hashes the presented token, maps it to exactly one active staff member and role, and rejects missing, invalid or deleted-staff tokens with 401 before any business logic runs; role checks for administrator actions return 403. When an administrator creates a staff member, StaffService issues a personal token, returns the plaintext value exactly once in the 201 response and persists only its hash. | REQ-1.1, REQ-1.2 and NFR-2 require token authentication, role-based authorisation and hashed token storage with tokens never appearing in logs or rendered HTML. Placing the check ahead of booking validation makes the business argument visible in the sequence diagram (authorisation before any state change) and guarantees that a deleted staff member's token stops working immediately, as required by REQ-3.2. Issuing the token at creation time is what makes the Staff 'Active' state reachable while keeping the hash-only storage rule intact. |
| AD-4 | No AI or third-party service inside the system boundary; only the reverse proxy is external | The system boundary contains no LLM, no external AI service and no third-party SaaS. The only external actors are the company reverse proxy (TLS termination and health probing) and the scheduler/clock that triggers the retention job; both sit outside the boundary. | The approved requirements contain no AI or machine-learning feature, and REQ-4.6/NFR-7 forbid third-party runtime dependencies, so pulling any external service inside the boundary would add a network dependency and a privacy surface that nothing in the requirements justifies. TLS is explicitly out of scope for the application (REQ-4.2, NFR-2), so HTTPS termination is delegated to the reverse proxy outside the boundary, keeping the container on plain HTTP and free of certificates. |
| AD-5 | In-process RetentionJob thread for the one-year retention job | The RetentionJob runs as a background thread inside the API process, scheduled with sched/threading and firing at least once per day, deleting bookings whose end datetime is older than one year and logging the deleted count. | REQ-4.3 permits standard-library scheduling or an OS cron entry, but NFR-7 and REQ-4.6 forbid extra dependencies and the deployment must start with docker compose up without manual steps (REQ-4.2). An in-process thread keeps the deployment to a single container plus a volume, and idempotency is guaranteed because the delete predicate is purely time-based. |
| AD-6 | Behaviour classes separated from persistent data classes | The class model separates persistent data classes (Staff, Room, Booking) from behaviour classes: BookingHttpHandler for HTTP and HTML, TokenAuthenticator for token-to-staff mapping, SessionStore for HTML sessions, BookingService for booking rules and conflicts, RoomService for room administration, StaffService for staff creation (with one-time token issuance) and staff deletion, SqliteRepository for persistence, and RetentionJob for the one-year purge. | Keeping transport, authorisation, validation and persistence out of the data classes makes each requirement traceable to one behaviour class and keeps the class view aligned with the component and sequence views. It also prevents the data classes from acquiring hidden dependencies on http.server or sqlite3, which would blur the boundary required by REQ-4.6 and NFR-7. |
| AD-7 | HttpOnly session cookie for the HTML page, backed by an in-process SessionStore | The HTML page never carries the API token in a URL or in rendered markup. The staff member pastes the token once into a form, the server validates it, creates a session in the in-process SessionStore and returns a Set-Cookie header marked HttpOnly and SameSite=Strict. Every later page request resolves the cookie to a staff identity; the JSON API keeps using the token header and stays stateless. The SessionStore holds sessions only in process memory and has no dependency on SqliteRepository. | REQ-4.5 requires the token to be kept in an HttpOnly session cookie and never rendered into the HTML, and NFR-2 forbids tokens in rendered HTML or logs. A separate in-memory SessionStore keeps the cookie concern out of TokenAuthenticator and BookingService, so the JSON API path remains stateless and unaffected by the browser flow, while the page flow reuses exactly the same validation and conflict rules (REQ-2.1, REQ-2.2). Persisting sessions is unnecessary because a lost session only forces the user to paste the token again. |
| AD-8 | Physical deletion instead of soft-delete status flags | Cancelling a booking deletes its row, the retention job deletes expired rows, and deleting a staff member deletes the staff record and all future bookings while anonymizing past bookings. Consequently the class model carries no BookingStatus or StaffStatus enumeration; only RoomStatus (Open/Closed) remains, because closing a room must not remove it or its existing future bookings. | REQ-2.3 states that a cancellation deletes the booking and frees the hours, REQ-4.3 deletes bookings older than one year, and REQ-3.2 deletes the staff record. Modelling Cancelled, Expired or Deleted as persisted status values would contradict those requirements and would leave personal data behind, breaching NFR-3. Keeping only RoomStatus keeps the State Machine Diagram and the class diagram word-for-word consistent. |

### Consistency audit

- Consistent: False
- Checks performed: 10
  - Traced UR-1..UR-10 and REQ-1.1..REQ-4.6 to use cases and to Activity/Sequence paths, including booking, cancellation, listing, HTML page, health check, room administration, staff creation/deletion and retention.
  - Compared Rule 1 guards across Activity decisions, State Machine transitions and Sequence alt conditions for booking creation, cancellation, listing, HTML session flow, health check, room administration, staff creation/deletion and retention.
  - Verified Rule 2: every Sequence lifeline maps to a class or component, and every component is placed in the deployment view.
  - Checked Rule 3 data paths against NFR-2, NFR-3, NFR-4, NFR-6 and NFR-7: hashed tokens, no token in HTML/logs, anonymization on staff deletion, volume-backed SQLite, plain HTTP inside the container and standard-library-only runtime.
  - Checked Rule 4: RoomStatus {Open, Closed} matches the State Machine Room states; Booking and Staff have no status enumeration because their rows are physically deleted; Booking, Room and Staff lifecycles are modelled.
  - Checked Rule 5: Staff Member, Room Administrator, Company Reverse Proxy and Scheduler/Clock each appear in an Activity lane and/or Sequence lifeline.
  - Checked unhappy paths for Activity decision points and corresponding Sequence alts: 401, 400, 403, 404 room/booking/staff, 409 ROOM_CLOSED, 409 ROOM_ALREADY_BOOKED with and without next_free_hour, 409 DUPLICATE_NAME and 503 DB_UNAVAILABLE.
  - Checked the HTML flow for token form, HttpOnly session cookie, open-room listing, booking submit, conflict message, validation error, cancel action and absence of token in rendered HTML.
  - Checked the administrator flow for role enforcement, target existence, duplicate room name, single-transaction staff deletion and staff creation with one-time token return.
  - Checked class associations against staff-deletion anonymization and checked token-issuance operations against the Sequence and Component views.

Issues:
- Activity admin-lane guards contradict Sequence Flow 6/6b/6c and the requirements: A3/D12 require a target room or staff for every admin action except staff create, so room creation (which has no target) would follow D12 'no' to 404 NOT_FOUND, while Sequence Flow 6 creates a room without a target. D13 then applies 'Room name duplicate?' to staff create, staff delete and room close, while Sequence Flow 6b/6c and REQ-3.1 apply duplicate-name checks only to room create/rename. This would produce spurious 404/409 outcomes for valid admin actions.
- The class diagram's Staff '1' --> '0..*' Booking : owns association contradicts REQ-3.2/NFR-3 and Sequence Flow 6b: deleting a staff member removes the Staff row but keeps past bookings with an anonymized staff reference. The class model still requires every Booking to have exactly one Staff and has no nullable/anonymized staff reference, so the post-deletion state cannot be represented.
- Sequence Flow 6c assigns issueToken() and hashToken(token) to StaffService as self-calls, but the class diagram defines issueToken on Staff and hashToken on TokenAuthenticator; StaffService has neither operation, and the component diagram has no StaffService->TokenAuthenticator dependency. The staff-creation token path is inconsistent across Sequence, Class and Component views.
- REQ-4.5 requires the HTML page to list free whole hours for a chosen room and weekday. Activity H2 and Sequence Flow 4 mention free hours in the rendered page, but no Activity system step or Sequence call computes/lists them; BookingService only exposes findNextFreeHour and renderHtmlPage(staff, rooms, bookings) receives no free-hour data. The requirement is not realised by a named path.

Suggestions:
- Split the Activity admin lane into explicit room-create, room-rename, room-close, staff-create and staff-delete paths; apply target-existence only to rename/close/delete and duplicate-name only to room create/rename.
- Align Sequence Flow 6c with the class model by showing Staff.issueToken() and TokenAuthenticator.hashToken(), or move those operations into StaffService and add the corresponding component dependency.
- Add an explicit free-hour listing operation, for example BookingService.listFreeHours(roomId, date) or a repository query plus handler computation, and show it in both Activity and Sequence Flow 4.
- Model the anonymized staff reference on Booking, for example a nullable staffId or anonymizedStaffRef, and adjust the Staff-Booking association so past bookings can survive staff deletion.
- Align Sequence Flow 6b with SqliteRepository.anonymizePastBookings(staffId), or rename deleteStaffAndFutureBookings to make clear that it also anonymizes past bookings.
- Add an Administrator lifeline to the administrator Sequence flows, or explicitly note that the Staff actor carries an administrator token in those flows.
- Add a short Sequence flow for the retention job (scheduler tick -> deleteBookingsEndedBefore -> log count) so REQ-4.3 is visible in the Sequence view as well as the Activity view.
- Add the missing HTML cancel path and invalid-session 401 path to Sequence Flow 4, and add rename/close room paths to the administrator Sequence view.
- Route the HTML token/session submits through the ProxyLane in the Activity diagram, matching the Sequence and Deployment views.
- Clarify the Room state machine: Closed --> [*] can be read as room deletion, while REQ-3.1 requires the closed room record and its existing future bookings to remain retrievable.
- Add a traceability note for architectural requirements REQ-4.1, REQ-4.2 deployment and REQ-4.6, which are realised in the component/deployment views and AD-1/AD-2 rather than by a use case.
- Define a Session class or change TokenAuthenticator.authenticate to return a defined type, since the class diagram currently references an undefined Session return type.
- Reconcile the deployment wording with REQ-4.1/REQ-4.2 acceptance language about restarting 'API and database containers' versus the embedded SQLite file on a volume.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  Staff(["Staff Member"])
  Admin(["Room Administrator"])
  Proxy(["Company Reverse Proxy"])
  Clock(["Scheduler / Clock"])
  Admin -.->|"inherits staff permissions"| Staff
  subgraph SystemBoundary["Room Booking System"]
    UC1(["Book Room"])
    UC2(["Cancel Own Booking"])
    UC3(["List Own Bookings"])
    UC4(["Use HTML Booking Page"])
    UC5(["Authenticate with API Token"])
    UC6(["Enforce Role and Ownership Permission"])
    UC7(["Create Room"])
    UC8(["Rename Room"])
    UC9(["Close Room"])
    UC10(["Delete Staff Member"])
    UC11(["Purge Bookings Older Than One Year"])
    UC12(["Check Health"])
    UC13(["Suggest Next Free Hour"])
    UC14(["Validate Booking Rules"])
    UC15(["Manage Session Cookie"])
    UC16(["Create Staff Member"])
  end
  Staff --> UC1
  Staff --> UC2
  Staff --> UC3
  Staff --> UC4
  Admin --> UC7
  Admin --> UC8
  Admin --> UC9
  Admin --> UC10
  Admin --> UC16
  Clock --> UC11
  Proxy --> UC12
  Proxy --> UC4
  UC1 -.->|"<<include>>"| UC5
  UC1 -.->|"<<include>>"| UC14
  UC1 -.->|"<<include>>"| UC6
  UC2 -.->|"<<include>>"| UC5
  UC2 -.->|"<<include>>"| UC6
  UC3 -.->|"<<include>>"| UC5
  UC4 -.->|"<<include>>"| UC5
  UC4 -.->|"<<include>>"| UC14
  UC4 -.->|"<<include>>"| UC15
  UC7 -.->|"<<include>>"| UC6
  UC8 -.->|"<<include>>"| UC6
  UC9 -.->|"<<include>>"| UC6
  UC10 -.->|"<<include>>"| UC6
  UC16 -.->|"<<include>>"| UC6
  UC13 -.->|"<<extend>>"| UC1
  UC13 -.->|"<<extend>>"| UC4
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  subgraph ProxyLane["Company Reverse Proxy"]
    X0(["Receive HTTPS, terminate TLS, forward plain HTTP"])
    X1{"Path = /health?"}
    X2(["Health status returned to proxy"])
  end
  subgraph StaffLane["Staff Member"]
    S0(["Start: staff wants a room"])
    S1["Enter room, weekday, start hour, end hour"]
    S2["Show error message, nothing stored"]
    S3["Show confirmed booking (JSON or HTML page)"]
    S4(["End"])
    S5["Show 'room already booked' with next free hour"]
    C0(["Start: staff cancels a booking"])
    C1["Pick own booking and submit cancel"]
    C2["Show booking removed, hours freed"]
    L0(["Start: staff lists own bookings"])
    L1["Request own bookings"]
    L2["Show own bookings"]
    H0(["Start: staff opens HTML page"])
    H1["Paste personal API token into form"]
    H2["Browse open rooms and free hours"]
    H3["Submit booking or cancel form"]
  end
  subgraph SystemLane["System / API"]
    P1["Authenticate API token"]
    D1{"Token valid?"}
    E1["Return 401 JSON error"]
    RT["Route request by endpoint"]
    P2["Validate booking rules"]
    D2{"Rules valid?"}
    E2["Return 400 JSON error"]
    P3["Load room"]
    D3{"Room exists?"}
    E7["Return 404 ROOM_NOT_FOUND"]
    D4{"Room open?"}
    E3["Return 409 ROOM_CLOSED"]
    P4["BEGIN IMMEDIATE, check overlap"]
    D5{"Overlap found?"}
    P5["Compute next free hour"]
    D6{"Free hour found?"}
    E4["Return 409 ROOM_ALREADY_BOOKED with next_free_hour"]
    E4B["Return 409 ROOM_ALREADY_BOOKED, next_free_hour null"]
    P6["INSERT booking, COMMIT"]
    P7["Return 201 with booking id"]
    P8["Load booking by id"]
    D7{"Booking exists?"}
    E8["Return 404 BOOKING_NOT_FOUND"]
    D8{"Owned by caller?"}
    E9["Return 403 FORBIDDEN"]
    P9["DELETE booking, COMMIT"]
    P10["Return 204 No Content"]
    P11["SELECT bookings of authenticated staff"]
    P12["Return 200 with own bookings"]
    P13["Probe SQLite connection"]
    D9{"Database reachable?"}
    P14["Return 200 healthy"]
    E10["Return 503 DB_UNAVAILABLE"]
    P15["Render HTML page without token"]
    P16["Set HttpOnly session cookie"]
    P17["Resolve session cookie to staff"]
    D10{"Session valid?"}
    E11["Return 401 and token form"]
    P1H["Authenticate pasted token"]
    D1H{"Token valid?"}
    E1H["Return 401 and token form"]
  end
  subgraph AdminLane["Room Administrator"]
    A0(["Start: admin action"])
    A1["Submit room create/rename/close, staff create or staff delete"]
    A2["Check administrator role"]
    D11{"Administrator?"}
    E5["Return 403 FORBIDDEN"]
    A3["Load target room or staff (staff create has no target)"]
    D12{"Target exists?"}
    E12["Return 404 NOT_FOUND"]
    D13{"Room name duplicate?"}
    E6["Return 409 DUPLICATE_NAME"]
    A4["Apply change in one transaction (staff create: insert staff with hashed token; staff delete: remove staff and future bookings, anonymize past bookings)"]
    A5["Commit change"]
    A6(["End"])
  end
  subgraph SchedulerLane["Scheduler / Retention Job"]
    R0(["Start: daily tick"])
    R1["Delete bookings ended more than one year ago"]
    R2["Log number of deleted bookings"]
    R3(["End"])
  end
  S0 --> S1
  S1 --> X0
  C0 --> C1
  C1 --> X0
  L0 --> L1
  L1 --> X0
  A0 --> A1
  A1 --> X0
  H0 --> H1
  H1 --> P1H
  X0 --> X1
  X1 -->|"yes"| P13
  X1 -->|"no"| P1
  P1 --> D1
  D1 -->|"no"| E1
  E1 --> S2
  D1 -->|"yes"| RT
  RT -->|"POST /bookings"| P2
  RT -->|"DELETE /bookings/{id}"| P8
  RT -->|"GET /bookings"| P11
  RT -->|"GET /"| P15
  RT -->|"admin endpoints"| A2
  P2 --> D2
  D2 -->|"no"| E2
  E2 --> S2
  D2 -->|"yes"| P3
  P3 --> D3
  D3 -->|"no"| E7
  E7 --> S2
  D3 -->|"yes"| D4
  D4 -->|"no"| E3
  E3 --> S2
  D4 -->|"yes"| P4
  P4 --> D5
  D5 -->|"yes"| P5
  P5 --> D6
  D6 -->|"yes"| E4
  E4 --> S5
  D6 -->|"no"| E4B
  E4B --> S5
  D5 -->|"no"| P6
  P6 --> P7
  P7 --> S3
  S3 --> S4
  S5 --> S4
  S2 --> S4
  P8 --> D7
  D7 -->|"no"| E8
  E8 --> S2
  D7 -->|"yes"| D8
  D8 -->|"no"| E9
  E9 --> S2
  D8 -->|"yes"| P9
  P9 --> P10
  P10 --> C2
  C2 --> S4
  P11 --> P12
  P12 --> L2
  L2 --> S4
  P1H --> D1H
  D1H -->|"no"| E1H
  E1H --> S2
  D1H -->|"yes"| P16
  P16 --> P15
  P15 --> H2
  H2 --> H3
  H3 --> P17
  P17 --> D10
  D10 -->|"no"| E11
  E11 --> S2
  D10 -->|"yes, booking form"| P2
  D10 -->|"yes, cancel form"| P8
  P13 --> D9
  D9 -->|"yes"| P14
  P14 --> X2
  D9 -->|"no"| E10
  E10 --> X2
  A2 --> D11
  D11 -->|"no"| E5
  E5 --> A6
  D11 -->|"yes"| A3
  A3 --> D12
  D12 -->|"no"| E12
  E12 --> A6
  D12 -->|"yes, or staff create"| D13
  D13 -->|"yes"| E6
  E6 --> A6
  D13 -->|"no"| A4
  A4 --> A5
  A5 --> A6
  R0 --> R1
  R1 --> R2
  R2 --> R3
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class Staff {
    +int id
    +String name
    +String email
    +String tokenHash
    +authenticate(token) Staff
    +issueToken() String
    +delete() void
  }
  class Room {
    +int id
    +String name
    +RoomStatus status
    +rename(newName) void
    +close() void
  }
  class Booking {
    +int id
    +date bookingDate
    +int startHour
    +int endHour
    +create() Booking
    +cancel() void
    +overlaps(other) bool
  }
  class BookingConflict {
    +String code
    +String message
    +Integer nextFreeHour
  }
  class BookingHttpHandler {
    +handleRequest(request) Response
    +renderHtmlPage(staff, rooms, bookings) String
    +parseJsonBody(request) dict
    +readSessionCookie(request) String
    +setSessionCookie(response, sessionId) void
    +healthCheck() Response
  }
  class SessionStore {
    +createSession(staffId) String
    +resolveSession(sessionId) Staff
    +destroySession(sessionId) void
    +buildSetCookieHeader(sessionId) String
  }
  class TokenAuthenticator {
    +authenticate(tokenHeader) Session
    +hashToken(token) String
    +requireRole(session, role) void
  }
  class BookingService {
    +createBooking(staff, roomId, date, startHour, endHour) Booking
    +cancelBooking(staff, bookingId) void
    +listOwnBookings(staff) Booking[]
    +validateRules(roomId, date, startHour, endHour) void
    +findNextFreeHour(roomId, date, startHour) Integer
  }
  class RoomService {
    +createRoom(name) Room
    +renameRoom(roomId, newName) Room
    +closeRoom(roomId) void
    +listOpenRooms() Room[]
  }
  class StaffService {
    +createStaff(name, email, role) Staff
    +deleteStaff(staffId) void
  }
  class SqliteRepository {
    +findStaffByTokenHash(hash) Staff
    +findStaff(staffId) Staff
    +findRoom(roomId) Room
    +findRoomByName(name) Room
    +findBooking(bookingId) Booking
    +findOverlappingBookings(roomId, date, startHour, endHour) Booking[]
    +listBookingsForRoom(roomId, date) Booking[]
    +insertBooking(booking) int
    +deleteBooking(bookingId) void
    +listBookingsByStaff(staffId) Booking[]
    +insertRoom(room) int
    +updateRoom(room) void
    +insertStaff(staff) int
    +deleteStaffAndFutureBookings(staffId) void
    +anonymizePastBookings(staffId) int
    +deleteBookingsEndedBefore(cutoff) int
    +healthCheck() bool
    +beginImmediate() void
    +commit() void
    +rollback() void
  }
  class RetentionJob {
    +runOnce() int
    +startScheduler() void
  }
  class RoomStatus {
    <<enumeration>>
    Open
    Closed
  }
  Staff "1" --> "0..*" Booking : owns
  Room "1" --> "0..*" Booking : hosts
  Room "1" --> "1" RoomStatus : has
  Booking "0..1" --> "0..1" BookingConflict : reports
  BookingHttpHandler --> TokenAuthenticator : authenticates via
  BookingHttpHandler --> SessionStore : keeps HTML sessions
  BookingHttpHandler --> BookingService : delegates booking calls
  BookingHttpHandler --> RoomService : delegates room admin calls
  BookingHttpHandler --> StaffService : delegates staff admin calls
  TokenAuthenticator --> SqliteRepository : looks up staff
  SessionStore ..> Staff : resolves
  BookingService --> SqliteRepository : reads and writes bookings
  RoomService --> SqliteRepository : reads and writes rooms
  StaffService --> SqliteRepository : creates staff, deletes staff and future bookings, anonymizes past bookings
  RetentionJob --> SqliteRepository : deletes expired bookings
  BookingService ..> Booking : creates
  BookingService ..> BookingConflict : returns
  RoomService ..> Room : manages
  StaffService ..> Staff : creates and deletes
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
  %% entities: Booking, Room, Staff
  %% Booking (a booking row exists only while confirmed; cancel and retention delete the row)
  [*] --> Confirmed : create booking (rules valid, room open, no overlap)
  Confirmed --> [*] : cancel by owning staff member (row deleted, hours freed)
  Confirmed --> [*] : retention job (end datetime older than one year, row deleted)
  %% Room
  [*] --> Open : create room (admin, unique name)
  Open --> Closed : close room (admin)
  Closed --> [*]
  %% Staff
  [*] --> Active : create staff member (admin, personal token issued and stored hashed)
  Active --> [*] : delete staff (record and future bookings removed, past bookings anonymized)
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  actor Staff
  participant Proxy as Company Reverse Proxy
  participant API as BookingHttpHandler
  participant Auth as TokenAuthenticator
  participant Sessions as SessionStore
  participant Booking as BookingService
  participant Rooms as RoomService
  participant StaffSvc as StaffService
  participant Repo as SqliteRepository
  participant DB as SQLite Database
  Note over Staff,DB: Flow 1 - create booking (JSON API)
  Staff->>Proxy: HTTPS POST /bookings (token header, JSON body)
  Proxy->>API: HTTP POST /bookings (token header, JSON body)
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token missing, invalid or staff deleted
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 JSON {code, message}
    Proxy-->>Staff: 401 JSON {code, message}
  else token valid
    Auth-->>API: staff identity + role
    API->>Booking: createBooking(staff, roomId, date, startHour, endHour)
    Booking->>Booking: validate rules (weekday, 07:00-20:00, 1-4h, future start, <=30 days, no recurrence)
    alt validation fails
      Booking-->>API: 400 VALIDATION_ERROR
      API-->>Proxy: 400 JSON {code, message}
      Proxy-->>Staff: 400 JSON {code, message}
    else validation passes
      Booking->>Repo: findRoom(roomId)
      Repo->>DB: SELECT room
      DB-->>Repo: room row or none
      Repo-->>Booking: room or none
      alt room not found
        Booking-->>API: 404 ROOM_NOT_FOUND
        API-->>Proxy: 404 JSON {code, message}
        Proxy-->>Staff: 404 JSON {code, message}
      else room is Closed
        Booking-->>API: 409 ROOM_CLOSED
        API-->>Proxy: 409 JSON {code, message}
        Proxy-->>Staff: 409 JSON {code, message}
      else room is Open
        Booking->>Repo: beginImmediate()
        Repo->>DB: BEGIN IMMEDIATE
        Booking->>Repo: findOverlappingBookings(roomId, date, startHour, endHour)
        Repo->>DB: SELECT bookings WHERE overlap
        DB-->>Repo: overlapping rows
        Repo-->>Booking: overlapping bookings
        alt overlap found
          Booking->>Repo: listBookingsForRoom(roomId, date)
          Repo->>DB: SELECT bookings WHERE room and date
          DB-->>Repo: rows
          Repo-->>Booking: bookings
          Booking->>Booking: compute next free hour
          Booking->>Repo: rollback()
          Repo->>DB: ROLLBACK
          alt a free hour exists
            Booking-->>API: 409 ROOM_ALREADY_BOOKED + next_free_hour
            API-->>Proxy: 409 JSON {code, message, next_free_hour}
            Proxy-->>Staff: 409 JSON {code, message, next_free_hour}
          else no free hour remains
            Booking-->>API: 409 ROOM_ALREADY_BOOKED, next_free_hour null
            API-->>Proxy: 409 JSON {code, message: no free hour remains, next_free_hour: null}
            Proxy-->>Staff: 409 JSON {code, message: no free hour remains, next_free_hour: null}
          end
        else no overlap
          Booking->>Repo: insertBooking(booking)
          Repo->>DB: INSERT booking; COMMIT
          DB-->>Repo: bookingId
          Repo-->>Booking: bookingId
          Booking-->>API: 201 created booking
          API-->>Proxy: 201 JSON {id, room, date, startHour, endHour}
          Proxy-->>Staff: 201 JSON {id, room, date, startHour, endHour}
        end
      end
    end
  end
  Note over Staff,DB: Flow 2 - cancel own booking
  Staff->>Proxy: HTTPS DELETE /bookings/{id} (token header)
  Proxy->>API: HTTP DELETE /bookings/{id}
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token missing, invalid or staff deleted
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 JSON {code, message}
    Proxy-->>Staff: 401 JSON {code, message}
  else token valid
    API->>Booking: cancelBooking(staff, bookingId)
    Booking->>Repo: findBooking(bookingId)
    Repo->>DB: SELECT booking
    DB-->>Repo: booking row or none
    Repo-->>Booking: booking or none
    alt booking not found
      Booking-->>API: 404 BOOKING_NOT_FOUND
      API-->>Proxy: 404 JSON {code, message}
      Proxy-->>Staff: 404 JSON {code, message}
    else booking belongs to another staff member
      Booking-->>API: 403 FORBIDDEN
      API-->>Proxy: 403 JSON {code, message}
      Proxy-->>Staff: 403 JSON {code, message}
    else booking belongs to caller
      Booking->>Repo: deleteBooking(bookingId)
      Repo->>DB: DELETE booking; COMMIT
      DB-->>Repo: ok
      Repo-->>Booking: ok
      Booking-->>API: 204 No Content
      API-->>Proxy: 204 No Content
      Proxy-->>Staff: 204 No Content (hours freed for new bookings)
    end
  end
  Note over Staff,DB: Flow 3 - list own bookings
  Staff->>Proxy: HTTPS GET /bookings (token header)
  Proxy->>API: HTTP GET /bookings
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token missing, invalid or staff deleted
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 JSON {code, message}
    Proxy-->>Staff: 401 JSON {code, message}
  else token valid
    API->>Booking: listOwnBookings(staff)
    Booking->>Repo: listBookingsByStaff(staff.id)
    Repo->>DB: SELECT bookings WHERE staff_id = ?
    DB-->>Repo: rows
    Repo-->>Booking: bookings
    Booking-->>API: 200 own bookings
    API-->>Proxy: 200 JSON [bookings]
    Proxy-->>Staff: 200 JSON [bookings]
  end
  Note over Staff,DB: Flow 4 - HTML booking page with HttpOnly session cookie
  Staff->>Proxy: HTTPS GET /
  Proxy->>API: HTTP GET /
  API->>API: renderHtmlPage() with token form, no token in HTML
  API-->>Proxy: 200 text/html (token form, open rooms)
  Proxy-->>Staff: 200 text/html
  Staff->>Proxy: HTTPS POST /session (token in form body)
  Proxy->>API: HTTP POST /session
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token invalid
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 text/html with token form and error
    Proxy-->>Staff: 401 text/html with token form and error
  else token valid
    Auth-->>API: staff identity + role
    API->>Sessions: createSession(staff.id)
    Sessions-->>API: sessionId
    API-->>Proxy: 303 redirect to / with Set-Cookie session; HttpOnly; SameSite=Strict
    Proxy-->>Staff: 303 redirect, HttpOnly session cookie stored
    Staff->>Proxy: HTTPS GET / (session cookie)
    Proxy->>API: HTTP GET / (session cookie)
    API->>Sessions: resolveSession(sessionId)
    Sessions-->>API: staff identity
    API->>Rooms: listOpenRooms()
    Rooms->>Repo: SELECT rooms WHERE status = Open
    Repo->>DB: SELECT rooms
    DB-->>Repo: rows
    Repo-->>Rooms: rooms
    Rooms-->>API: open rooms
    API->>Booking: listOwnBookings(staff)
    Booking->>Repo: listBookingsByStaff(staff.id)
    Repo->>DB: SELECT bookings WHERE staff_id = ?
    DB-->>Repo: rows
    Repo-->>Booking: bookings
    Booking-->>API: own bookings
    API-->>Proxy: 200 text/html (rooms, free hours, own bookings, cancel forms; no token)
    Proxy-->>Staff: 200 text/html
    Staff->>Proxy: HTTPS POST /bookings (form body, session cookie)
    Proxy->>API: HTTP POST /bookings (form body, session cookie)
    API->>Sessions: resolveSession(sessionId)
    Sessions-->>API: staff identity
    API->>Booking: createBooking(staff, roomId, date, startHour, endHour)
    Booking->>Booking: validate rules (same rules as JSON API)
    alt validation fails
      Booking-->>API: 400 VALIDATION_ERROR
      API-->>Proxy: 400 text/html with error message, nothing stored
      Proxy-->>Staff: 400 text/html with error message
    else room already booked
      Booking-->>API: 409 ROOM_ALREADY_BOOKED + next_free_hour
      API-->>Proxy: 409 text/html with 'room already booked' and next free hour
      Proxy-->>Staff: 409 text/html with 'room already booked' and next free hour
    else booking created
      Booking-->>API: 201 created booking
      API-->>Proxy: 201 text/html showing confirmed booking
      Proxy-->>Staff: 201 text/html showing confirmed booking
    end
  end
  Note over Proxy,DB: Flow 5 - health check (no token required)
  Proxy->>API: HTTP GET /health
  API->>Repo: healthCheck()
  Repo->>DB: SELECT 1
  alt database reachable
    DB-->>Repo: ok
    Repo-->>API: true
    API-->>Proxy: 200 JSON {status: ok}
  else database unavailable
    DB-->>Repo: error
    Repo-->>API: false
    API-->>Proxy: 503 JSON {code: DB_UNAVAILABLE, message}
  end
  Note over Staff,DB: Flow 6 - administrator room administration
  Staff->>Proxy: HTTPS POST /rooms (admin token header, JSON body)
  Proxy->>API: HTTP POST /rooms
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token missing, invalid or staff deleted
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 JSON {code, message}
    Proxy-->>Staff: 401 JSON {code, message}
  else token valid but role is normal staff
    Auth-->>API: 403 FORBIDDEN
    API-->>Proxy: 403 JSON {code, message}
    Proxy-->>Staff: 403 JSON {code, message}
  else token valid and role is administrator
    Auth-->>API: administrator identity
    API->>Rooms: createRoom(name)
    Rooms->>Repo: findRoomByName(name)
    Repo->>DB: SELECT room WHERE name = ?
    DB-->>Repo: room row or none
    Repo-->>Rooms: room or none
    alt duplicate name
      Rooms-->>API: 409 DUPLICATE_NAME
      API-->>Proxy: 409 JSON {code, message}
      Proxy-->>Staff: 409 JSON {code, message}
    else name free
      Rooms->>Repo: insertRoom(room)
      Repo->>DB: INSERT room; COMMIT
      DB-->>Repo: roomId
      Repo-->>Rooms: roomId
      Rooms-->>API: 201 created room
      API-->>Proxy: 201 JSON {room}
      Proxy-->>Staff: 201 JSON {room}
    end
  end
  Note over Staff,DB: Flow 6b - administrator deletes a staff member
  Staff->>Proxy: HTTPS DELETE /staff/{id} (admin token header)
  Proxy->>API: HTTP DELETE /staff/{id}
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token missing, invalid or staff deleted
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 JSON {code, message}
    Proxy-->>Staff: 401 JSON {code, message}
  else token valid but role is normal staff
    Auth-->>API: 403 FORBIDDEN
    API-->>Proxy: 403 JSON {code, message}
    Proxy-->>Staff: 403 JSON {code, message}
  else token valid and role is administrator
    Auth-->>API: administrator identity
    API->>StaffSvc: deleteStaff(staffId)
    StaffSvc->>Repo: findStaff(staffId)
    Repo->>DB: SELECT staff WHERE id = ?
    DB-->>Repo: staff row or none
    Repo-->>StaffSvc: staff or none
    alt staff not found
      StaffSvc-->>API: 404 STAFF_NOT_FOUND
      API-->>Proxy: 404 JSON {code, message}
      Proxy-->>Staff: 404 JSON {code, message}
    else staff exists
      StaffSvc->>Repo: deleteStaffAndFutureBookings(staffId)
      Repo->>DB: BEGIN IMMEDIATE; DELETE future bookings; DELETE staff; anonymize past bookings; COMMIT
      DB-->>Repo: ok
      Repo-->>StaffSvc: ok
      StaffSvc-->>API: 204 No Content
      API-->>Proxy: 204 No Content
      Proxy-->>Staff: 204 No Content (deleted staff token now returns 401)
    end
  end
  Note over Staff,DB: Flow 6c - administrator creates a staff member
  Staff->>Proxy: HTTPS POST /staff (admin token header, JSON body: name, email, role)
  Proxy->>API: HTTP POST /staff
  API->>Auth: authenticate(token)
  Auth->>Repo: findStaffByTokenHash(hash(token))
  Repo->>DB: SELECT staff WHERE token_hash = ?
  DB-->>Repo: staff row or none
  Repo-->>Auth: staff row or none
  alt token missing, invalid or staff deleted
    Auth-->>API: 401 UNAUTHORIZED
    API-->>Proxy: 401 JSON {code, message}
    Proxy-->>Staff: 401 JSON {code, message}
  else token valid but role is normal staff
    Auth-->>API: 403 FORBIDDEN
    API-->>Proxy: 403 JSON {code, message}
    Proxy-->>Staff: 403 JSON {code, message}
  else token valid and role is administrator
    Auth-->>API: administrator identity
    API->>StaffSvc: createStaff(name, email, role)
    StaffSvc->>StaffSvc: issueToken() and hashToken(token)
    StaffSvc->>Repo: insertStaff(staff with tokenHash)
    Repo->>DB: INSERT staff; COMMIT
    DB-->>Repo: staffId
    Repo-->>StaffSvc: staffId
    StaffSvc-->>API: 201 created staff + one-time plaintext token
    API-->>Proxy: 201 JSON {id, name, email, role, token}
    Proxy-->>Staff: 201 JSON (token shown once, stored only as hash)
  end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  Proxy(["Company Reverse Proxy"])
  subgraph App["Booking Application (single Python process)"]
    HTTP["<<component>>\nBookingHttpHandler"]
    AUTH["<<component>>\nTokenAuthenticator"]
    SESS["<<component>>\nSessionStore"]
    BOOK["<<component>>\nBookingService"]
    ROOMS["<<component>>\nRoomService"]
    STAFFS["<<component>>\nStaffService"]
    RET["<<component>>\nRetentionJob"]
    REPO["<<component>>\nSqliteRepository"]
  end
  DB[("<<component>>\nSQLite Database")]
  Proxy -.->|"<<use>> health probe, JSON API, HTML forms"| HTTP
  HTTP -.->|"<<use>>"| AUTH
  HTTP -.->|"<<use>>"| SESS
  HTTP -.->|"<<use>>"| BOOK
  HTTP -.->|"<<use>>"| ROOMS
  HTTP -.->|"<<use>>"| STAFFS
  AUTH -.->|"<<use>>"| REPO
  BOOK -.->|"<<use>>"| REPO
  ROOMS -.->|"<<use>>"| REPO
  STAFFS -.->|"<<use>>"| REPO
  RET -.->|"<<use>>"| REPO
  REPO -.->|"<<use>>"| DB
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  subgraph ProxyNode["<<device>>\nCompany Reverse Proxy Host"]
    PROXY["<<artifact>>\nreverse-proxy.conf"]
  end
  subgraph DockerHost["<<device>>\nDocker Host"]
    subgraph ApiContainer["<<executionEnvironment>>\napi container (python:3, plain HTTP)"]
      APP["<<artifact>>\napp (BookingHttpHandler, SessionStore, services, RetentionJob, sqlite3)"]
    end
    subgraph DataVolume["<<executionEnvironment>>\nvolume booking-data"]
      DBFILE["<<artifact>>\nbookings.sqlite3"]
    end
  end
  PROXY -->|"HTTPS from clients, terminated here; plain HTTP inside: JSON API with token header, HTML forms with HttpOnly session cookie, GET /health probe (no TLS in container)"| APP
  APP -->|"file I/O: SQLite pages and transactions (sqlite3, no network)"| DBFILE
```

---

_Design status: approved_
