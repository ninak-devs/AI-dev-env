# Requirements

## Raw description

A service that watches weather and stock market data and alerts users when their rules are triggered. It needs a background worker that collects the data, an event queue between the components, a web frontend and a Docker deployment.

## User requirements

- UR-1: Users can define alert rules over weather and stock metrics using above/below thresholds, latest or 5-60 minute averages, and at most two conditions combined with AND.
- UR-2: The system continuously collects weather and stock data from provider adapters and evaluates active rules against new measurements.
- UR-3: Users receive alerts in the web frontend within 30 seconds of data collection, with one alert per false-to-true crossing.
- UR-4: Users can view current metrics, stale-data badges, and alert history in the web frontend.
- UR-5: Measurements, rules, and alert history persist across restarts with 48-hour, until-deletion, and 30-day retention respectively.
- UR-6: The service is deployable with Docker Compose as three services - collector worker, evaluator worker and web server - sharing one persistent SQLite volume that also holds the event queue table.
- UR-7: Provider failures are handled by retries, stale marking, alert suppression, and visible delayed-data badges.
- UR-8: The service is implemented using only the Python standard library, and all timing intervals are configurable through environment variables so the automated tests can run fast.
- UR-9: Users can pause an existing rule and resume it later; a paused rule keeps all its settings, remains visible in the rule list marked as paused, is not evaluated and never fires until it is resumed.

## System requirements

### REQ-1.1 - Provider adapter and simulated data sources

Refines: UR-2

The system shall define a provider adapter interface for weather and market data. The first release shall include a built-in simulated weather provider producing temperature and wind for Zurich, Berlin and London, and a built-in simulated market provider producing prices for five configured stock symbols. The first release shall make no outbound network calls to external data providers. The adapter interface shall allow a real API implementation to be plugged in later without changes to the collector or rule evaluator.

Acceptance criteria:
- The simulated weather provider returns temperature and wind values for Zurich, Berlin and London.
- The simulated market provider returns price values for five configured stock symbols.
- Running the first release produces zero outbound network calls to external weather or market data providers.
- Replacing the simulated provider with another adapter implementation requires no changes to collector or rule-evaluator code.

### REQ-1.2 - Background collector worker

Refines: UR-2

The system shall run a background collector worker that periodically collects measurements from the configured providers at an interval configured through an environment variable, persists each measurement in SQLite with metric identity, value, source timestamp, collection timestamp and stale flag, and publishes a measurement event to the event queue.

Acceptance criteria:
- The collector worker runs independently of the web server.
- Each collection cycle stores measurements in SQLite.
- Each stored measurement emits one measurement event to the event queue.
- The collection interval is read from an environment variable and changing it changes the cycle period without code changes.

### REQ-1.3 - Event queue implemented as a SQLite table

Refines: UR-2

The system shall implement the event queue as a table in the shared SQLite database instead of an external message broker. The collector worker shall insert measurement events into the queue table. The evaluator worker shall poll the queue table at a configurable interval, consume unconsumed measurement events and mark them as consumed so each event is processed exactly once. Triggered alerts shall be inserted as alert events into the same queue table for the web server to deliver to the web frontend.

Acceptance criteria:
- Measurement events are stored as rows in a SQLite queue table.
- The evaluator worker consumes unconsumed measurement events and marks them consumed so each event is processed once.
- A triggered alert is written as an alert event row and delivered to the web frontend notification path.
- Collector worker, evaluator worker and web server run as three separate Docker services sharing the same SQLite database volume.
- No external message broker or third-party queue library is required.

### REQ-1.4 - Environment-configurable intervals

Refines: UR-8

All timing parameters of the system - collector collection interval, evaluator queue poll interval, provider retry backoff and retention purge interval - shall be configurable through environment variables read at service start. The values shall accept sub-second granularity so that automated tests can run with short intervals.

