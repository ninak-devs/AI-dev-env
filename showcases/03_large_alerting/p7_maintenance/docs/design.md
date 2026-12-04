# System Design and Architecture

## 1. Requirements summary

### User requirements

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

### System requirements

- **REQ-1.1 (Provider adapter interface and simulated providers)**: The system shall define a provider adapter interface. The built-in weather provider shall produce temperature and wind values for 5 configured cities; the built-in stock provider shall produce price values for 5 configured symbols. Each provider shall emit a new value every collection interval, which is configurable via the environment variable COLLECTION_INTERVAL_SECONDS with a default of 10 seconds, using a random walk. The built-in providers shall make no network calls and shall be implemented using only the Python standard library.
- **REQ-1.2 (Collector worker)**: A collector worker process shall poll the configured providers every collection interval (environment variable COLLECTION_INTERVAL_SECONDS, default 10 seconds), persist each measurement with metric identifier, value, collection timestamp, and stale flag, and write a measurement event into the SQLite event queue table. The collector shall run as its own process and shall not depend on the web server or the evaluator being up.
- **REQ-2.1 (Rule CRUD and supported rule types)**: Users shall be able to create, read, update, and delete rules. Supported rule types are: (a) threshold above or below a value on one metric; (b) percent change greater than X percent within the last N minutes. Combined weather-and-stock conditions shall be rejected.
- **REQ-2.2 (Rule validation)**: A rule must reference an existing metric. Threshold values must be numeric. Percent-change rules must have X greater than 0 and N as a positive integer number of minutes. Invalid rules shall be rejected with an error.
- **REQ-2.3 (Rule evaluation semantics)**: A threshold rule triggers on a transition from false to true between consecutive evaluations; the initial state is false. A percent-change rule compares the current value to the measurement at or before N minutes ago and triggers when the absolute percent change is greater than X and the previous evaluation was not triggered; if no baseline measurement exists, no trigger occurs. One alert is generated per rule per crossing, and the rule rearms only after its condition has been false.
- **REQ-3.1 (Event queue between components)**: The event queue shall be a table in the shared SQLite database. The collector shall insert measurement events into this table; the evaluator shall consume them with at-least-once delivery semantics and an idempotent consumer, so that redelivery of the same event does not produce duplicate alerts. The evaluator shall publish alert events when rules trigger. Processed events shall be retained for 24 hours.
- **REQ-3.2 (Alert generation and delivery status)**: When a rule triggers, the system shall create an alert containing the rule identifier, user identifier, metric, triggering value, timestamp, and delivery status pending. Alerts are shown in the application only; there is no email or other external delivery channel. The alert shall become delivered when it is available in the user's frontend alert history. No duplicate alert shall be created for the same rule crossing.
- **REQ-3.3 (Alert latency)**: An alert shall appear in the user's frontend alert history within 30 seconds after the triggering measurement was collected.
- **REQ-3.4 (Evaluator worker)**: An evaluator worker process shall consume measurement events from the SQLite event queue, evaluate all active rules against the referenced metric, write alerts for triggered rules, and mark consumed events as processed. The evaluator shall run as its own process, independent of the collector and the web server.
- **REQ-4.1 (Provider failure injection and retry)**: The simulated providers shall fail according to the FAILURE_RATE environment variable. On a failed fetch, the collector shall retry up to 3 times with backoff delays configurable via the environment variable RETRY_BACKOFF_SECONDS (default 1, 2, and 4 seconds). If all attempts fail, the metric shall be marked stale.
- **REQ-4.2 (Stale data handling)**: Rules referencing a stale metric shall not be evaluated. No alerts shall be generated from stale data. The frontend shall display a stale indicator for stale metrics. The stale flag shall be cleared on the next successful collection for that metric.
- **REQ-5.1 (SQLite persistence schema)**: A single SQLite database file shall store users, rules, measurements, the event queue, and alert history. Users shall have a unique username. Measurements shall include a stale flag. Alerts shall include delivery status pending or delivered. The database file shall live on a volume shared by the web, collector and evaluator processes. The database shall be switched to WAL journal mode during initialisation.
- **REQ-5.2 (Retention purge)**: The worker shall purge measurements older than 24 hours, processed events older than 24 hours, and alerts older than 30 days.
- **REQ-5.3 (User deletion cascade and privacy)**: Users shall be identified by username only; no email address shall be stored. Deleting a user shall delete their rules and alerts. No user data shall be sent to external services.
- **REQ-5.4 (Concurrency-safe database initialisation)**: Every process that opens the shared SQLite database (web server, collector, evaluator) shall set a SQLite busy timeout on its connection before performing any schema creation or journal-mode change, and shall switch the database to WAL journal mode during initialisation. Schema creation and the WAL switch shall be retried on sqlite3.OperationalError lock errors (e.g. 'database is locked') with a bounded number of attempts and a short delay between attempts, so that concurrent first-time initialisation of the same database by several processes succeeds. A lock error shall not terminate a process.
- **REQ-6.1 (Web frontend views)**: The web server shall serve an HTML frontend that shows current weather and stock metrics with stale indicators, allows rule management, and displays alert history with delivery status. The frontend page shall refresh its data every frontend refresh interval, which is configurable via the environment variable FRONTEND_REFRESH_SECONDS with a default of 10 seconds.
- **REQ-6.2 (Username-based user context)**: The frontend shall operate on a username entered by the user. There shall be no authentication, no password, no session token, and no external identity provider. Users shall be created and deleted by username.
- **REQ-6.3 (HTTP server, JSON API and health endpoint)**: The web server shall be implemented with Python's http.server from the standard library. It shall expose a JSON API for metrics, rules, users and alerts, serve the HTML frontend, and answer GET /health with HTTP 200 and a JSON body indicating the service is healthy.
- **REQ-7.1 (Docker Compose deployment with three services)**: The system shall provide Dockerfile definitions and a Docker Compose configuration with three services - web, collector and evaluator - that share one volume holding the SQLite database file. The deployment shall start with docker compose up.
- **REQ-7.2 (Single-container mode via run.sh)**: The system shall provide a run.sh script that starts the web server, the collector and the evaluator as three processes inside a single container. This single-container mode shall be the mode used by the automated verification.
- **REQ-8.1 (Standard-library-only implementation)**: All components (collector, evaluator, web server, providers, persistence) shall be implemented using only the Python standard library. No third-party runtime packages shall be required to run the system.
- **REQ-9.1 (Configurable intervals via environment variables)**: The collection interval, the retry backoff delays and the frontend refresh interval shall be read from environment variables. COLLECTION_INTERVAL_SECONDS controls the collector polling interval and the provider emission interval (default 10 seconds). RETRY_BACKOFF_SECONDS controls the three retry delays as a comma-separated list of seconds (default 1,2,4). FRONTEND_REFRESH_SECONDS controls the frontend data refresh interval (default 10 seconds). When a variable is unset, empty, or invalid, the corresponding default shall be used. The values shall be passed to the processes in both docker-compose and single-container mode.
- **REQ-10.1 (Reliable concurrent startup on a fresh database)**: The web server, collector and evaluator shall be able to start concurrently against a non-existent or empty SQLite database file without any of them crashing. Each process shall configure a SQLite busy timeout before touching the schema, and schema creation and the switch to WAL journal mode shall be retried on lock errors until they succeed or a bounded retry budget is exhausted, in which case the process shall log the failure and retry on its next cycle rather than exiting.

