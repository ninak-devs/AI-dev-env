# Requirements

## Raw description

"A room booking system where staff reserve meeting rooms by the hour. It needs a web API, persistent storage and a docker deployment."

## User requirements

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
- UR-11: Staff can give a booking a short title of at most 60 characters, which the API returns with the booking and the HTML page shows in the room schedule next to the time.

## System requirements

### REQ-1.1 - API token authentication

Refines: UR-7

Every API request except the health check must include the staff member's personal API token in a request header. The API maps the token to exactly one active staff member and role. Missing, invalid or deleted-staff tokens are rejected with HTTP 401 and a JSON error containing a machine-readable code and human-readable message. Tokens must not be accepted after the staff member is deleted.

Acceptance criteria:
- A request without a token returns HTTP 401.
- A request with an invalid token returns HTTP 401.
- A request with a valid normal-staff token can create a booking for that staff member.
- A request with a valid administrator token can call administrator endpoints.
- After an administrator deletes a staff member, that staff member's token returns HTTP 401.

### REQ-1.2 - Role-based authorization

Refines: UR-7

Normal staff may create bookings only for themselves and cancel only their own bookings. Room administrators may additionally create rooms, rename rooms, close rooms and delete staff members. Normal staff must receive HTTP 403 when attempting administrator actions or when attempting to cancel another staff member's booking.

Acceptance criteria:
- A normal-staff token calling a room-creation endpoint receives HTTP 403.
- A normal-staff token cancelling another staff member's booking receives HTTP 403.
- An administrator token can create a room successfully.
- An administrator token can rename a room successfully.
- An administrator token can close a room successfully.
- An administrator token can delete a staff member successfully.

### REQ-2.1 - Booking time and duration validation

Refines: UR-1

A booking consists of a room, a staff member, a date, a start hour, an end hour and an optional title. Start and end must be whole hours. The booking must be on a weekday (Monday through Friday). The start hour must be at least 07:00 and the end hour must be at most 20:00. The duration must be between 1 and 4 hours inclusive. The booking start datetime must be strictly after the current time, so an hour that has already started cannot be booked. The booking start date must be no more than 30 calendar days after the current date. Recurring bookings are not supported and must be rejected. The optional booking title is validated according to REQ-2.4. Invalid requests return HTTP 400 with a JSON error code and message. The same validation rules apply to bookings submitted through the HTML page (REQ-4.5).

Acceptance criteria:
- A booking starting at 06:00 is rejected with HTTP 400.
- A booking ending at 21:00 is rejected with HTTP 400.
- A booking lasting 5 hours is rejected with HTTP 400.
- A booking on Saturday or Sunday is rejected with HTTP 400.
- A booking whose start hour has already started is rejected with HTTP 400.
- A booking starting more than 30 calendar days in the future is rejected with HTTP 400.
- A booking from 07:00 to 08:00 on a weekday within 30 days is accepted with HTTP 201.
- A booking lasting exactly 4 hours within the allowed window is accepted with HTTP 201.
- A request containing a recurring-booking field or recurrence pattern is rejected with HTTP 400.
- A booking with a title longer than 60 characters is rejected with HTTP 400.
- A booking submitted through the HTML page that violates any of these rules is rejected and no booking is stored.

### REQ-2.2 - Atomic conflict prevention and next-free-hour response

Refines: UR-3

When a booking is created, the system must atomically check for any overlapping booking in the same room. The first committed request wins. If the requested room is already booked for any part of the requested interval, the second request must be rejected with HTTP 409, a JSON error code ROOM_ALREADY_BOOKED, a human-readable message stating 'room already booked', and a next_free_hour field. The next_free_hour must be the earliest whole hour on the same weekday within 07:00-20:00 that starts after the requested start hour and is not booked for that room; if no such hour exists, next_free_hour is null and the message states that no free hour remains. No partial booking may be persisted. The same conflict rules and next-free-hour information apply to bookings submitted through the HTML page (REQ-4.5).