Acceptance criteria:
- The collector collection interval is set through an environment variable.
- The evaluator queue poll interval is set through an environment variable.
- The provider retry backoff is set through an environment variable.
- The retention purge interval is set through an environment variable.
- Sub-second interval values are accepted and used by the running services.
- The automated test suite runs with shortened intervals and completes without waiting for production-length periods.

### REQ-1.5 - Python standard library only implementation

Refines: UR-8

The collector worker, evaluator worker and web server shall be implemented in Python using only the standard library. No third-party runtime dependencies shall be required: the web server shall be built on http.server, SQLite access shall use the sqlite3 module, and the Docker images shall install no external Python packages.

Acceptance criteria:
- The application starts and runs in a Python environment with no third-party packages installed.
- The web server is implemented with the standard library http.server module.
- SQLite access uses the standard library sqlite3 module.
- The Docker images install no Python packages beyond the standard library.

### REQ-2.1 - Rule definition model

Refines: UR-1

A rule shall contain one or two conditions combined only with AND. Each condition shall specify a metric, an operator of above or below, a numeric threshold, and an aggregation of either latest value or average over a window of 5 to 60 minutes inclusive. The system shall reject rules with OR, more than two conditions, operators other than above/below, or average windows outside 5-60 minutes.

Acceptance criteria:
- A rule with one condition using latest value and above threshold can be created.
- A rule with two conditions combined with AND can be created.
- A rule using OR is rejected.
- A rule with three conditions is rejected.
- A rule with an average window below 5 minutes or above 60 minutes is rejected.
- A rule with an operator other than above or below is rejected.

### REQ-2.2 - Rule evaluation and crossing semantics

Refines: UR-3

The evaluator worker shall evaluate active rules on each new measurement for the referenced metric. For latest aggregation it shall use the current value; for average aggregation it shall compute the mean over the configured 5-60 minute window. A condition is true when the value is above or below its threshold as configured. A rule is true when all its conditions are true under AND. An alert shall fire only on the transition of the rule from false to true, and shall not fire again until the rule has become false again. Rules whose status is paused shall be excluded from evaluation entirely.

Acceptance criteria:
- A latest-value above-threshold rule fires once when the value crosses from below to above the threshold.
- Repeated true evaluations do not produce additional alerts.
- After the rule becomes false and then true again, a new alert fires.
- A two-condition AND rule fires only when both conditions are true.
- Average aggregation uses measurements within the configured 5-60 minute window.
- A rule with status paused is not evaluated and produces no alert even when its condition would be true.

### REQ-2.3 - Alert delivery within 30 seconds

Refines: UR-3

When a rule triggers, the system shall deliver an alert event to the web frontend and make the alert visible no later than 30 seconds after the measurement collection timestamp. The alert shall include rule identifier, metric, observed value, threshold and timestamp.

Acceptance criteria:
- In an end-to-end test with a simulated measurement, the alert is visible in the web frontend within 30 seconds of the collection timestamp.
- The visible alert contains the rule identifier, metric, observed value, threshold and timestamp.

### REQ-2.4 - Pause and resume rule status

Refines: UR-9

A rule shall have a status of either active or paused. The system shall provide pause and resume operations for an existing rule that change only the status and preserve all other rule settings (conditions, thresholds, aggregation windows, metric references). A paused rule shall remain stored and visible in the rule list marked as paused, shall be excluded from rule evaluation, and shall never fire an alert until it is resumed. Resuming a rule shall set its status back to active and re-enable evaluation on subsequent measurements; the stored crossing state shall be reset so that the rule can fire again on the next false-to-true transition. Pausing and resuming shall be idempotent with respect to the resulting status.

Acceptance criteria:
- Pausing an active rule sets its status to paused and leaves all other rule settings unchanged.
- A paused rule remains present in the rule list and is marked as paused.
- A paused rule is not evaluated and produces no alert while its condition is true.
- Resuming a paused rule sets its status to active and the rule is evaluated again on subsequent measurements.
- After resume, the rule fires on the next false-to-true transition of its condition.
- Pausing an already paused rule and resuming an already active rule leave the status unchanged and raise no error.
- The rule status (active or paused) survives a service restart.

