# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: Users can define alert rules over weather and stock metrics using above/below thresholds, latest or 5-60 minute averages, and at most two conditions combined with AND.
- UR-2: The system continuously collects weather and stock data from provider adapters and evaluates active rules against new measurements.
- UR-3: Users receive alerts in the web frontend within 30 seconds of data collection, with one alert per false-to-true crossing.
- UR-4: Users can view current metrics, stale-data badges, and alert history in the web frontend.
- UR-5: Measurements, rules, and alert history persist across restarts with 48-hour, until-deletion, and 30-day retention respectively.
- UR-6: The service is deployable with Docker Compose as three services - collector worker, evaluator worker and web server - sharing one persistent SQLite volume that also holds the event queue table.
- UR-7: Provider failures are handled by retries, stale marking, alert suppression, and visible delayed-data badges.
- UR-8: The service is implemented using only the Python standard library, and all timing intervals are configurable through environment variables so the automated tests can run fast.
- UR-9: Users can pause an existing rule and resume it later; a paused rule keeps all its settings, remains visible in the rule list marked as paused, is not evaluated and never fires until it is resumed.

### System requirements

- **REQ-1.1 (Provider adapter and simulated data sources)**: The system shall define a provider adapter interface for weather and market data. The first release shall include a built-in simulated weather provider producing temperature and wind for Zurich, Berlin and London, and a built-in simulated market provider producing prices for five configured stock symbols. The first release shall make no outbound network calls to external data providers. The adapter interface shall allow a real API implementation to be plugged in later without changes to the collector or rule evaluator.
- **REQ-1.2 (Background collector worker)**: The system shall run a background collector worker that periodically collects measurements from the configured providers at an interval configured through an environment variable, persists each measurement in SQLite with metric identity, value, source timestamp, collection timestamp and stale flag, and publishes a measurement event to the event queue.
- **REQ-1.3 (Event queue implemented as a SQLite table)**: The system shall implement the event queue as a table in the shared SQLite database instead of an external message broker. The collector worker shall insert measurement events into the queue table. The evaluator worker shall poll the queue table at a configurable interval, consume unconsumed measurement events and mark them as consumed so each event is processed exactly once. Triggered alerts shall be inserted as alert events into the same queue table for the web server to deliver to the web frontend.
- **REQ-1.4 (Environment-configurable intervals)**: All timing parameters of the system - collector collection interval, evaluator queue poll interval, provider retry backoff and retention purge interval - shall be configurable through environment variables read at service start. The values shall accept sub-second granularity so that automated tests can run with short intervals.
- **REQ-1.5 (Python standard library only implementation)**: The collector worker, evaluator worker and web server shall be implemented in Python using only the standard library. No third-party runtime dependencies shall be required: the web server shall be built on http.server, SQLite access shall use the sqlite3 module, and the Docker images shall install no external Python packages.
- **REQ-2.1 (Rule definition model)**: A rule shall contain one or two conditions combined only with AND. Each condition shall specify a metric, an operator of above or below, a numeric threshold, and an aggregation of either latest value or average over a window of 5 to 60 minutes inclusive. The system shall reject rules with OR, more than two conditions, operators other than above/below, or average windows outside 5-60 minutes.
- **REQ-2.2 (Rule evaluation and crossing semantics)**: The evaluator worker shall evaluate active rules on each new measurement for the referenced metric. For latest aggregation it shall use the current value; for average aggregation it shall compute the mean over the configured 5-60 minute window. A condition is true when the value is above or below its threshold as configured. A rule is true when all its conditions are true under AND. An alert shall fire only on the transition of the rule from false to true, and shall not fire again until the rule has become false again. Rules whose status is paused shall be excluded from evaluation entirely.
- **REQ-2.3 (Alert delivery within 30 seconds)**: When a rule triggers, the system shall deliver an alert event to the web frontend and make the alert visible no later than 30 seconds after the measurement collection timestamp. The alert shall include rule identifier, metric, observed value, threshold and timestamp.
- **REQ-2.4 (Pause and resume rule status)**: A rule shall have a status of either active or paused. The system shall provide pause and resume operations for an existing rule that change only the status and preserve all other rule settings (conditions, thresholds, aggregation windows, metric references). A paused rule shall remain stored and visible in the rule list marked as paused, shall be excluded from rule evaluation, and shall never fire an alert until it is resumed. Resuming a rule shall set its status back to active and re-enable evaluation on subsequent measurements; the stored crossing state shall be reset so that the rule can fire again on the next false-to-true transition. Pausing and resuming shall be idempotent with respect to the resulting status.
- **REQ-2.5 (Rule repository support for pause and resume)**: The rule repository shall expose findById to load a single rule including its status, findVisible to list all rules that remain visible to the user regardless of status (active and paused), and updateStatus to change a rule's status between active and paused. The pause and resume endpoints of the web server shall use these repository operations, and findVisible shall be the source for the rule list shown in the web frontend.
- **REQ-3.1 (Measurement retention and restart persistence)**: The system shall store measurements in SQLite and retain them for 48 hours. Measurements older than 48 hours shall be purged by a purge cycle running at a configurable interval. Measurements within the retention period shall survive a service restart.
- **REQ-3.2 (Rule persistence until deletion)**: The system shall store rules in SQLite. Rules shall persist across restarts and shall be removed only when the user deletes them. No automatic rule expiry shall occur. The rule status (active or paused) shall be persisted together with the rule.
- **REQ-3.3 (Alert history retention and visibility)**: The system shall store triggered alerts in SQLite, retain them for 30 days, purge alerts older than 30 days, and display alert history in the web frontend. Alerts within the retention period shall survive a service restart.
- **REQ-3.4 (SQLite persistence on shared Docker volume)**: The Docker Compose deployment shall mount one named persistent Docker volume at the SQLite database path in all three services (collector worker, evaluator worker, web server) so that the database file, including the event queue table, survives container recreation.
- **REQ-4.1 (Provider failure retry and stale marking)**: When a provider is unreachable, rate-limited or returns stale data, the collector shall retry three times with a short, environment-configurable backoff. If all retries fail, the system shall mark the affected metric as stale, suppress alerts for that metric, and show a 'data delayed' badge for that metric in the web frontend.
- **REQ-4.2 (Stale recovery)**: When a subsequent collection for a stale metric succeeds, the system shall clear the stale flag, remove the 'data delayed' badge, and resume rule evaluation and alerting for that metric.
- **REQ-5.1 (Web frontend served by the standard-library web server)**: The web frontend shall be served by a web server built on the Python standard library http.server module. It shall allow users to create, edit and delete rules, pause and resume rules, view current weather and stock metrics with stale-data badges, and view alert history. The rule list shall show every rule with its status, marking paused rules as paused.
- **REQ-5.2 (Docker Compose deployment with three services)**: The system shall provide a Docker Compose deployment with exactly three services - collector worker, evaluator worker and web server - that share one persistent Docker volume containing the SQLite database with the event queue table. The deployment shall be startable with a single Docker Compose command.