### Non-functional requirements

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

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | SQLite table as the event queue instead of a message broker | The event queue is a table in the shared SQLite database, modelled as the EventQueue class and the EventQueue component over the SqliteDatabase. The CollectorWorker enqueues measurement events; the EvaluatorWorker polls pending events, marks them Processed only after handling, and is idempotent per (rule, crossing) so redelivery cannot create a duplicate alert. The EvaluatorWorker also enqueues alert events when a rule triggers. | REQ-3.1 and REQ-5.1 require a queue between components and a single SQLite file shared by all three processes, and REQ-8.1 forbids third-party packages, which rules out a broker client library. At-least-once delivery plus an idempotent consumer satisfies the 'exactly one alert per crossing' acceptance criterion while keeping the deployment to one volume and zero extra services. |
| AD-2 | Data providers sit OUTSIDE the system boundary behind an adapter interface | ProviderAdapter is an interface inside the boundary; the simulated weather and stock providers are modelled as an external actor and are reached only through the adapter. The CollectorWorker depends on ProviderAdapter, never on a concrete provider. The built-in implementations make no network calls and are replaceable without touching rule evaluation. | REQ-1.1 requires a replaceable adapter and no outbound connections, and NFR-5 requires zero external network calls and username-only identity. Keeping the provider outside the boundary makes the future real-API swap a pure adapter change and guarantees that no user data (username, rules) can ever leave the system, because the adapter contract only passes a metric identifier and returns a value. |
| AD-3 | Three independent processes sharing one SQLite volume through a single Repository | WebServer, CollectorWorker and EvaluatorWorker are separate processes with no direct calls between them; they communicate only through the shared SQLite file, and all SQL access goes through the Repository class (plus EventQueue for the queue table) and _SqliteStore for connection and initialisation. docker-compose runs them as three services on one volume, and run.sh starts the same three processes inside one container for automated verification. | REQ-1.2, REQ-3.4 and REQ-7.1/7.2 require process independence (the collector must work while the evaluator is down) and a single-container verification mode. Decoupling through the database means a stopped evaluator only delays processing, never loses events, and the same code runs unchanged in both deployment modes. Funnelling SQL through one Repository keeps the schema knowledge in one place and makes the shared-file contract explicit. |
| AD-4 | Stale metrics are a first-class state and evaluation fails closed | Every metric carries a Fresh/Stale state, and every measurement records whether it was collected Fresh or Stale. After the initial fetch plus three backoff retries the CollectorWorker persists the measurement as Stale, sets the metric stale flag, the EvaluatorWorker skips all rules on a stale metric, and the frontend renders a stale indicator. The metric flag clears on the next successful collection. | REQ-4.1, REQ-4.2 and NFR-3/NFR-6 require retry with configurable backoff, suppression of alerts on stale data and a visible stale indicator. Failing closed (never alert on stale data) is the only safe reading of 'the system never alerts on stale data' and prevents false alerts from a frozen last value. |
| AD-5 | Standard-library-only runtime with environment-driven timing | All components use only the Python standard library (http.server for the WebServer, sqlite3 behind the Repository, threading/time for scheduling). COLLECTION_INTERVAL_SECONDS, RETRY_BACKOFF_SECONDS and FRONTEND_REFRESH_SECONDS are read once at startup by a ConfigLoader with defaults 10, 1/2/4 and 10, falling back to defaults on unset, empty or invalid values. | REQ-8.1 and NFR-7 forbid third-party runtime dependencies, and REQ-9.1/NFR-10 require configurable intervals so tests can run fast. Centralising parsing in one component keeps the 30-second alert latency budget (NFR-1) verifiable with short intervals in both docker-compose and run.sh modes without code changes. |
| AD-6 | Health endpoint served by the web process and used as the deployment probe | WebServer exposes GET /health, which performs a lightweight SQLite connectivity check through the Repository and returns HTTP 200 with a JSON body. The Operator uses it after docker compose up or run.sh to confirm the deployment, and the automated verification uses it as the readiness probe. | REQ-6.3 and NFR-9 require GET /health to answer 200 within 2 seconds whenever the web process runs, in both deployment modes. Making the check touch the shared database proves the volume is mounted and writable, which is the most common single-container and compose failure, while staying far inside the 2-second budget. |
| AD-7 | Concurrency-safe SQLite initialisation with busy timeout and bounded retry | _SqliteStore.connect() sets a non-zero SQLite busy timeout before any schema creation or WAL switch. initializeSchema() and enableWalMode() are wrapped in retryOnLock(operation), which catches sqlite3.OperationalError lock errors, waits a short delay and retries within a bounded budget; a process that exhausts the budget logs and continues on its next cycle instead of exiting. WebServer, CollectorWorker and EvaluatorWorker all initialise through _SqliteStore. | REQ-5.4, REQ-10.1 and NFR-11 require concurrent cold start on a fresh database to succeed without 'database is locked' exits. The busy timeout makes SQLite wait for short lock contention, and the bounded retry covers the race between schema creation and the WAL switch. Keeping the logic in _SqliteStore means all three processes and both deployment modes share one implementation, and the single-container run.sh no longer stops when one process loses the initialisation race. |

