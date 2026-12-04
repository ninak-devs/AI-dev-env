# Requirements

## Raw description

A service that watches weather and stock market data and alerts users when their rules are triggered. It needs a background worker that collects the data, an event queue between the components, a web frontend and a Docker deployment.

## User requirements

- UR-1: Collect weather and stock measurements from built-in simulated providers and make them available for rule evaluation.
- UR-2: Allow users to define and manage threshold rules and percent-change rules on single metrics.
- UR-3: Detect rule triggers and deliver alerts to users within 30 seconds of the triggering measurement.
- UR-4: Handle provider failures by retrying, marking metrics stale, suppressing evaluation on stale data, and showing stale status in the frontend.
- UR-5: Persist users, rules, measurements, event queue, and alert history in SQLite with defined retention and deletion behavior.
- UR-6: Provide a web frontend for viewing metrics, managing rules, and viewing alert history with delivery status.
- UR-7: Provide a Docker deployment with separate web, collector and evaluator services sharing one SQLite volume, plus a single-container mode that starts all three processes for automated verification.
- UR-8: Implement the whole system using only the Python standard library, with no third-party runtime dependencies.
- UR-9: Allow the collection interval, the retry backoff delays and the frontend refresh interval to be configured via environment variables with defined defaults, so automated tests can run with short intervals.
- UR-10: Ensure that the web server, collector and evaluator start reliably against the shared SQLite database, including when all three initialise a fresh database concurrently, without crashing on database lock errors.

## System requirements

### REQ-1.1 - Provider adapter interface and simulated providers

Refines: UR-1

The system shall define a provider adapter interface. The built-in weather provider shall produce temperature and wind values for 5 configured cities; the built-in stock provider shall produce price values for 5 configured symbols. Each provider shall emit a new value every collection interval, which is configurable via the environment variable COLLECTION_INTERVAL_SECONDS with a default of 10 seconds, using a random walk. The built-in providers shall make no network calls and shall be implemented using only the Python standard library.

Acceptance criteria:
- With network disabled, the worker collects values for all 5 cities and all 5 symbols.
- New measurements for each metric are produced at the configured collection interval (default 10 seconds).
- Setting COLLECTION_INTERVAL_SECONDS to a short value (e.g. 1) causes measurements to be produced at that shorter interval.
- No outbound network connections are made by the built-in providers.
- The provider adapter interface can be mocked or replaced without changing rule evaluation logic.
- The provider modules import only Python standard library modules.

### REQ-1.2 - Collector worker

Refines: UR-1

A collector worker process shall poll the configured providers every collection interval (environment variable COLLECTION_INTERVAL_SECONDS, default 10 seconds), persist each measurement with metric identifier, value, collection timestamp, and stale flag, and write a measurement event into the SQLite event queue table. The collector shall run as its own process and shall not depend on the web server or the evaluator being up.

Acceptance criteria:
- After 60 seconds of operation at the default interval, at least 5 measurements per configured metric are persisted.
- Each persisted measurement has a metric identifier, value, collection timestamp, and stale flag.
- A corresponding measurement event row exists in the event queue table for each collected measurement.
- The collector operates without requiring the web server or the evaluator to be running.
- The collector is started as a separate process from the web server and the evaluator.
- The collector uses the interval configured via COLLECTION_INTERVAL_SECONDS and falls back to 10 seconds when the variable is unset.

### REQ-2.1 - Rule CRUD and supported rule types

Refines: UR-2

Users shall be able to create, read, update, and delete rules. Supported rule types are: (a) threshold above or below a value on one metric; (b) percent change greater than X percent within the last N minutes. Combined weather-and-stock conditions shall be rejected.

Acceptance criteria:
- A threshold rule for temperature in Zurich below 0 can be created and persisted.
- A percent-change rule for stock ABC greater than 5 percent within 30 minutes can be created and persisted.
- A rule combining weather and stock conditions is rejected with a validation error.
- Created rules can be read, updated, and deleted through the frontend or API.

### REQ-2.2 - Rule validation

Refines: UR-2

A rule must reference an existing metric. Threshold values must be numeric. Percent-change rules must have X greater than 0 and N as a positive integer number of minutes. Invalid rules shall be rejected with an error.

Acceptance criteria:
- A non-numeric threshold value is rejected.
- A percent-change rule with X equal to 0 is rejected.
- A percent-change rule with N equal to 0 is rejected.
- A rule referencing an unknown metric is rejected.

### REQ-2.3 - Rule evaluation semantics

Refines: UR-2