### Non-functional requirements

- **NFR-1** [Performance]: An alert is visible in the web frontend no later than 30 seconds after the measurement collection timestamp.
- **NFR-2** [Availability]: After a container restart, persisted measurements within 48 hours, all rules (including their active or paused status), and alerts within 30 days are available to the application without data loss.
- **NFR-3** [Security]: The first release makes zero outbound network calls to external weather or market data providers; only built-in simulated providers are used.
- **NFR-4** [Privacy/GDPR]: Measurements older than 48 hours and alerts older than 30 days are purged; rules are retained until the user deletes them.
- **NFR-5** [Usability]: For every metric marked stale, the web frontend displays a 'data delayed' badge; when the stale flag is false, the badge is absent.
- **NFR-6** [Availability]: On provider failure, the collector performs exactly three retry attempts with non-zero, environment-configurable backoff before marking the metric stale.
- **NFR-7** [Security]: The application has no third-party runtime dependencies: it runs on the Python standard library only, and the Docker images install no external Python packages.
- **NFR-8** [Performance]: All timing parameters (collection interval, evaluator poll interval, retry backoff, purge interval) are configurable via environment variables and accept sub-second values, so the automated test suite completes within a few minutes.
- **NFR-9** [Usability]: Every rule in the web frontend rule list displays its status; paused rules are visibly marked as paused and remain in the list until deleted.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Event queue as the EventQueue class over a SQLite table instead of an external broker | The event queue is the EventQueue class backed by a table in the shared SQLite database. The CollectorWorker inserts measurement events, the EvaluatorWorker polls and marks them consumed, and triggered alerts are inserted as alert events that the AlertWebServer polls, delivers and then marks consumed. No external message broker or third-party queue library is used. | REQ-1.3 and NFR-7 forbid third-party runtime dependencies and require the standard library only, so a broker client library is not available. REQ-3.4 already mandates one named Docker volume mounted in all three services, which makes the SQLite file the only shared medium that survives container recreation (NFR-2). The consumed flag gives exactly-once processing without a broker, and the poll interval is environment-configurable (REQ-1.4) so the 30-second delivery budget of NFR-1 is met by choosing a sub-second poll interval. |
| AD-2 | Data providers sit outside the system boundary behind an adapter port | Weather and market providers are modelled as external actors outside the system boundary. Inside the boundary only the ProviderAdapter interface and its two simulated implementations exist. The CollectorWorker depends on the port, never on a concrete provider, and each provider is collected and failure-handled independently. | NFR-3 and REQ-1.1 require zero outbound network calls in the first release while keeping a real API pluggable later. Treating providers as external actors keeps the trust and failure boundary explicit: everything crossing it can fail, be rate-limited or return stale data, which is exactly the condition that triggers the retry, stale-marking and alert-suppression path of REQ-4.1. Because the simulated implementations live in-process, no network egress exists today, and swapping in a real adapter later changes only the adapter, not the collector or evaluator (REQ-1.1 acceptance criterion 4). Handling each provider separately is required because REQ-4.1/REQ-4.2 speak of the affected metric: one provider's outage must not stop the other provider's measurements. |
| AD-3 | Three stateless services sharing one persistent SQLite volume | Docker Compose runs exactly three services - collector worker, evaluator worker and web server - each mounting the same named volume at the SQLite database path. No service keeps authoritative state in memory; every service reads and writes state only through its repository or EventQueue class. | REQ-5.2 and UR-6 fix the service count at three and require a single shared volume. Keeping the workers stateless means a container restart loses nothing (NFR-2): measurements within 48 hours, all rules and alerts within 30 days are re-read from the volume. It also isolates failure domains - a crashing web server does not stop collection, and a provider outage in the collector does not block alert delivery. |
| AD-4 | Stale gate on the Metric in front of rule evaluation, with staleFlag copied onto Measurement after the Fresh transition | Staleness is a lifecycle of the Metric (StaleStatus Fresh/Stale), persisted per metric and checked by the EvaluatorWorker before any rule is evaluated. On a successful collection the CollectorWorker first moves the Metric to Fresh (clearing stale) and only then saves the measurements, copying the now-Fresh StaleStatus into Measurement.staleFlag, which satisfies REQ-1.2's stale-flag clause. A Stale metric produces no alerts, and the AlertWebServer renders a 'data delayed' badge for every Stale metric. A successful collection resumes evaluation. | REQ-4.1 and REQ-4.2 require suppression on stale data and recovery afterwards, and NFR-5 requires the badge to be present exactly when the flag is set. Modelling the gate on the Metric keeps the badge, the evaluator gate and the state machine in agreement: a measurement event already sitting in the queue cannot resurrect a stale feed, because the gate reads the metric's current state. Fixing the order - mark Fresh, then save - makes the Activity and Sequence views tell the same story and guarantees that the first measurement after recovery carries staleFlag Fresh, so it is evaluated and can alert, as REQ-4.2 demands. The Measurement.staleFlag is a historical copy for REQ-1.2 and does not drive the gate, so the two representations cannot disagree about whether alerting is allowed. |
| AD-5 | All timing driven by environment variables with sub-second granularity | Collection interval, evaluator poll interval, provider retry backoff, retention purge interval and web alert poll interval are read from environment variables at service start and accept fractional seconds. Defaults are 1 s for evaluator poll and web alert poll, 10 s for collection, 1 s for retry backoff and 60 s for purge, all overridable. The Scheduler class holds these intervals and ticks the CollectorWorker, EvaluatorWorker, purge cycle and alert delivery; no timing constant is hard-coded in the services. | REQ-1.4 and NFR-8 require configurable sub-second intervals so the automated test suite finishes in minutes instead of waiting for production-length periods. The same mechanism serves the latency budget of NFR-1: production sets a short poll interval to keep alerts within 30 seconds of the collection timestamp, while tests set milliseconds. Because the values are read at start, changing them needs no code change and no rebuild. |
| AD-6 | Active service classes modelled alongside data classes; staleness is a Metric lifecycle with a copied Measurement flag | The class diagram contains the working classes CollectorWorker, EvaluatorWorker, EventQueue, RuleRepository, MeasurementRepository, AlertRepository, AlertWebServer and Scheduler in addition to the data classes. Staleness is modelled as the Metric lifecycle Fresh/Stale (StaleStatus); Measurement carries a staleFlag copied from the Metric at save time for REQ-1.2 and only a retention lifecycle Stored/Purged (MeasurementStatus). | REQ-1.2, REQ-1.3, REQ-4.1, REQ-4.2 and REQ-5.1 assign behaviour to concrete workers, a queue and a web server, so a data-only class diagram could not show who publishes, consumes or serves. Staleness is a property of the metric's current feed, not of an individual historical measurement: the badge (NFR-5) and the evaluator gate (AD-4) both read the metric's current state, and a per-measurement flag would let an already-queued stale measurement still be evaluated. The Measurement.staleFlag is therefore a historical copy for REQ-1.2, not the alerting gate, so the state machine, the StaleStatus enumeration and the evaluator guard agree word for word. |
| AD-7 | Persisted Rule.lastResult closes the false-to-true crossing guard | Rule has a persisted boolean lastResult. The EvaluatorWorker writes it after every evaluation: false when the AND conditions are not all true, true when they are. An alert is inserted only when the current evaluation is true and the stored lastResult was false; the stored value is then set to true. Because lastResult lives in SQLite with the rule, the crossing guard survives an evaluator restart. Resuming a paused rule resets lastResult to false so the next false-to-true transition fires again. | REQ-2.2 requires one alert per false-to-true crossing and no repeat while the rule stays true, and NFR-2 requires rules to survive restarts. Without a persisted previous result the evaluator cannot distinguish a first true evaluation from a repeated one, and a restart would re-fire alerts. Storing lastResult on Rule keeps the Activity guard (Rule.lastResult == false?), the Sequence crossing alt and the class model aligned. REQ-2.4 requires a resumed rule to fire on the next false-to-true transition, so resume must clear the stored crossing state; otherwise a rule that was true when paused would remain true and never alert again. |
| AD-8 | Retention purge is a Scheduler-driven repository operation | The Scheduler runs a purge cycle at the environment-configured purge interval and calls MeasurementRepository.purgeOlderThan(48 hours) and AlertRepository.purgeOlderThan(30 days). The Activity diagram has a dedicated purge lane and the Sequence diagram has a purge loop; no separate purge service is deployed. The purge applies to alerts regardless of delivery status, so an undelivered alert older than 30 days is purged as well. | REQ-3.1, REQ-3.3 and REQ-1.4 require 48-hour measurement retention, 30-day alert retention and a configurable purge interval. Driving the purge from the existing Scheduler keeps the three-service deployment of REQ-5.2 unchanged and gives UC11 a behavioural path in both the Activity and Sequence views. Allowing Pending -> Purged keeps the state machine consistent with the status-independent purge of REQ-3.3. Queue events are not purged because no requirement defines a queue-event retention period. |
| AD-9 | Queue events are marked consumed only after the consumer finished its work | The EvaluatorWorker marks a measurement event consumed after it has evaluated the metric (or deliberately skipped it because the metric is stale). The AlertWebServer marks an alert event consumed only after AlertRepository.markDelivered has recorded the delivery. Both consumers therefore use the same Pending -> Consumed transition of QueueEventStatus, and the state machine names both consumers. | REQ-1.3 requires each event to be processed exactly once. Marking consumed before the work would lose an event if the consumer crashed mid-processing; marking it afterwards means a crash causes a retry rather than a loss, which is the safer failure mode for a 30-second alert budget (NFR-1). Naming both consumers in the single Pending -> Consumed transition keeps the State Machine, the Activity lanes and the Sequence loops in agreement instead of leaving alert events stuck in Pending. |
| AD-10 | Paused rule status with repository-level pause/resume and lastResult reset | RuleStatus gains Paused alongside Active and Deleted. RuleRepository exposes findById, findVisible and updateStatus; the web server pause and resume endpoints load the rule with findById, change only status via updateStatus, and on resume also reset Rule.lastResult to false. findVisible feeds the rule list so paused rules stay visible and marked; findActive excludes Paused so the evaluator never evaluates them. | REQ-2.4, REQ-2.5, UR-9 and NFR-9 require paused rules to keep all settings, remain visible in the list marked as paused, be excluded from evaluation and never fire until resumed, and require the status to survive restart. Keeping the change at repository level means the pause/resume endpoints do not touch conditions, thresholds or windows, so settings are preserved by construction. Resetting lastResult on resume is required so the next false-to-true transition fires again (REQ-2.4 acceptance criterion 5); without it a rule that was true when paused would stay true and never re-alert. Using findVisible for the list and findActive for evaluation keeps the UI and the evaluator from disagreeing about paused rules. |