Acceptance criteria:
- Two concurrent identical booking requests for the same room and hour result in exactly one HTTP 201 and one HTTP 409.
- The HTTP 409 response contains the message 'room already booked'.
- The HTTP 409 response contains a next_free_hour value that is actually free for that room.
- If no free hour remains after the requested start hour, the HTTP 409 response contains next_free_hour null and a message stating no free hour remains.
- After the concurrent test, the database contains no overlapping bookings for the same room.
- A booking submitted through the HTML page for an already booked hour is rejected and the page shows the 'room already booked' message with the next free hour.

### REQ-2.3 - Booking cancellation

Refines: UR-2

A staff member can cancel a booking by its identifier only if the booking belongs to that staff member. A successful cancellation deletes the booking and immediately frees the reserved hours for new bookings. Cancelling a non-existent booking returns HTTP 404. Cancelling another staff member's booking returns HTTP 403. Cancellation is available both through the JSON API and through the HTML page (REQ-4.5).

Acceptance criteria:
- A staff member cancelling their own booking receives HTTP 204.
- After cancellation, the same room and hour can be booked again.
- A staff member cancelling another staff member's booking receives HTTP 403.
- Cancelling a non-existent booking returns HTTP 404.
- A staff member can cancel their own booking from the HTML page and the booking is removed.

### REQ-2.4 - Booking title

Refines: UR-11

A booking may include an optional short title. The title is a string of at most 60 characters. A title longer than 60 characters is rejected with HTTP 400 and a JSON error code and message, and no booking is stored. The title is persisted with the booking, returned in every API response that returns booking data (including create-booking and list-own-bookings responses), and displayed in the HTML room schedule next to the booking's time. An omitted or empty title is allowed and is returned as an empty string or null consistently.

Acceptance criteria:
- A booking created with a title of 60 characters is accepted with HTTP 201 and the title is returned in the response.
- A booking created with a title longer than 60 characters is rejected with HTTP 400 and no booking is stored.
- A booking created without a title is accepted and the response contains an empty or null title consistently.
- A list-own-bookings response includes the title of each booking.
- The HTML room schedule shows each booking's title next to its time.
- The booking title is still returned after restarting the API and database containers.

### REQ-3.1 - Room administration

Refines: UR-4

Room administrators can create a room with a unique name, rename an existing room, and close an existing room. A closed room cannot be used for new bookings. Closing a room does not automatically cancel existing future bookings. Creating a room with a duplicate name returns HTTP 409. Renaming to a duplicate name returns HTTP 409.

Acceptance criteria:
- An administrator can create a room and it appears in the room list.
- Creating a room with an existing name returns HTTP 409.
- An administrator can rename a room and the new name is returned by the API.
- Renaming a room to an existing name returns HTTP 409.
- After a room is closed, a new booking for that room is rejected.
- Existing future bookings for a closed room remain retrievable.

### REQ-3.2 - Staff deletion and future-booking removal

Refines: UR-5

An administrator can delete a staff member by identifier. In one transaction, the system must delete the staff record and all future bookings belonging to that staff member (bookings whose start datetime is after the current time). Past bookings must remain for the one-year retention period, with the staff reference anonymized so the deleted staff member is no longer identifiable from them. After deletion, the staff member's API token must be invalid.

Acceptance criteria:
- An administrator deleting a staff member receives HTTP 204.
- After deletion, the staff member's token returns HTTP 401.
- All future bookings of the deleted staff member are removed.
- Past bookings of the deleted staff member remain until the one-year retention deletion and contain no direct staff identifier.
- A normal-staff token attempting to delete a staff member receives HTTP 403.

### REQ-4.1 - Persistent storage

Refines: UR-8

Rooms, staff members and bookings, including the optional booking title, must be stored in a persistent SQLite database file accessed through the Python sqlite3 module. Confirmed bookings must survive restart of the API container and the database container when the configured persistent volume is retained. The system must not rely on in-memory storage for any booking, room or staff record.

Acceptance criteria:
- A booking created through the API is still returned after restarting the API and database containers.
- A booking title is still returned after restarting the API and database containers.
- Room and staff records are still present after restarting the containers.
- The SQLite database file resides on a Docker volume mount path.
- No booking, room or staff record is stored only in application memory.
- The database is opened through the standard-library sqlite3 module with no external database driver.

### REQ-4.2 - Docker deployment

Refines: UR-8