A threshold rule triggers on a transition from false to true between consecutive evaluations; the initial state is false. A percent-change rule compares the current value to the measurement at or before N minutes ago and triggers when the absolute percent change is greater than X and the previous evaluation was not triggered; if no baseline measurement exists, no trigger occurs. One alert is generated per rule per crossing, and the rule rearms only after its condition has been false.

Acceptance criteria:
- For an above-120 threshold rule, values 119 then 121 trigger one alert; 121 then 122 trigger no additional alert; 121 then 119 then 121 trigger a second alert.
- For a below-0 threshold rule, values 1 then -1 trigger one alert.
- For a percent-change rule with X=5, baseline 100 and current 106 trigger an alert; 106 then 107 trigger no additional alert; 100 then 104 trigger no alert.
- If no baseline measurement exists for the N-minute window, no alert is generated.

### REQ-3.1 - Event queue between components

Refines: UR-3

The event queue shall be a table in the shared SQLite database. The collector shall insert measurement events into this table; the evaluator shall consume them with at-least-once delivery semantics and an idempotent consumer, so that redelivery of the same event does not produce duplicate alerts. The evaluator shall publish alert events when rules trigger. Processed events shall be retained for 24 hours.

Acceptance criteria:
- When the evaluator is stopped, the collector continues to insert measurement events into the event queue table.
- When the evaluator is started, queued measurement events are consumed and evaluated.
- An event is marked processed only after the evaluator has finished handling it; an event left unprocessed is picked up again on the next evaluator cycle.
- Delivering the same measurement event twice results in exactly one alert for the affected rule crossing.
- Processed events have a processed status and timestamp.
- Processed events older than 24 hours are purged by the worker.

### REQ-3.2 - Alert generation and delivery status

Refines: UR-3

When a rule triggers, the system shall create an alert containing the rule identifier, user identifier, metric, triggering value, timestamp, and delivery status pending. Alerts are shown in the application only; there is no email or other external delivery channel. The alert shall become delivered when it is available in the user's frontend alert history. No duplicate alert shall be created for the same rule crossing.

Acceptance criteria:
- Triggering a rule creates an alert row with status pending.
- The alert status transitions to delivered when it appears in the user's frontend alert history.
- Re-evaluating the same triggered condition does not create a second alert for the same crossing.
- The alert history displays the alert with its delivery status.
- No outbound notification channel (email, webhook, SMS) is used for alert delivery.

### REQ-3.3 - Alert latency

Refines: UR-3

An alert shall appear in the user's frontend alert history within 30 seconds after the triggering measurement was collected.

Acceptance criteria:
- In a test where a rule condition becomes true, the alert is visible in the frontend within 30 seconds of the triggering measurement's collection timestamp.
- The alert timestamp and the triggering measurement timestamp are both stored and can be compared.

### REQ-3.4 - Evaluator worker

Refines: UR-3

An evaluator worker process shall consume measurement events from the SQLite event queue, evaluate all active rules against the referenced metric, write alerts for triggered rules, and mark consumed events as processed. The evaluator shall run as its own process, independent of the collector and the web server.

Acceptance criteria:
- The evaluator runs as a separate process from the collector and the web server.
- A measurement event inserted by the collector is evaluated by the evaluator without restarting either process.
- A triggered rule results in an alert row written by the evaluator.
- Consumed events are marked processed with a timestamp.
- Stopping and restarting the evaluator does not lose unprocessed events.

### REQ-4.1 - Provider failure injection and retry

Refines: UR-4

The simulated providers shall fail according to the FAILURE_RATE environment variable. On a failed fetch, the collector shall retry up to 3 times with backoff delays configurable via the environment variable RETRY_BACKOFF_SECONDS (default 1, 2, and 4 seconds). If all attempts fail, the metric shall be marked stale.

Acceptance criteria:
- With FAILURE_RATE set to 1.0, a metric becomes stale after the initial attempt and 3 retries.
- The retry delays are 1, 2, and 4 seconds by default and are read from RETRY_BACKOFF_SECONDS when set.
- Setting RETRY_BACKOFF_SECONDS to short values (e.g. 0.1,0.1,0.1) causes the retries to use those delays.
- With FAILURE_RATE set to 0, no metric is marked stale due to provider failure.
- The stale flag is persisted for the affected metric.

### REQ-4.2 - Stale data handling

Refines: UR-4

Rules referencing a stale metric shall not be evaluated. No alerts shall be generated from stale data. The frontend shall display a stale indicator for stale metrics. The stale flag shall be cleared on the next successful collection for that metric.

Acceptance criteria:
- When a metric is stale, a rule on that metric does not trigger even if the last stored value would satisfy the condition.
- No alert is generated while the metric is stale.
- The frontend shows a stale indicator for the stale metric.
- After the next successful collection, the stale indicator is cleared and evaluation resumes.