### Consistency audit

- Consistent: False
- Checks performed: 9
  - Rule 1 guards: compared the retry guard (attempts < 3 with configured backoff), stale gate, Rule.lastResult false-to-true crossing, rule validation, delete-without-validation, pause/resume exclusion from evaluation, alert delivery/consumption order, and purge guards across Activity, State Machine and Sequence; they agree.
  - Rule 2 participants: checked every Sequence lifeline (User, AlertWebServer, Scheduler, CollectorWorker, SimulatedWeatherProvider, SimulatedMarketProvider, EventQueue, EvaluatorWorker, RuleRepository, MeasurementRepository, AlertRepository) against the class/component diagrams; all exist as classes or components, and the three services plus the shared SQLite volume are deployed.
  - Rule 3 data paths: verified no outbound provider calls, simulated adapters inside the collector, all shared state through the SQLite volume, retention purges for measurements/alerts, and no-PII labelling on collector data paths.
  - Rule 4 state/enum: matched State Machine states word-for-word with enumerations: Rule Active/Paused/Deleted, Metric Fresh/Stale, Measurement Stored/Purged, Alert Pending/Delivered/Purged, QueueEvent Pending/Consumed; all lifecycle-owning domain entities are modelled.
  - Rule 5 actors: confirmed User, Scheduler, Simulated Weather Provider and Simulated Market Provider appear as use-case actors and as Activity lanes or Sequence lifelines.
  - Checked CR-1 propagation: Pause Rule and Resume Rule use cases, pause/resume Activity paths, RuleStatus.Paused, RuleRepository.findById/findVisible/updateStatus, State Machine Active<->Paused transitions, Sequence pause/resume calls, and AD-10 all agree.
  - Checked REQ-2.4 and REQ-2.5 acceptance criteria: paused rules keep settings, remain visible via findVisible, are excluded via findActive, never fire until resumed, resume resets lastResult, and status persists in SQLite.
  - Checked unhappy paths for each decision point: provider failure/retry/stale, stale skip, invalid rule, no crossing, no pending event, service stopped, delete path, and pause/resume idempotency.
  - Deterministic structural checks re-run after the class diagram was aligned to the implementation names.