The system must be deployable with Docker. A Dockerfile must build the web API from a plain Python 3 base image without any package installation step, and a Docker Compose configuration must start the API and mount the persistent SQLite volume. Configuration must be supplied through environment variables. The API must expose a health-check endpoint that returns HTTP 200 when the API and database connection are ready. The application serves plain HTTP inside its container; HTTPS is terminated by the company reverse proxy in front of it, so no TLS certificate or TLS listener is configured in the application or the container.

Acceptance criteria:
- Running docker compose up starts the API and database without manual steps.
- The health-check endpoint returns HTTP 200 after startup.
- The health-check endpoint returns a non-200 status when the database connection is unavailable.
- Configuration values such as database path and port are read from environment variables.
- Data remains available after docker compose down followed by docker compose up when the volume is retained.
- The Docker image build performs no pip install or other package installation step.
- The application listens on plain HTTP inside the container and requires no TLS certificate or TLS configuration to start.

### REQ-4.3 - Automatic one-year booking retention deletion

Refines: UR-6

A scheduled job must run at least once per day and delete bookings whose end datetime is older than one year from the current time. The job must be idempotent, must not delete future bookings, and must log the number of deleted bookings. The job must be scheduled using standard-library facilities (for example sched or threading) or an OS cron entry, without third-party dependencies.

Acceptance criteria:
- A booking whose end datetime is 366 days old is deleted by the retention job.
- A booking whose end datetime is 364 days old is retained by the retention job.
- A future booking is never deleted by the retention job.
- Running the retention job twice in succession does not produce errors and does not delete additional valid bookings.
- The retention job writes a log entry containing the number of deleted bookings.
- The retention job runs without any third-party scheduling library.

### REQ-4.4 - Web API contract and error format

Refines: UR-8

The system must expose a JSON REST web API with at least these operations: create booking, cancel booking, list the authenticated staff member's bookings, create room, rename room, close room, and delete staff member. Booking responses must include the booking title when one was supplied. All error responses must be JSON objects containing a machine-readable code and a human-readable message. Conflict responses must additionally contain next_free_hour as specified in REQ-2.2. The API must be served by the Python standard-library HTTP server (http.server) in the same process that serves the HTML page.

Acceptance criteria:
- The API accepts and returns JSON for all documented endpoints.
- A create-booking request returns HTTP 201 with the created booking identifier.
- A create-booking response includes the submitted booking title.
- A list-own-bookings request returns only bookings belonging to the authenticated staff member.
- A list-own-bookings response includes each booking's title.
- Every tested error response contains both a code field and a message field.
- A room-conflict response contains the next_free_hour field.
- The API is served by http.server from the standard library with no web framework installed.

### REQ-4.5 - HTML booking page

Refines: UR-9

The application must serve a small server-rendered HTML page at GET / in addition to the JSON API. The page lets a staff member authenticate by pasting their personal API token into a form field; the token is kept in an HttpOnly session cookie for subsequent page requests and is never rendered into the HTML. The page lists the open rooms and, for a chosen room and weekday, the free whole hours between 07:00 and 20:00. The booking form includes an optional title field of at most 60 characters. The room schedule lists existing bookings for the chosen room and weekday with each booking's title next to its time. Submitting the form creates a booking through the same validation and conflict rules as the JSON API (REQ-2.1, REQ-2.2, REQ-2.4). On success the page shows the confirmed booking; on a conflict it shows the 'room already booked' message together with the next free hour; on validation errors it shows the error message and creates nothing. The page also lists the authenticated staff member's own bookings with a cancel action. The page must be plain HTML generated by the standard library with no external assets, no CDN references and no third-party JavaScript.

Acceptance criteria:
- GET / returns HTTP 200 with Content-Type text/html.
- The page lists the currently open rooms.
- The booking form includes an optional title field.
- Submitting the booking form for a free weekday hour creates the booking and the page shows it as confirmed.
- Submitting a booking with a title of 60 characters creates the booking and the title is shown in the room schedule next to the time.
- Submitting a booking with a title longer than 60 characters shows the validation error message and no booking is created.
- Submitting a booking for an already booked hour shows the 'room already booked' message and the next free hour.
- Submitting an invalid booking (for example 5 hours or a weekend) shows the validation error message and no booking is created.
- The page lists the authenticated staff member's own bookings and offers a cancel action that removes the booking.
- The page loads without any external network request (no CDN, font or third-party script).
- The API token is not present in the rendered HTML of any page response.