### Consistency audit

- Consistent: False
- Checks performed: 7
  - Rule 1 (Guards): compared rule validation, stale-metric suppression, retry exhaustion, missing percent-change baseline, false-to-true crossing, duplicate suppression while still true, and rearm across the Activity, State Machine and Sequence diagrams; all agree.
  - Rule 2 (Participants): every Sequence lifeline maps to a class or component (WebServer, SqliteDatabase, _SqliteStore, ConfigLoader, CollectorWorker, ProviderAdapter, EvaluatorWorker) or to an actor (User, Operator, Simulated Provider); every component is shown inside a deployment container artifact or the single-container artifact.
  - Rule 3 (Boundary and data protection): all runtime data paths are local HTTP or SQLite file I/O; the provider adapter passes only metric identifiers; no external service or PII path is shown, matching the zero-network and username-only privacy NFRs.
  - Rule 4 (State/Enum): State Machine display names Armed/Triggered, Fresh/Stale, Pending/Processed and Pending/Delivered match RuleState, MetricState, MeasurementState, EventStatus and AlertStatus word for word; Mermaid identifiers such as RuleArmed and EventPending are diagram IDs, not state names.
  - Rule 5 (Actors): User, Operator, Timer/Scheduler and Simulated Provider appear in Activity lanes and/or Sequence lifelines; the Timer appears as the Scheduler lane and the Provider appears as both an Activity lane and a Sequence actor.
  - Verified CR-1 propagation: busy timeout before schema/WAL and bounded retry on sqlite3.OperationalError lock are present in the Activity initialisation lane, Sequence startup interactions, Class _SqliteStore methods, Component _SqliteStore, Deployment startup note, and AD-7.
  - Checked unhappy paths at each decision point: invalid rule, provider failure with three backoff retries, stale metric, missing baseline, no crossing, still-true no-duplicate, rearm, unhealthy deployment, alert delivery, and concurrent database initialisation lock contention.