Issues:
- Entity 'Stale' has a lifecycle (status enumeration or start/end dates) but is not modelled in the State Machine Diagram. Add its states, or declare the intended scope with a '%% entities: ...' line in the state machine.

Suggestions:
- Make the retry counter increment explicit in the Activity and Sequence diagrams so 'exactly three retries' is unambiguous.
- Align component names ProviderPort/SimulatedWeatherProviderAdapter/SimulatedMarketProviderAdapter with the class names ProviderAdapter/SimulatedWeatherProvider/SimulatedMarketProvider for traceability.
- Show the Scheduler tick for the alert-delivery poll in the Sequence diagram to match Scheduler.webAlertPollInterval and AD-5.
- Consider showing the browser polling GET /alerts in the alert-delivery loop, or a W->U notification, to make UC6 Receive Alert Notification explicit.
- Consider purging consumed queue events to bound queue-table growth; no requirement currently defines queue-event retention.
- Enable SQLite WAL mode and a busy timeout in SQLiteAdapter to reduce 'database is locked' risk with three services writing one file.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  User(["User"])
  Scheduler(["Scheduler (interval timer)"])
  WeatherProvider(["Simulated Weather Provider"])
  MarketProvider(["Simulated Market Provider"])
  subgraph SystemBoundary["Weather and Market Alert Service"]
    UC1(["Define Alert Rule"])
    UC2(["Edit Alert Rule"])
    UC3(["Delete Alert Rule"])
    UC4(["View Current Metrics"])
    UC5(["View Alert History"])
    UC6(["Receive Alert Notification"])
    UC7(["Collect Measurements"])
    UC8(["Evaluate Rules"])
    UC9(["Detect Rule Crossing"])
    UC10(["Mark Metric Stale"])
    UC11(["Purge Expired Data"])
    UC12(["Validate Rule Constraints"])
    UC13(["Compute Window Average"])
    UC14(["Persist Rule Evaluation State"])
    UC15(["Pause Rule"])
    UC16(["Resume Rule"])
  end
  User --> UC1
  User --> UC2
  User --> UC3
  User --> UC4
  User --> UC5
  User --> UC6
  User --> UC15
  User --> UC16
  Scheduler --> UC7
  Scheduler --> UC11
  WeatherProvider --> UC7
  MarketProvider --> UC7
  UC1 -.->|"<<include>>"| UC12
  UC2 -.->|"<<include>>"| UC12
  UC10 -.->|"<<extend>>"| UC7
  UC8 -.->|"<<include>>"| UC13
  UC8 -.->|"<<include>>"| UC9
  UC8 -.->|"<<include>>"| UC14
  UC6 -.->|"<<extend>>"| UC9
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  Start([Start]) --> C0
  Start --> E0
  Start --> W0
  Start --> U1
  Start --> P0
  subgraph LCollector["Collector Worker"]
    C0{"Service running?"}
    C0 -->|yes| C1["Read collection interval from environment"]
    C1 --> CW1["Request weather measurements from weather adapter"]
    CW1 --> CWD{"Weather provider responded with fresh data?"}
    CWD -->|no| CWR["Wait configured backoff and retry"]
    CWR --> CWC{"Attempts < 3?"}
    CWC -->|yes| CW1
    CWC -->|no| CWS["Mark weather Metrics Stale and suppress alerts"]
    CWS --> CWS2["Persist weather Metric stale status in SQLite"]
    CWS2 --> CM1
    CWD -->|yes| CWF["Mark weather Metrics Fresh if previously stale"]
    CWF --> CWSave["Persist weather measurements with staleFlag copied from Metric (now Fresh)"]
    CWSave --> CWE["Insert weather measurement events into queue table"]
    CWE --> CM1["Request market measurements from market adapter"]
    CM1 --> CMD{"Market provider responded with fresh data?"}
    CMD -->|no| CMR["Wait configured backoff and retry"]
    CMR --> CMC{"Attempts < 3?"}
    CMC -->|yes| CM1
    CMC -->|no| CMS["Mark market Metrics Stale and suppress alerts"]
    CMS --> CMS2["Persist market Metric stale status in SQLite"]
    CMS2 --> C0
    CMD -->|yes| CMF["Mark market Metrics Fresh if previously stale"]
    CMF --> CMSave["Persist market measurements with staleFlag copied from Metric (now Fresh)"]
    CMSave --> CME["Insert market measurement events into queue table"]
    CME --> C0
    C0 -->|no| EndC([End])
  end
  subgraph LEvaluator["Evaluator Worker"]
    E0{"Service running?"}
    E0 -->|yes| E1["Poll queue table at configured interval"]
    E1 --> E2{"Unconsumed measurement event?"}
    E2 -->|no| E0
    E2 -->|yes| E4{"Metric stale?"}
    E4 -->|yes| E5["Skip evaluation, no alert"]
    E5 --> E5b["Mark measurement event consumed"]
    E5b --> E0
    E4 -->|no| E6["RuleRepository.findActive(metric) (excludes Paused rules)"]
    E6 --> E7["Compute latest value or window average"]
    E7 --> E8{"All conditions true (AND)?"}
    E8 -->|no| E9["Set Rule.lastResult = false and persist"]
    E9 --> E9b["Mark measurement event consumed"]
    E9b --> E0
    E8 -->|yes| E10{"Rule.lastResult == false?"}
    E10 -->|no| E12["Set Rule.lastResult = true and persist"]
    E12 --> E12b["Mark measurement event consumed"]
    E12b --> E0
    E10 -->|yes| E11["Insert alert and alert event into queue"]
    E11 --> E12
    E0 -->|no| EndE([End])
  end
  subgraph LWeb["Web Server / Frontend"]
    W0{"Service running?"}
    W0 -->|yes| W1["Serve metrics, stale badges, alert history and rule list (RuleRepository.findVisible)"]
    W1 --> W2{"Pending alert event?"}
    W2 -->|yes| W3["Deliver alert to frontend"]
    W3 --> W4["Mark alert delivered in AlertRepository"]
    W4 --> W5["Mark alert event consumed in queue"]
    W5 --> W0
    W2 -->|no| W0
    V1{"Valid rule: max 2 conditions, AND only, above/below, window 5-60 min?"}
    V1 -->|no| U5["Return validation error"]
    V1 -->|yes| U6["Persist rule change in SQLite"]
    W0 -->|no| EndW([End])
  end
  subgraph LUser["User"]
    U1["Open web frontend"] --> U2["View metrics, badges, rule list and alert history"]
    U2 --> U3{"Create, edit, delete, pause or resume rule?"}
    U3 -->|no| U7([End])
    U3 -->|create or edit| U4["Submit rule definition"]
    U4 --> V1
    U5 --> U2
    U6 --> U2
    U3 -->|delete| UD1["Submit DELETE /rules/{id}"]
    UD1 --> UD2["RuleRepository.delete(ruleId) without validation"]
    UD2 --> U2
    U3 -->|pause| UP1["Submit POST /rules/{id}/pause"]
    UP1 --> UP2["RuleRepository.findById(ruleId), then updateStatus(ruleId, Paused)"]
    UP2 --> U2
    U3 -->|resume| UR1["Submit POST /rules/{id}/resume"]
    UR1 --> UR2["RuleRepository.findById(ruleId), then updateStatus(ruleId, Active)"]
    UR2 --> UR3["Reset Rule.lastResult = false and persist"]
    UR3 --> U2
  end
  subgraph LPurge["Scheduler purge cycle"]
    P0{"Service running?"}
    P0 -->|yes| P1["Read purge interval from environment"]
    P1 --> P2["MeasurementRepository.purgeOlderThan(48 hours)"]
    P2 --> P3["AlertRepository.purgeOlderThan(30 days)"]
    P3 --> P0
    P0 -->|no| EndP([End])
  end
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class Rule {
    +String ruleId
    +String name
    +RuleStatus status
    +bool lastResult
    +DateTime createdAt
    +evaluate(Measurement) bool
    +isSatisfied(List) bool
    +recordEvaluation(bool) void
  }
  class Condition {
    +String conditionId
    +String metric
    +Operator operator
    +float threshold
    +Aggregation aggregation
    +int windowMinutes
    +evaluate(List) bool
  }
  class Metric {
    +String metricId
    +String name
    +MetricKind kind
    +String locationOrSymbol
    +StaleStatus staleStatus
    +markStale() void
    +clearStale() void
  }
  class Measurement {
    +String measurementId
    +String metric
    +float value
    +DateTime sourceTimestamp
    +DateTime collectedAt
    +StaleStatus staleFlag
    +MeasurementStatus status
    +isWithinWindow(int) bool
  }
  class Alert {
    +String alertId
    +String ruleId
    +String metric
    +float observedValue
    +float threshold
    +DateTime triggeredAt
    +AlertStatus status
    +deliver() void
  }
  class QueueEvent {
    +String eventId
    +EventType eventType
    +String payload
    +QueueEventStatus status
    +DateTime createdAt
    +DateTime consumedAt
    +markConsumed() void
  }
  class ProviderAdapter {
    <<interface>>
    +fetchMeasurements() List
  }
  class SimulatedWeatherProvider {
    +fetchMeasurements() List
  }
  class SimulatedMarketProvider {
    +fetchMeasurements() List
  }
  class CollectorWorker {
    +float collectionInterval
    +float retryBackoff
    +run() void
    +collectCycle() void
    +publishMeasurement(Measurement) void
  }
  class EvaluatorWorker {
    +float pollInterval
    +run() void
    +consumeEvents() void
    +evaluateRule(Rule, Measurement) bool
  }
  class EventQueue {
    +enqueue(QueueEvent) void
    +dequeue() QueueEvent
    +markConsumed(QueueEvent) void
  }
  class RuleRepository {
    +save(Rule) void
    +findById(String) Rule
    +findVisible() List
    +findActive(String metric) List
    +updateStatus(String ruleId, RuleStatus status) void
    +updateLastResult(String ruleId, bool result) void
    +delete(String) void
  }
  class MeasurementRepository {
    +save(Measurement) void
    +findWindow(String, int) List
    +findCurrentMetrics() List
    +markMetricStale(String) void
    +markMetricFresh(String) void
    +purgeOlderThan(int) void
  }
  class AlertRepository {
    +save(Alert) void
    +findRecent(int) List
    +markDelivered(Alert) void
    +purgeOlderThan(int) void
  }
  class AlertWebServer {
    +float alertPollInterval
    +serve() void
    +handleRuleRequest() void
    +handleMetricsRequest() void
    +handleAlertsRequest() void
    +deliverPendingAlerts() void
  }
  class Scheduler {
    +float collectionInterval
    +float pollInterval
    +float retryBackoff
    +float purgeInterval
    +float webAlertPollInterval
    +tick() void
    +purgeCycle() void
  }
  class SQLiteAdapter {
    +execute(String, List) List
    +executescript(sql)
  }
  class RuleStatus {
    <<enumeration>>
    Active
    Paused
    Deleted
  }
  class AlertStatus {
    <<enumeration>>
    Pending
    Delivered
    Purged
  }
  class QueueEventStatus {
    <<enumeration>>
    Pending
    Consumed
  }
  class StaleStatus {
    <<enumeration>>
    Fresh
    Stale
  }
  class MeasurementStatus {
    <<enumeration>>
    Stored
    Purged
  }
  class Operator {
    <<enumeration>>
    Above
    Below
  }
  class Aggregation {
    <<enumeration>>
    Latest
    Average
  }
  class MetricKind {
    <<enumeration>>
    Weather
    Market
  }
  class EventType {
    <<enumeration>>
    Measurement
    Alert
  }
  class Handler {
    +protocol_version
    +log_message()
    +do_GET()
    +do_POST()
    +do_PUT()
    +do_DELETE()
  }
  Rule "1" --> "1..2" Condition : composedOf
  Condition "0..*" --> "1" Metric : references
  Measurement "0..*" --> "1" Metric : measures
  Alert "1" --> "1" Rule : triggeredBy
  Alert "0..*" --> "1" Metric : observes
  QueueEvent "0..*" --> "0..1" Measurement : carries
  QueueEvent "0..*" --> "0..1" Alert : carries
  ProviderAdapter <|.. SimulatedWeatherProvider : implements
  ProviderAdapter <|.. SimulatedMarketProvider : implements
  CollectorWorker --> ProviderAdapter : uses
  CollectorWorker --> MeasurementRepository : writes
  CollectorWorker --> EventQueue : publishes
  CollectorWorker --> Scheduler : scheduledBy
  EvaluatorWorker --> EventQueue : consumes and marks consumed
  EvaluatorWorker --> RuleRepository : reads
  EvaluatorWorker --> MeasurementRepository : reads
  EvaluatorWorker --> AlertRepository : writes
  EvaluatorWorker --> Scheduler : scheduledBy
  AlertWebServer --> RuleRepository : uses
  AlertWebServer --> MeasurementRepository : uses
  AlertWebServer --> AlertRepository : uses
  AlertWebServer --> EventQueue : polls and marks alert events consumed
  AlertWebServer --> Scheduler : scheduledBy
  RuleRepository --> SQLiteAdapter : uses
  MeasurementRepository --> SQLiteAdapter : uses
  AlertRepository --> SQLiteAdapter : uses
  EventQueue --> SQLiteAdapter : uses
  Scheduler --> MeasurementRepository : purges
  Scheduler --> AlertRepository : purges
  Rule --> RuleStatus : status
  Alert --> AlertStatus : status
  QueueEvent --> QueueEventStatus : status
  Metric --> StaleStatus : staleStatus
  Measurement --> StaleStatus : staleFlag
  Metric --> MetricKind : kind
  Measurement --> MeasurementStatus : status
  Condition --> Operator : operator
  Condition --> Aggregation : aggregation
  QueueEvent --> EventType : eventType
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
  %% entities: Rule, Metric, Measurement, Alert, QueueEvent
  %% Stale is a StaleStatus value of Metric, not a separate lifecycle entity
  state Rule {
    [*] --> Active : rule created and validated
    Active --> Paused : user pauses rule (settings preserved)
    Paused --> Active : user resumes rule (lastResult reset to false)
    Active --> Deleted : user deletes rule
    Paused --> Deleted : user deletes rule
    Deleted --> [*]
  }
  state Metric {
    [*] --> Fresh : metric registered and first collection succeeds
    [*] --> Stale : first collection fails after three retries
    Fresh --> Stale : three provider retries failed or provider returned stale data
    Stale --> Fresh : subsequent collection succeeds with fresh data
  }
  state Measurement {
    [*] --> Stored : measurement collected and persisted with staleFlag
    Stored --> Purged : retention purge after 48 hours
    Purged --> [*]
  }
  state Alert {
    [*] --> Pending : rule crosses false to true
    Pending --> Delivered : web frontend delivers alert
    Pending --> Purged : 30-day retention purge before delivery
    Delivered --> Purged : 30-day retention purge
    Purged --> [*]
  }
  state QueueEvent {
    [*] --> Pending : event inserted into queue table
    Pending --> Consumed : consumer marks event consumed (evaluator for measurement events, web server for alert events after delivery)
    Consumed --> [*] : event processed
  }
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  autonumber
  participant U as User
  participant W as AlertWebServer
  participant S as Scheduler
  participant C as CollectorWorker
  participant PW as SimulatedWeatherProvider
  participant PM as SimulatedMarketProvider
  participant Q as EventQueue
  participant E as EvaluatorWorker
  participant RR as RuleRepository
  participant MR as MeasurementRepository
  participant AR as AlertRepository
  Note over S,C: Collection cycle, interval read from environment
  S->>C: tick (collection interval elapsed)
  C->>PW: fetchMeasurements()
  alt weather provider responds with fresh data
    PW-->>C: weather measurements (temperature, wind)
    C->>MR: mark weather Metrics Fresh (clear stale)
    C->>MR: save weather measurements (staleFlag copied from Metric = Fresh)
    C->>Q: enqueue weather measurement events
  else weather provider unreachable, rate-limited or returns stale data
    loop up to 3 retries with configured backoff
      C->>PW: fetchMeasurements() retry
      PW-->>C: error or stale data
    end
    C->>MR: mark weather Metrics Stale, alerts suppressed
  end
  C->>PM: fetchMeasurements()
  alt market provider responds with fresh data
    PM-->>C: market measurements (prices)
    C->>MR: mark market Metrics Fresh (clear stale)
    C->>MR: save market measurements (staleFlag copied from Metric = Fresh)
    C->>Q: enqueue market measurement events
  else market provider unreachable, rate-limited or returns stale data
    loop up to 3 retries with configured backoff
      C->>PM: fetchMeasurements() retry
      PM-->>C: error or stale data
    end
    C->>MR: mark market Metrics Stale, alerts suppressed
  end
  Note over S,E: Evaluator poll loop, interval read from environment
  S->>E: tick (poll interval elapsed)
  loop every poll interval
    E->>Q: dequeue unconsumed measurement events
    Q-->>E: measurement event
    alt Metric is Stale
      E->>E: skip evaluation, no alert
    else Metric is Fresh
      E->>RR: findActive(metric) (excludes Paused rules)
      RR-->>E: rules
      E->>MR: findWindow(metric, windowMinutes)
      MR-->>E: measurement series
      E->>E: compute latest or average, check AND conditions
      alt false-to-true crossing (Rule.lastResult == false)
        E->>AR: save alert
        E->>Q: enqueue alert event
        E->>RR: updateLastResult(ruleId, true)
      else no crossing
        E->>RR: updateLastResult(ruleId, computedResult)
      end
    end
    E->>Q: markConsumed(measurement event)
  end
  Note over S,MR,AR: Purge cycle, interval read from environment
  S->>MR: purgeOlderThan(48 hours)
  S->>AR: purgeOlderThan(30 days)
  loop alert delivery poll
    W->>Q: dequeue alert events
    Q-->>W: alert event
    W->>AR: markDelivered(alert)
    W->>Q: markConsumed(alert event)
  end
  U->>W: POST /rules (conditions, operator, threshold, aggregation, window)
  W->>W: validate: max 2 conditions, AND only, above/below, window 5-60 min
  alt invalid
    W-->>U: 400 validation error
  else valid
    W->>RR: save rule
    RR-->>W: ruleId
    W-->>U: 201 created
  end
  U->>W: PUT /rules/{id} (edited rule definition)
  W->>W: validate: max 2 conditions, AND only, above/below, window 5-60 min
  alt invalid
    W-->>U: 400 validation error
  else valid
    W->>RR: save rule
    W-->>U: 200 updated
  end
  U->>W: DELETE /rules/{id}
  W->>RR: delete(ruleId) without rule-definition validation
  W-->>U: 204 deleted
  U->>W: POST /rules/{id}/pause
  W->>RR: findById(ruleId)
  RR-->>W: rule including status
  W->>RR: updateStatus(ruleId, Paused)
  RR-->>W: status persisted
  W-->>U: 200 paused
  U->>W: POST /rules/{id}/resume
  W->>RR: findById(ruleId)
  RR-->>W: rule including status
  W->>RR: updateStatus(ruleId, Active)
  W->>RR: updateLastResult(ruleId, false)
  RR-->>W: status persisted, lastResult reset
  W-->>U: 200 resumed
  U->>W: GET /rules
  W->>RR: findVisible()
  RR-->>W: active and paused rules
  W-->>U: rule list with status (paused marked)
  U->>W: GET /alerts
  W->>AR: findRecent(30 days)
  AR-->>W: alert rows
  W->>MR: findCurrentMetrics()
  MR-->>W: metrics with stale status
  W-->>U: HTML/JSON with alerts, metrics, stale badges and rule list
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  User(["User"])
  subgraph WebServerComp["Web Server Service"]
    WebServer["<<component>>\nAlertWebServer"]
  end
  subgraph CollectorComp["Collector Worker Service"]
    Collector["<<component>>\nCollectorWorker"]
    ProviderPort["<<component>>\nProviderAdapter (interface)"]
    WeatherAdapter["<<component>>\nSimulatedWeatherProviderAdapter"]
    MarketAdapter["<<component>>\nSimulatedMarketProviderAdapter"]
  end
  subgraph EvaluatorComp["Evaluator Worker Service"]
    Evaluator["<<component>>\nEvaluatorWorker"]
  end
  subgraph DataLayer["Persistence Layer"]
    Queue["<<component>>\nEventQueue"]
    RuleRepo["<<component>>\nRuleRepository"]
    MeasurementRepo["<<component>>\nMeasurementRepository"]
    AlertRepo["<<component>>\nAlertRepository"]
    SqliteAdapter["<<component>>\nSQLiteAdapter"]
  end
  DB[("SQLite file on shared Docker volume")]
  User -->|"HTTP: rule forms, metrics, alerts"| WebServer
  WebServer -.->|"<<use>>"| RuleRepo
  WebServer -.->|"<<use>>"| MeasurementRepo
  WebServer -.->|"<<use>>"| AlertRepo
  WebServer -.->|"<<use>>"| Queue
  Collector -.->|"<<use>>"| ProviderPort
  WeatherAdapter --|>|"<<implement>>"| ProviderPort
  MarketAdapter --|>|"<<implement>>"| ProviderPort
  Collector -.->|"<<use>>"| MeasurementRepo
  Collector -.->|"<<use>>"| Queue
  Evaluator -.->|"<<use>>"| Queue
  Evaluator -.->|"<<use>>"| RuleRepo
  Evaluator -.->|"<<use>>"| MeasurementRepo
  Evaluator -.->|"<<use>>"| AlertRepo
  Queue -.->|"<<use>>"| SqliteAdapter
  RuleRepo -.->|"<<use>>"| SqliteAdapter
  MeasurementRepo -.->|"<<use>>"| SqliteAdapter
  AlertRepo -.->|"<<use>>"| SqliteAdapter
  SqliteAdapter -->|"sqlite3 file access: rows and queue events"| DB
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  Browser(["<<device>>\nUser Browser"])
  subgraph DockerHost["<<device>>\nDocker Host"]
    subgraph CollectorEnv["<<executionEnvironment>>\ncollector container"]
      CollectorArt["<<artifact>>\ncollector.py"]
    end
    subgraph EvaluatorEnv["<<executionEnvironment>>\nevaluator container"]
      EvaluatorArt["<<artifact>>\nevaluator.py"]
    end
    subgraph WebEnv["<<executionEnvironment>>\nweb container"]
      WebArt["<<artifact>>\nweb_server.py"]
    end
    subgraph VolumeNode["<<device>>\nDocker named volume alertdata"]
      DBArt["<<artifact>>\nalerts.sqlite3"]
    end
  end
  Browser -->|"HTTP: HTML pages, rule forms, alert list"| WebArt
  CollectorEnv -->|"mounts named volume alertdata"| VolumeNode
  EvaluatorEnv -->|"mounts named volume alertdata"| VolumeNode
  WebEnv -->|"mounts named volume alertdata"| VolumeNode
  CollectorArt -->|"SQLite file I/O: measurements and measurement events (no PII)"| DBArt
  EvaluatorArt -->|"SQLite file I/O: queue events, rules, alerts"| DBArt
  WebArt -->|"SQLite file I/O: rules, metrics, alerts and alert queue events"| DBArt
```

---

_Design status: approved_