### REQ-4.6 - Standard-library-only implementation

Refines: UR-10

The web API, the HTML page and the retention job must be implemented using only the Python 3 standard library: http.server (or socketserver) for HTTP, sqlite3 for persistence, plus standard modules such as json, sched, threading and logging. No third-party package may be imported at runtime or required at build time, and there is no pip install step. The application must start with a single documented command (for example python3 -m app) in an offline sandbox that has only CPython installed.

Acceptance criteria:
- Starting the application requires no package installation step.
- A scan of the imports in the source tree finds only Python standard-library modules.
- The application starts and serves GET /health and GET / from a container built on a plain python:3 base image without pip install.
- No requirements file or lockfile referencing third-party packages exists in the repository.
- The application starts successfully in an environment without network access.

## Non-functional requirements

- **NFR-1** [Performance]: Under a load profile of 200 staff, 20 rooms and up to 500 bookings per day, the 95th percentile response time for a booking request must be below 1000 ms.
- **NFR-2** [Security]: API tokens must be stored hashed at rest and must never appear in application logs or in rendered HTML; every request except the health check must present a valid token that maps to exactly one active staff member and role. TLS is out of scope for the application: it serves plain HTTP inside its container and HTTPS is terminated by the company reverse proxy in front of it.
- **NFR-3** [Privacy/GDPR]: When an administrator deletes a staff member, the staff record and all future bookings must be removed in a single transaction, and past bookings must be anonymized so the deleted staff member is not identifiable; retained bookings must be deleted no later than one year after their end datetime.
- **NFR-4** [Availability]: Committed bookings must have zero data loss across API or database container restarts when the persistent volume is retained; the recovery point objective for committed transactions is 0.
- **NFR-5** [Usability]: Every API error response must include a machine-readable code and a human-readable message; a room-conflict response must name the next free hour or explicitly state that no free hour remains.
- **NFR-6** [Usability]: The HTML booking page must be usable without JavaScript and without external assets: it renders as server-side HTML, every action is reachable by a plain form submit, and the page must render within 1000 ms on the sandbox host.
- **NFR-7** [Portability]: The application must run on a plain CPython 3 installation with only the standard library available: zero third-party runtime dependencies, no pip install step, and successful startup in an offline sandbox.
- **NFR-8** [Usability]: Booking titles must be at most 60 characters; longer titles must be rejected with a clear error and must never be silently truncated, and a stored title must be displayed unchanged in the HTML room schedule next to the booking time.

## Clarification questions

- **Q1** [Scope] Which booking rules must the system enforce: maximum booking duration, how far in advance a booking may be made, minimum notice, and whether recurring bookings are supported?
  - Answer: A booking always covers whole hours between 07:00 and 20:00 on weekdays, lasts at most four hours, can be made up to 30 days ahead but never for an hour that has already started, and recurring bookings are not needed.
- **Q2** [Error Handling] When two staff members attempt to book the same room for the same hour at the same time, what should the system do with the second request?
  - Answer: The first request wins and the second one is rejected with a clear 'room already booked' message that also names the next free hour of that room.
- **Q3** [Data Persistence] How long must past bookings and staff data be retained, and must a staff member be able to have their personal data deleted on request?
  - Answer: Bookings older than one year are deleted automatically, and an administrator can delete a staff member on request, which also removes all of that person's future bookings.
- **Q4** [NFR] What usage level must the system support (number of staff, rooms and bookings per day) and what response time is acceptable for a booking request?
  - Answer: It serves about 200 staff and 20 rooms with up to 500 bookings per day, and a booking request should be answered within one second.
- **Q5** [Security] How do staff authenticate to the web API, and which distinct roles (for example staff versus room administrator) must exist with different permissions?
  - Answer: Every staff member sends a personal API token in a request header; room administrators can additionally create, rename and close rooms, while normal staff can only book and cancel their own bookings.

_Status: approved; ambiguous: False_