### REQ-5.1 - SQLite persistence schema

Refines: UR-5

A single SQLite database file shall store users, rules, measurements, the event queue, and alert history. Users shall have a unique username. Measurements shall include a stale flag. Alerts shall include delivery status pending or delivered. The database file shall live on a volume shared by the web, collector and evaluator processes. The database shall be switched to WAL journal mode during initialisation.

Acceptance criteria:
- The SQLite schema contains tables for users, rules, measurements, event queue, and alerts.
- A user, rule, measurement, event, and alert can be created and read back.
- Data persists across a restart of the application containers.
- Alert delivery status is constrained to pending or delivered.
- All three processes read and write the same SQLite file.
- After initialisation the database reports WAL as its journal mode.

### REQ-5.2 - Retention purge

Refines: UR-5

The worker shall purge measurements older than 24 hours, processed events older than 24 hours, and alerts older than 30 days.

Acceptance criteria:
- Measurements with timestamps older than 24 hours are removed by the purge process.
- Processed events with timestamps older than 24 hours are removed by the purge process.
- Alerts with timestamps older than 30 days are removed by the purge process.
- Records newer than the retention thresholds remain after purge.

### REQ-5.3 - User deletion cascade and privacy

Refines: UR-5

Users shall be identified by username only; no email address shall be stored. Deleting a user shall delete their rules and alerts. No user data shall be sent to external services.

Acceptance criteria:
- A user can be created with a username and no email field.
- Deleting a user removes all rules and alerts belonging to that user.
- The database schema contains no email column for users.
- With network disabled, the system operates without external service calls.

### REQ-5.4 - Concurrency-safe database initialisation

Refines: UR-5

Every process that opens the shared SQLite database (web server, collector, evaluator) shall set a SQLite busy timeout on its connection before performing any schema creation or journal-mode change, and shall switch the database to WAL journal mode during initialisation. Schema creation and the WAL switch shall be retried on sqlite3.OperationalError lock errors (e.g. 'database is locked') with a bounded number of attempts and a short delay between attempts, so that concurrent first-time initialisation of the same database by several processes succeeds. A lock error shall not terminate a process.

Acceptance criteria:
- Each process sets a non-zero SQLite busy timeout on its connection before creating the schema or switching to WAL mode.
- Schema creation and the WAL switch are wrapped in a retry that catches sqlite3.OperationalError lock errors and retries a bounded number of times with a delay between attempts.
- Starting the web server, collector and evaluator simultaneously against a non-existent database file results in all three processes running, with no process exiting with 'sqlite3.OperationalError: database is locked'.
- Repeating the simultaneous cold start at least 20 times against a fresh database yields zero startup failures.
- After concurrent initialisation the schema exists exactly once and the journal mode is WAL.
- Initialisation is idempotent: a process starting against an already initialised database does not fail or duplicate schema objects.

### REQ-6.1 - Web frontend views

Refines: UR-6

The web server shall serve an HTML frontend that shows current weather and stock metrics with stale indicators, allows rule management, and displays alert history with delivery status. The frontend page shall refresh its data every frontend refresh interval, which is configurable via the environment variable FRONTEND_REFRESH_SECONDS with a default of 10 seconds.

Acceptance criteria:
- The frontend displays temperature and wind for 5 cities and price for 5 symbols.
- A stale metric is visibly marked as stale in the frontend.
- A user can create, update, and delete a rule through the frontend.
- The alert history shows alerts with pending or delivered status.
- The frontend refreshes its displayed data at the configured refresh interval (default 10 seconds) without a manual page reload.
- Setting FRONTEND_REFRESH_SECONDS to a short value (e.g. 1) causes the frontend to refresh at that shorter interval.

### REQ-6.2 - Username-based user context

Refines: UR-6

The frontend shall operate on a username entered by the user. There shall be no authentication, no password, no session token, and no external identity provider. Users shall be created and deleted by username.

Acceptance criteria:
- A user named alice can be created and used in the frontend.
- Rules created under alice are scoped to alice.
- Deleting alice removes alice's rules and alerts.
- No email, password, or login step is required to use the frontend.

### REQ-6.3 - HTTP server, JSON API and health endpoint

Refines: UR-6

The web server shall be implemented with Python's http.server from the standard library. It shall expose a JSON API for metrics, rules, users and alerts, serve the HTML frontend, and answer GET /health with HTTP 200 and a JSON body indicating the service is healthy.

Acceptance criteria:
- GET /health returns HTTP 200 with a JSON body.
- The JSON API returns metrics, rules and alerts as JSON documents.
- The HTML frontend is served by the same http.server process.
- The web server module imports only Python standard library modules.