### REQ-2.5 - Rule repository support for pause and resume

Refines: UR-9

The rule repository shall expose findById to load a single rule including its status, findVisible to list all rules that remain visible to the user regardless of status (active and paused), and updateStatus to change a rule's status between active and paused. The pause and resume endpoints of the web server shall use these repository operations, and findVisible shall be the source for the rule list shown in the web frontend.

Acceptance criteria:
- RuleRepository.findById returns a rule including its current status.
- RuleRepository.findVisible returns both active and paused rules.
- RuleRepository.updateStatus changes a rule's status between active and paused and persists it in SQLite.
- The pause and resume endpoints update the rule status through RuleRepository.updateStatus.
- The rule list in the web frontend is populated from RuleRepository.findVisible and therefore includes paused rules.

### REQ-3.1 - Measurement retention and restart persistence

Refines: UR-5

The system shall store measurements in SQLite and retain them for 48 hours. Measurements older than 48 hours shall be purged by a purge cycle running at a configurable interval. Measurements within the retention period shall survive a service restart.

Acceptance criteria:
- A measurement aged 47 hours is retained.
- A measurement aged 49 hours is purged.
- After a restart, measurements within the last 48 hours are still available.

### REQ-3.2 - Rule persistence until deletion

Refines: UR-5

The system shall store rules in SQLite. Rules shall persist across restarts and shall be removed only when the user deletes them. No automatic rule expiry shall occur. The rule status (active or paused) shall be persisted together with the rule.

Acceptance criteria:
- A created rule is present after a service restart.
- A deleted rule is absent after a service restart.
- Rules are not automatically removed by age.
- A rule paused before a restart is still paused after the restart.

### REQ-3.3 - Alert history retention and visibility

Refines: UR-5

The system shall store triggered alerts in SQLite, retain them for 30 days, purge alerts older than 30 days, and display alert history in the web frontend. Alerts within the retention period shall survive a service restart.

Acceptance criteria:
- An alert aged 29 days is retained.
- An alert aged 31 days is purged.
- Alert history is visible in the web frontend.
- After a restart, alerts within the last 30 days are still available.

### REQ-3.4 - SQLite persistence on shared Docker volume

Refines: UR-6

The Docker Compose deployment shall mount one named persistent Docker volume at the SQLite database path in all three services (collector worker, evaluator worker, web server) so that the database file, including the event queue table, survives container recreation.

Acceptance criteria:
- The Docker Compose configuration defines a single named volume mounted at the SQLite database path in all three services.
- After docker compose down and up, previously stored measurements, rules, queue events and alerts remain available.
- The SQLite database file exists on the mounted volume.

### REQ-4.1 - Provider failure retry and stale marking

Refines: UR-7

When a provider is unreachable, rate-limited or returns stale data, the collector shall retry three times with a short, environment-configurable backoff. If all retries fail, the system shall mark the affected metric as stale, suppress alerts for that metric, and show a 'data delayed' badge for that metric in the web frontend.

Acceptance criteria:
- A simulated provider failure causes exactly three retry attempts.
- After three failed retries, the affected metric is marked stale.
- No alert is generated from a stale metric.
- The web frontend shows a 'data delayed' badge for the stale metric.

### REQ-4.2 - Stale recovery

Refines: UR-7

When a subsequent collection for a stale metric succeeds, the system shall clear the stale flag, remove the 'data delayed' badge, and resume rule evaluation and alerting for that metric.

Acceptance criteria:
- After a successful collection following stale state, the metric stale flag is false.
- The 'data delayed' badge disappears from the web frontend.
- Rule evaluation and alerting resume for the recovered metric.

### REQ-5.1 - Web frontend served by the standard-library web server

Refines: UR-4

The web frontend shall be served by a web server built on the Python standard library http.server module. It shall allow users to create, edit and delete rules, pause and resume rules, view current weather and stock metrics with stale-data badges, and view alert history. The rule list shall show every rule with its status, marking paused rules as paused.