Issues:
- State 'AlertPending' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'EventPending' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'EventProcessed' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'MetricFresh' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'MetricStale' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'RuleArmed' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).
- State 'RuleTriggered' from the State Machine Diagram does not appear in the Class Diagram status enumeration (Rule 4).

Suggestions:
- The provider is modelled as an external actor even though the built-in implementation is simulated and makes no network calls; this is a deliberate boundary choice so a real API can be added later without changing rule evaluation.
- The deployment diagram groups components inside container artifacts rather than drawing every component as a separate artifact node; this is a readability trade-off while still showing every component as deployed.
- The evaluator poll interval is not separately configurable; the 30-second alert budget is met by the collection interval, evaluator cycle and frontend refresh under the stated defaults.
- Alert delivery is marked Delivered when the alert is returned in the user's alert history, matching the no-email requirement.
- The State Machine Diagram uses Mermaid aliases such as RuleArmed and EventPending to keep IDs unique while the displayed state names match the class enumerations exactly.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  User(["User"])
  Operator(["Operator"])
  Timer(["Scheduler\n<<timer>>"])
  Provider(["Simulated Weather/Stock Provider\n<<external system>>"])
  subgraph SystemBoundary["Weather & Stock Alerting Service"]
    UC1(["Manage Rules"])
    UC2(["Validate Rule"])
    UC3(["View Metrics"])
    UC4(["View Alert History"])
    UC5(["Collect Measurements"])
    UC6(["Retry Provider Fetch"])
    UC7(["Mark Metric Stale"])
    UC8(["Evaluate Rules"])
    UC9(["Check Metric Freshness"])
    UC10(["Generate Alert"])
    UC11(["Mark Alert Delivered"])
    UC12(["Purge Expired Records"])
    UC13(["Deploy Services"])
    UC14(["Check Health"])
    UC15(["Manage User Profile"])
    UC16(["Initialise Shared Database"])
    UC17(["Publish Alert Event"])
  end
  User --> UC1
  User --> UC3
  User --> UC4
  User --> UC15
  Operator --> UC13
  Operator --> UC14
  Timer --> UC5
  Timer --> UC8
  Timer --> UC12
  Provider --> UC5
  UC1 -.->|"<<include>>"| UC2
  UC6 -.->|"<<extend>>"| UC5
  UC7 -.->|"<<extend>>"| UC5
  UC8 -.->|"<<include>>"| UC9
  UC8 -.->|"<<include>>"| UC10
  UC10 -.->|"<<include>>"| UC17
  UC4 -.->|"<<include>>"| UC11
  UC5 -.->|"<<include>>"| UC16
  UC8 -.->|"<<include>>"| UC16
  UC14 -.->|"<<include>>"| UC16
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  subgraph LConfig["Configuration"]
    G0["Load COLLECTION_INTERVAL_SECONDS, RETRY_BACKOFF_SECONDS, FRONTEND_REFRESH_SECONDS"] --> G1{"Unset, empty or invalid?"}
    G1 -->|yes| G2["Use defaults 10s, 1/2/4s, 10s"]
    G1 -->|no| G3["Use configured values"]
    G2 --> G4["Config ready"]
    G3 --> G4
  end
  subgraph LInit["Database Initialisation"]
    I0["Open SQLite connection"] --> I1["Set busy timeout before schema/WAL"]
    I1 --> I2["Create schema (retry on lock error)"]
    I2 --> I3{"Lock error?"}
    I3 -->|yes| I4["Wait short delay and retry within budget"]
    I4 --> I2
    I3 -->|no| I5["Enable WAL journal mode (retry on lock error)"]
    I5 --> I6{"Lock error?"}
    I6 -->|yes| I7["Wait short delay and retry within budget"]
    I7 --> I5
    I6 -->|no| I8["Initialisation complete"]
  end
  subgraph LUser["User / Web Frontend"]
    A0(["Start"]) --> A1["Enter username"]
    A1 --> A2["Submit rule definition"]
    A2 --> A3{"Rule valid? metric exists, numeric value, X>0, N>0, single metric class"}
    A3 -->|no| A4["Show validation error"]
    A4 --> A2
    A3 -->|yes| A5["Persist rule with state Armed"]
    A5 --> A6["Frontend polls API every FRONTEND_REFRESH_SECONDS"]
    A6 --> A7{"New alert in history?"}
    A7 -->|yes| A8["Display alert and set status Delivered"]
    A7 -->|no| A9["Show metrics with stale indicators"]
    A8 --> A10(["End"])
    A9 --> A10
    A11["Read rules"] --> A12["Show rules"]
    A13["Update rule"] --> A14["Validate and persist updated rule"]
    A15["Delete rule"] --> A16["Remove rule"]
    A17["Delete user"] --> A18["Cascade delete user's rules and alerts"]
    A12 --> A10
    A14 --> A10
    A16 --> A10
    A18 --> A10
  end
  subgraph LOp["Operator"]
    O0(["Start"]) --> O1["docker compose up or run.sh"]
    O1 --> O2["GET /health"]
    O2 --> O3{"HTTP 200?"}
    O3 -->|yes| O4["Services healthy"]
    O3 -->|no| O5["Report unhealthy service"]
    O5 --> O2
    O4 --> O6(["End"])
  end
  subgraph LTimer["Scheduler (timer)"]
    T0["Collection tick every COLLECTION_INTERVAL_SECONDS"] --> B0
    T1["Evaluation tick"] --> C0
    T2["Purge tick"] --> B8
  end
  subgraph LProv["Simulated Provider (external)"]
    P0["Return value or provider error"] --> P1["Provider response"]
  end
  subgraph LCol["Collector Worker"]
    B0["Wait COLLECTION_INTERVAL_SECONDS"] --> B1["Fetch value via provider adapter"]
    B1 --> P0
    P1 --> B2{"Fetch succeeded?"}
    B2 -->|yes| B3["Persist measurement Fresh and clear metric stale flag"]
    B2 -->|no| B4{"Retry attempt <= 3?"}
    B4 -->|yes| B5["Sleep RETRY_BACKOFF_SECONDS for this attempt"]
    B5 --> B1
    B4 -->|no| B6["Persist measurement Stale and set metric stale flag"]
    B3 --> B7["Insert measurement event Pending into event queue"]
    B6 --> B7
    B7 --> B8["Purge measurements and events older than 24h, alerts older than 30d"]
    B8 --> B0
  end
  subgraph LEval["Evaluator Worker"]
    C0["Consume next Pending event with at-least-once delivery"] --> C1{"Metric stale?"}
    C1 -->|yes| C2["Skip evaluation and mark event Processed"]
    C1 -->|no| C3["Evaluate rules on the metric"]
    C3 --> C3b{"Percent-change rule without baseline measurement?"}
    C3b -->|yes| C5["Keep rule Armed and mark event Processed"]
    C3b -->|no| C4{"Condition false to true and rule Armed?"}
    C4 -->|yes| C6["Create alert Pending and set rule Triggered"]
    C4 -->|no| C4b{"Rule Triggered and condition now false?"}
    C4b -->|yes| C9["Rearm: set rule Armed"]
    C4b -->|no| C5
    C6 --> C6b["Insert alert event Pending into event queue"]
    C6b --> C7["Mark event Processed"]
    C9 --> C7
    C2 --> C8(["End"])
    C5 --> C8
    C7 --> C8
  end
  G4 --> B0
  G4 --> C0
  G4 --> A6
  O1 --> I0
  I8 --> B0
  I8 --> C0
  I8 --> A6
  B7 --> C0
  C6 --> A6
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class User {
    +String username
    +String createdAt
    +createRule()
    +deleteAccount()
  }
  class Rule {
    +int ruleId
    +String metricId
    +RuleType type
    +float threshold
    +float percentChange
    +int windowMinutes
    +RuleState state
    +validate()
    +evaluate(Measurement)
  }
  class Metric {
    +String metricId
    +String kind
    +String location
    +String unit
    +latestMeasurement()
  }
  class Measurement {
    +int measurementId
    +float value
    +String collectedAt
    +MeasurementState state
    +isStale()
  }
  class Event {
    +int eventId
    +String eventType
    +EventStatus status
    +String processedAt
    +markProcessed()
  }
  class Alert {
    +int alertId
    +float triggerValue
    +String triggeredAt
    +AlertStatus status
    +markDelivered()
  }
  class ProviderAdapter {
    <<interface>>
    +fetch(metricId) Measurement
    +metricIds()
  }
  class SimulatedWeatherProvider {
    +fetch(metricId) Measurement
    +metricIds()
  }
  class SimulatedStockProvider {
    +fetch(metricId) Measurement
    +metricIds()
  }
  class RuleEngine {
    +evaluate(Rule, Measurement) bool
    +hasBaseline(Rule) bool
    +rearm(Rule)
  }
  class CollectorWorker {
    +float collectionInterval
    +float[] retryBackoff
    +run()
    +collectOnce()
    +retryFetch(metricId)
    +markStale(metricId)
    +stop()
  }
  class EvaluatorWorker {
    +run()
    +consumeEvent(Event)
    +evaluateRules(Measurement)
    +rearmRules(Measurement)
    +stop()
  }
  class WebServer {
    +int port
    +serve()
    +handleRequest()
    +health()
    +renderFrontend()
    +shutdown()
  }
  class EventQueue {
    +enqueue(Event)
    +dequeuePending() Event
    +markProcessed(eventId)
    +purgeOlderThan(hours)
  }
  class Repository {
    +saveMeasurement(Measurement)
    +findMetric(metricId)
    +saveRule(Rule)
    +deleteUser(username)
    +saveAlert(Alert)
    +markAlertDelivered(alertId)
    +purgeExpired()
    +createUser(username)
    +deleteRule(ruleId)
    +getMeasurement(measurementId)
    +getRule(ruleId)
    +getUser(username)
    +latestMeasurement(metricId)
    +listAlerts(username)
    +listMetrics()
    +listRules(username)
    +listRulesForMetric(metricId)
    +listUsers()
    +markAlertsDelivered(username)
    +measurementAtOrBefore(metricId, isoTime)
    +updateRuleState(ruleId, state)
  }
  class Config {
    +float collectionInterval
    +float[] retryBackoff
    +float frontendRefresh
    +load()
  }
  class RuleState {
    <<enumeration>>
    Armed
    Triggered
  }
  class MeasurementState {
    <<enumeration>>
    Fresh
    Stale
  }
  class EventStatus {
    <<enumeration>>
    Pending
    Processed
  }
  class AlertStatus {
    <<enumeration>>
    Pending
    Delivered
  }
  class RuleType {
    <<enumeration>>
    Threshold
    PercentChange
  }
  class _RequestHandler {
    +protocol_version
    +server_version
    +log_message(fmt)
    +do_GET()
    +do_POST()
    +do_PUT()
    +do_DELETE()
  }
  class _SqliteStore {
    +String dbPath
    +connect()
  }
  class _ThreadingHTTPServer {
    +allow_reuse_address
    +app
    +daemon_threads
  }
  User "1" --> "0..*" Rule : owns
  User "1" --> "0..*" Alert : receives
  Rule "0..*" --> "1" Metric : references
  Rule "1" --> "0..*" Alert : generates
  Rule "1" --> "1" RuleState : has
  Rule "1" --> "1" RuleType : has
  Metric "1" --> "0..*" Measurement : has
  Measurement "1" --> "1" MeasurementState : has
  Measurement "1" --> "0..1" Event : produces
  Event "1" --> "1" EventStatus : has
  Event "1" --> "0..*" Alert : triggers
  Alert "1" --> "1" AlertStatus : has
  EventQueue "1" o-- "0..*" Event : holds
  ProviderAdapter <.. SimulatedWeatherProvider : implements
  ProviderAdapter <.. SimulatedStockProvider : implements
  CollectorWorker ..> ProviderAdapter : fetches through
  CollectorWorker ..> EventQueue : enqueues
  CollectorWorker ..> Repository : persists measurements
  EvaluatorWorker ..> EventQueue : consumes and publishes alert events
  EvaluatorWorker ..> RuleEngine : delegates evaluation
  EvaluatorWorker ..> Repository : writes alerts and rule state
  WebServer ..> Repository : reads and writes
  WebServer ..> Rule : validates
  Repository ..> EventQueue : manages
  Repository ..> Measurement : stores
  Repository ..> Alert : stores
  Repository ..> _SqliteStore : uses connection
  WebServer ..> _SqliteStore : initialises
  CollectorWorker ..> _SqliteStore : initialises
  EvaluatorWorker ..> _SqliteStore : initialises
  RuleEngine ..> Rule : evaluates
  RuleEngine ..> Measurement : reads
  Config ..> RuleEngine : configures
  Config ..> CollectorWorker : configures
  Config ..> EvaluatorWorker : configures
  Config ..> WebServer : configures
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
  %% entities: Rule, Metric, Measurement, Event, Alert
  state "Rule" as RuleLifecycle {
    state "Armed" as RuleArmed
    state "Triggered" as RuleTriggered
    [*] --> RuleArmed : rule created and validated
    RuleArmed --> RuleTriggered : condition false to true AND metric Fresh
    RuleTriggered --> RuleArmed : condition false again (rearm)
    RuleTriggered --> RuleTriggered : condition still true (no duplicate alert)
    RuleArmed --> RuleArmed : condition false (no trigger)
  }
  state "Metric" as MetricLifecycle {
    state "Fresh" as MetricFresh
    state "Stale" as MetricStale
    [*] --> MetricFresh : first successful collection
    MetricFresh --> MetricStale : provider failed after 3 retries
    MetricStale --> MetricFresh : next successful collection clears stale flag
  }
  state "Measurement" as MeasurementLifecycle {
    state "Fresh" as MeasurementFresh
    state "Stale" as MeasurementStale
    [*] --> MeasurementFresh : collected successfully
    [*] --> MeasurementStale : provider failed after 3 retries
  }
  state "Event" as EventLifecycle {
    state "Pending" as EventPending
    state "Processed" as EventProcessed
    [*] --> EventPending : inserted by collector or evaluator
    EventPending --> EventProcessed : consumer finished handling
    EventPending --> EventPending : redelivered (idempotent, no duplicate alert)
  }
  state "Alert" as AlertLifecycle {
    state "Pending" as AlertPending
    state "Delivered" as AlertDelivered
    [*] --> AlertPending : rule triggered
    AlertPending --> AlertDelivered : shown in user's alert history
  }
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  actor User
  actor Operator
  actor Provider as Simulated Provider
  participant Web as WebServer
  participant DB as SqliteDatabase
  participant Store as _SqliteStore
  participant Cfg as ConfigLoader
  participant Col as CollectorWorker
  participant PA as ProviderAdapter
  participant Eval as EvaluatorWorker

  Note over Web,Store: Startup: busy timeout before schema/WAL; retry on lock
  Web->>Cfg: load()
  Cfg-->>Web: intervals
  Web->>Store: connect()
  Store->>DB: open connection
  Store->>DB: set busy_timeout
  loop retry on sqlite3.OperationalError lock
    Store->>DB: initializeSchema()
  end
  loop retry on sqlite3.OperationalError lock
    Store->>DB: enableWalMode()
  end
  Col->>Cfg: load()
  Cfg-->>Col: intervals
  Col->>Store: connect(); set busy_timeout; initializeSchema(); enableWalMode()
  Eval->>Cfg: load()
  Cfg-->>Eval: intervals
  Eval->>Store: connect(); set busy_timeout; initializeSchema(); enableWalMode()

  Operator->>Web: GET /health
  Web->>DB: SELECT 1 (connectivity check)
  DB-->>Web: ok
  Web-->>Operator: 200 {"status":"healthy"}

  User->>Web: POST /api/users (username)
  Web->>DB: INSERT user
  Web-->>User: 201 user created

  User->>Web: POST /api/rules (username, metricId, type, threshold, percentChange, windowMinutes)
  Web->>DB: SELECT metric by metricId
  DB-->>Web: metric or empty
  Web->>Web: validate rule (metric exists, numeric, X>0, N>0, single metric class)
  alt rule invalid
    Web-->>User: 400 validation error
  else rule valid
    Web->>DB: INSERT rule (state=Armed)
    Web-->>User: 201 rule created
  end

  User->>Web: GET /api/rules?username=alice
  Web->>DB: SELECT rules for user
  DB-->>Web: rules
  Web-->>User: 200 rules

  User->>Web: PUT /api/rules/{ruleId}
  Web->>DB: UPDATE rule after validation
  Web-->>User: 200 rule updated

  User->>Web: DELETE /api/rules/{ruleId}
  Web->>DB: DELETE rule
  Web-->>User: 204 no content

  User->>Web: GET /api/metrics
  Web->>DB: SELECT metrics with stale state
  DB-->>Web: metrics
  Web-->>User: 200 metrics

  User->>Web: DELETE /api/users/alice
  Web->>DB: DELETE rules, alerts and user for alice
  DB-->>Web: rows deleted
  Web-->>User: 204 no content

  loop every COLLECTION_INTERVAL_SECONDS
    Col->>PA: fetch(metricId)
    PA->>Provider: fetch(metricId)
    alt fetch fails
      Provider-->>PA: provider error
      PA-->>Col: provider error
      loop up to 3 retries with RETRY_BACKOFF_SECONDS
        Col->>PA: fetch(metricId) retry
        PA->>Provider: fetch(metricId) retry
      end
      Col->>DB: INSERT measurement (state=Stale), set metric stale flag
    else fetch succeeds
      Provider-->>PA: value
      PA-->>Col: value
      Col->>DB: INSERT measurement (state=Fresh), clear metric stale flag
    end
    Col->>DB: INSERT event (status=Pending)
  end

  loop evaluator cycle
    Eval->>DB: SELECT events WHERE status=Pending
    DB-->>Eval: event with measurement
    alt metric is Stale
      Eval->>DB: UPDATE event status=Processed (evaluation skipped)
    else metric is Fresh
      Eval->>Eval: evaluate rules (threshold or percent-change with baseline)
      alt condition false to true and rule Armed
        Eval->>DB: INSERT alert (status=Pending)
        Eval->>DB: INSERT alert event (status=Pending)
        Eval->>DB: UPDATE rule state=Triggered
      else rule Triggered and condition now false
        Eval->>DB: UPDATE rule state=Armed (rearm)
      else no crossing or no baseline
        Eval->>Eval: keep rule state unchanged
      end
      Eval->>DB: UPDATE event status=Processed
    end
  end

  loop every FRONTEND_REFRESH_SECONDS
    User->>Web: GET /api/alerts?username=alice
    Web->>DB: SELECT alerts for user
    DB-->>Web: alerts with status
    Web->>DB: UPDATE alert status=Delivered
    Web-->>User: alerts with delivery status
  end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  subgraph WebTier["Web Tier (web process)"]
    Web["<<component>>\nWebServer"]
    UI["<<component>>\nFrontendUi"]
    API["<<component>>\nJsonApi"]
    Health["<<component>>\nHealthEndpoint"]
    RuleSvc["<<component>>\nRuleService"]
    AlertSvc["<<component>>\nAlertService"]
  end
  subgraph WorkerTier["Worker Tier (collector and evaluator processes)"]
    Col["<<component>>\nCollectorWorker"]
    Eval["<<component>>\nEvaluatorWorker"]
    Engine["<<component>>\nRuleEngine"]
    Purge["<<component>>\nRetentionPurger"]
    Cfg["<<component>>\nConfigLoader"]
  end
  subgraph AdapterTier["Provider Adapter Layer"]
    PA["<<component>>\nProviderAdapter"]
    WP["<<component>>\nSimulatedWeatherProvider"]
    SP["<<component>>\nSimulatedStockProvider"]
  end
  subgraph DataTier["Persistence Layer"]
    Repo["<<component>>\nRepository"]
    Q["<<component>>\nEventQueue"]
    Store["<<component>>\n_SqliteStore"]
    DB[("<<component>>\nSqliteDatabase")]
  end
  UI -.->|"<<use>>"| API
  API -.->|"<<use>>"| RuleSvc
  API -.->|"<<use>>"| AlertSvc
  Health -.->|"<<use>>"| Repo
  RuleSvc -.->|"<<use>>"| Repo
  AlertSvc -.->|"<<use>>"| Repo
  Col -.->|"<<use>>"| PA
  PA -.->|"<<use>>"| WP
  PA -.->|"<<use>>"| SP
  Col -.->|"<<use>>"| Repo
  Col -.->|"<<use>>"| Q
  Col -.->|"<<use>>"| Purge
  Eval -.->|"<<use>>"| Engine
  Eval -.->|"<<use>>"| Q
  Eval -.->|"<<use>>"| Repo
  Engine -.->|"<<use>>"| Repo
  Purge -.->|"<<use>>"| Repo
  Cfg -.->|"<<use>>"| Col
  Cfg -.->|"<<use>>"| Eval
  Cfg -.->|"<<use>>"| Web
  Web -.->|"<<use>>"| Store
  Col -.->|"<<use>>"| Store
  Eval -.->|"<<use>>"| Store
  Repo -.->|"<<use>>"| Store
  Q -.->|"<<use>>"| Store
  Store -.->|"<<use>>"| DB
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  Browser["<<device>>\nUser Browser"]
  Operator["<<device>>\nOperator Workstation"]
  subgraph Host["<<device>>\nDocker Host"]
    subgraph Compose["<<executionEnvironment>>\ndocker-compose project"]
      subgraph WebC["<<artifact>>\nweb container\nweb_server.py"]
        WebComp["<<component>>\nWebServer, FrontendUi, JsonApi, HealthEndpoint, RuleService, AlertService, Repository, EventQueue, _SqliteStore, SqliteDatabase"]
      end
      subgraph ColC["<<artifact>>\ncollector container\ncollector.py"]
        ColComp["<<component>>\nCollectorWorker, ProviderAdapter, SimulatedWeatherProvider, SimulatedStockProvider, RetentionPurger, ConfigLoader, Repository, EventQueue, _SqliteStore, SqliteDatabase"]
      end
      subgraph EvalC["<<artifact>>\nevaluator container\nevaluator.py"]
        EvalComp["<<component>>\nEvaluatorWorker, RuleEngine, ConfigLoader, Repository, EventQueue, _SqliteStore, SqliteDatabase"]
      end
    end
    subgraph Single["<<executionEnvironment>>\nsingle-container mode"]
      Proc["<<artifact>>\nrun.sh starting web, collector and evaluator processes"]
      ProcComp["<<component>>\nall web, collector and evaluator components"]
    end
    Vol[("<<artifact>>\nshared volume: alerts.db (SQLite)")]
    InitNote["<<artifact>>\nstartup init: busy_timeout + retry schema/WAL on lock"]
  end
  Browser -->|"HTTP: HTML page and JSON API (username, rules, metrics, alerts)"| WebC
  Browser -->|"HTTP: HTML page and JSON API (single-container mode)"| Proc
  Operator -->|"HTTP: GET /health"| WebC
  Operator -->|"HTTP: GET /health (single-container mode)"| Proc
  WebC -->|"SQLite file I/O: users, rules, alerts, metrics"| Vol
  ColC -->|"SQLite file I/O: measurements, events, purge deletes"| Vol
  EvalC -->|"SQLite file I/O: events, rules, alerts"| Vol
  Proc -->|"SQLite file I/O: all tables in one process group"| Vol
  WebComp -.->|"startup init"| InitNote
  ColComp -.->|"startup init"| InitNote
  EvalComp -.->|"startup init"| InitNote
  ProcComp -.->|"startup init"| InitNote
  InitNote -.->|"guards"| Vol
```

---

_Design status: approved_