### REQ-7.1 - Docker Compose deployment with three services

Refines: UR-7

The system shall provide Dockerfile definitions and a Docker Compose configuration with three services - web, collector and evaluator - that share one volume holding the SQLite database file. The deployment shall start with docker compose up.

Acceptance criteria:
- docker compose up builds and starts the web, collector and evaluator containers.
- The web frontend is reachable after startup.
- The collector collects measurements and the evaluator processes events after startup.
- All three containers use the same SQLite file on the shared volume.
- SQLite data persists across a container restart using the shared volume.
- Starting docker compose up against an empty volume does not cause any of the three containers to exit with a database-locked error.

### REQ-7.2 - Single-container mode via run.sh

Refines: UR-7

The system shall provide a run.sh script that starts the web server, the collector and the evaluator as three processes inside a single container. This single-container mode shall be the mode used by the automated verification.

Acceptance criteria:
- Running run.sh starts the web server, the collector and the evaluator processes.
- GET /health returns HTTP 200 while run.sh is running.
- Measurements are collected and alerts are produced in single-container mode.
- The automated verification suite runs against the single-container mode started by run.sh.
- Running run.sh against a fresh, empty database starts all three processes and the container keeps running; no process exits with 'sqlite3.OperationalError: database is locked'.

### REQ-8.1 - Standard-library-only implementation

Refines: UR-8

All components (collector, evaluator, web server, providers, persistence) shall be implemented using only the Python standard library. No third-party runtime packages shall be required to run the system.

Acceptance criteria:
- The project contains no third-party runtime dependency declarations (no requirements.txt entries beyond the standard library, no pip installs in the Dockerfiles).
- The system starts and passes the automated verification in an environment with no third-party Python packages installed.
- All imports in the application modules resolve to Python standard library modules or project modules.

### REQ-9.1 - Configurable intervals via environment variables

Refines: UR-9

The collection interval, the retry backoff delays and the frontend refresh interval shall be read from environment variables. COLLECTION_INTERVAL_SECONDS controls the collector polling interval and the provider emission interval (default 10 seconds). RETRY_BACKOFF_SECONDS controls the three retry delays as a comma-separated list of seconds (default 1,2,4). FRONTEND_REFRESH_SECONDS controls the frontend data refresh interval (default 10 seconds). When a variable is unset, empty, or invalid, the corresponding default shall be used. The values shall be passed to the processes in both docker-compose and single-container mode.

Acceptance criteria:
- With no environment variables set, the system uses 10 seconds for collection, 1/2/4 seconds for retry backoff, and 10 seconds for frontend refresh.
- Setting COLLECTION_INTERVAL_SECONDS=1 causes measurements to be collected and emitted approximately every second.
- Setting RETRY_BACKOFF_SECONDS=0.1,0.1,0.1 causes the three retry delays to be 0.1 seconds each.
- Setting FRONTEND_REFRESH_SECONDS=1 causes the frontend to refresh its data approximately every second.
- An unset, empty, or non-numeric value for any of the three variables falls back to its default without crashing the process.
- The environment variables are honoured in both docker-compose mode and single-container run.sh mode.

### REQ-10.1 - Reliable concurrent startup on a fresh database

Refines: UR-10

The web server, collector and evaluator shall be able to start concurrently against a non-existent or empty SQLite database file without any of them crashing. Each process shall configure a SQLite busy timeout before touching the schema, and schema creation and the switch to WAL journal mode shall be retried on lock errors until they succeed or a bounded retry budget is exhausted, in which case the process shall log the failure and retry on its next cycle rather than exiting.

Acceptance criteria:
- Starting all three processes at the same time against a fresh database file results in three running processes and a valid schema.
- No process terminates with 'sqlite3.OperationalError: database is locked' during concurrent startup.
- The busy timeout is set on the connection before schema creation and before the WAL switch.
- Lock errors during schema creation or the WAL switch are caught and retried rather than propagated.
- A process that exhausts its retry budget logs the error and continues running instead of exiting.
- After concurrent startup, exactly one set of schema objects exists and the journal mode is WAL.

## Non-functional requirements