Acceptance criteria:
- A user can create, edit and delete a rule through the web frontend.
- A user can pause and resume a rule through the web frontend.
- The rule list shows paused rules marked as paused and active rules marked as active.
- Current metrics for Zurich, Berlin, London and five stock symbols are displayed.
- A 'data delayed' badge is displayed for any metric marked stale.
- Alert history is displayed with timestamps.
- The web server is implemented with the standard library http.server module and requires no third-party web framework.

### REQ-5.2 - Docker Compose deployment with three services

Refines: UR-6

The system shall provide a Docker Compose deployment with exactly three services - collector worker, evaluator worker and web server - that share one persistent Docker volume containing the SQLite database with the event queue table. The deployment shall be startable with a single Docker Compose command.

Acceptance criteria:
- docker compose up starts the collector worker, evaluator worker and web server.
- All three services mount the same named volume containing the SQLite database file.
- The collector worker writes measurements and queue events that the evaluator worker consumes.
- The web frontend is reachable after startup.
- The SQLite volume persists data across container recreation.

## Non-functional requirements

- **NFR-1** [Performance]: An alert is visible in the web frontend no later than 30 seconds after the measurement collection timestamp.
- **NFR-2** [Availability]: After a container restart, persisted measurements within 48 hours, all rules (including their active or paused status), and alerts within 30 days are available to the application without data loss.
- **NFR-3** [Security]: The first release makes zero outbound network calls to external weather or market data providers; only built-in simulated providers are used.
- **NFR-4** [Privacy/GDPR]: Measurements older than 48 hours and alerts older than 30 days are purged; rules are retained until the user deletes them.
- **NFR-5** [Usability]: For every metric marked stale, the web frontend displays a 'data delayed' badge; when the stale flag is false, the badge is absent.
- **NFR-6** [Availability]: On provider failure, the collector performs exactly three retry attempts with non-zero, environment-configurable backoff before marking the metric stale.
- **NFR-7** [Security]: The application has no third-party runtime dependencies: it runs on the Python standard library only, and the Docker images install no external Python packages.
- **NFR-8** [Performance]: All timing parameters (collection interval, evaluator poll interval, retry backoff, purge interval) are configurable via environment variables and accept sub-second values, so the automated test suite completes within a few minutes.
- **NFR-9** [Usability]: Every rule in the web frontend rule list displays its status; paused rules are visibly marked as paused and remain in the list until deleted.

## Clarification questions

- **Q1** [Scope] Which concrete data sources must the first release integrate (named weather provider(s) and market data provider(s)), and which locations/instruments must be covered?
  - Answer: The first release uses built-in simulated providers, one producing temperature and wind for Zurich, Berlin and London and one producing prices for five stock symbols, behind an adapter so a real API can be plugged in later without any network calls today.
- **Q2** [Ambiguity] What exactly may a user express in a rule: which comparison operators, threshold values, time windows or aggregation periods, and may several conditions be combined (AND/OR)?
  - Answer: A rule compares one metric with a threshold using above or below, either on the latest value or on the average of the last 5 to 60 minutes, and a user may combine at most two such conditions with AND.
- **Q3** [Data Persistence] How long must collected weather/market data points, user rules and triggered-alert history be retained, and must they survive a restart of the service?
  - Answer: Measurements are kept for 48 hours, rules until the user deletes them and the alert history for 30 days, all in a SQLite file on a Docker volume so everything survives a restart.
- **Q4** [Error Handling] When a data provider is unreachable, rate-limited or returns stale data, should the system suppress alerts, retry, or notify the user about the degraded data state?
  - Answer: The collector retries three times with a short backoff, then marks the metric as stale, suppresses alerts on stale data and shows a 'data delayed' badge for that metric in the web frontend.
- **Q5** [NFR] What is the maximum acceptable delay between a data point becoming available at the provider and the corresponding alert being delivered to the user?
  - Answer: An alert must appear in the web frontend at most 30 seconds after the data point was collected, and a rule fires only once per crossing until its condition has been false again.

_Status: approved; ambiguous: False_