- **NFR-1** [Performance]: An alert shall be visible in the frontend within 30 seconds after the triggering measurement was collected for 100% of test alerts.
- **NFR-2** [Performance]: Each simulated metric shall produce a new value at the configured collection interval (default 10 seconds) with a tolerance of ±1 second.
- **NFR-3** [Availability]: On provider failure, the collector shall perform the initial attempt plus up to 3 retries with configurable backoff delays (defaults 1, 2, and 4 seconds), and shall mark the metric stale within 10 seconds after the final failed attempt.
- **NFR-4** [Privacy/GDPR]: Measurements and processed events older than 24 hours and alerts older than 30 days shall be purged by the worker; after a purge cycle, a verification query shall return zero records older than the applicable retention threshold.
- **NFR-5** [Privacy/GDPR]: The system shall make zero external network calls, store only a username as user identity, and deleting a user shall leave zero rules and zero alerts for that user.
- **NFR-6** [Usability]: Every stale metric shall be visibly marked as stale in the frontend on page load and no later than the next frontend refresh (within the configured refresh interval, default 10 seconds) after its stale status changes.
- **NFR-7** [Maintainability]: The system shall have zero third-party runtime dependencies; every module shall import only Python standard library modules or project modules, and the system shall start in an environment with no third-party packages installed.
- **NFR-8** [Usability]: The HTML frontend shall refresh its displayed data at the configured refresh interval (default 10 seconds, ±1 second) without a manual page reload.
- **NFR-9** [Availability]: GET /health shall return HTTP 200 within 2 seconds whenever the web server process is running, in both docker-compose and single-container mode.
- **NFR-10** [Maintainability]: The collection interval, the retry backoff delays and the frontend refresh interval shall be read from environment variables (COLLECTION_INTERVAL_SECONDS, RETRY_BACKOFF_SECONDS, FRONTEND_REFRESH_SECONDS) with defaults of 10 seconds, 1/2/4 seconds and 10 seconds; with no variables set, the system shall behave exactly as with the defaults, and invalid values shall fall back to the defaults without crashing.
- **NFR-11** [Availability]: Concurrent cold start of the web server, collector and evaluator against a fresh SQLite database shall succeed in 100% of at least 20 repeated runs, with zero processes exiting due to 'sqlite3.OperationalError: database is locked' and with the database left in WAL journal mode.

## Clarification questions

- **Q1** [Scope] Which rule types must be expressible (e.g. threshold on a single metric, change over a time window, combination of weather and stock conditions), and which specific data sources/providers are in scope for weather and stock data?
  - Answer: Two rule types: (a) threshold above or below a value on one metric, e.g. temperature in Zurich below 0 or price of ABC above 120; (b) change of more than X percent within the last N minutes. Combined weather and stock conditions are out of scope. Data comes from built-in simulated providers (weather: temperature and wind for 5 cities; stocks: price for 5 symbols), producing a new value every 10 seconds as a random walk. Providers sit behind an adapter interface so a real API could be added later; this version makes no network calls.
- **Q2** [Error Handling] What must the system do when a data provider is unreachable, rate-limits the worker, or returns stale data (e.g. skip evaluation, alert the user, retry with backoff, mark data as stale)?
  - Answer: The simulated provider can fail on purpose (environment variable FAILURE_RATE). The collector retries 3 times with backoff (1, 2, 4 seconds). After that the metric is marked stale, rules on it are not evaluated, and the frontend shows it as stale. The system never alerts on stale data.
- **Q3** [Data Persistence] Which data must be persisted and for how long: user rules, collected weather/stock time series, triggered-alert history, and delivery status?
  - Answer: SQLite stores users, rules, measurements (24 hours, older ones are purged by the worker), the event queue (processed events kept 24 hours) and the alert history (30 days) with delivery status pending or delivered.
- **Q4** [Privacy] Which user data (e.g. email address, rule definitions, watchlists) may be sent to external services, and are there any data-residency or deletion requirements?
  - Answer: Nothing is sent to external services and there is no email. Users are identified by a username only. Deleting a user deletes their rules and alerts.
- **Q5** [NFR] What is the maximum acceptable delay between a rule condition becoming true in the source data and the alert being delivered to the user?
  - Answer: An alert must appear within 30 seconds after the triggering measurement was collected. One alert per rule and crossing; the rule fires again only after its condition was false in between.
- **Q6** [Scope] Which technology stack and runtime dependencies are allowed, and how are the components split and deployed?
  - Answer: Python standard library only, no third-party packages. Three components: a collector worker that writes measurement events into an event queue (SQLite table, at-least-once delivery, idempotent consumer), an evaluator worker that consumes events, evaluates rules and writes alerts, and a web server built on http.server exposing a JSON API, GET /health and an HTML frontend that refreshes every 10 seconds. Alerts are shown in the app only. No authentication; the user enters a username. Deployment is docker-compose with three services (web, collector, evaluator) sharing one volume for the SQLite file, plus a single-container mode where run.sh starts all three processes, used for the automated verification.

_Status: approved; ambiguous: False_
