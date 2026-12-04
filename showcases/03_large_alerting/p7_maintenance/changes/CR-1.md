# CR-1: Concurrent startup of web, collector and evaluator against a fresh shared SQLite database can fail with 'database is locked' during schema creation/WAL switching, causing a process or the single-container run.sh deployment to exit.

- Category: **corrective**, SemVer: **patch** (1.0.0 -> 1.0.1)
- Status: closed

## Request

Bug: when the web server, collector and evaluator start at the same time on a new database, one of them sometimes crashes with "sqlite3.OperationalError: database is locked" while creating the schema and switching to WAL mode. In single-container mode the container then stops. Expected: all processes start reliably; schema creation and the WAL switch wait for the lock (busy timeout) and are safe when several processes initialise the same database at the same time.

## 1. Reproduce

- Affected: REQ-5.1, REQ-3.1, REQ-7.1, REQ-7.2, NFR-9, _SqliteStore, Repository, EventQueue, CollectorWorker, EvaluatorWorker, WebServer
- Expected: All three processes start reliably on a fresh database; schema creation and the WAL switch wait for SQLite locks using a busy timeout and are safe when several processes initialise the same database concurrently.
- Actual: Repository._initSchema and EventQueue.__init__ call _SqliteStore.connect, which executes PRAGMA journal_mode=WAL before setting PRAGMA busy_timeout=30000; concurrent processes can hit SQLITE_BUSY and raise sqlite3.OperationalError: database is locked, causing the affected process and potentially the run.sh single-container deployment to exit.
1. Use a fresh temporary database path, e.g. export DB_PATH=/tmp/alerts-cr1-$(date +%s).db, and ensure no file exists at that path.
2. Set short intervals for faster startup, e.g. export COLLECTION_INTERVAL_SECONDS=1 and FAILURE_RATE=0.
3. Start the web server, collector and evaluator simultaneously against the same DB_PATH, either via run.sh or by launching python -m app web, python -m app collector and python -m app evaluator concurrently.
4. Repeat the simultaneous startup several times with a new DB_PATH each time to exercise the race.
5. Observe process output and exit codes for sqlite3.OperationalError: database is locked during Repository/EventQueue initialisation; in single-container mode observe whether the container stops.

## 2. Failing test

- Files: tests/test_cr1_concurrent_startup.py
- Red confirmed: True
- Run: RED as expected: 1 new test(s) fail.
FAILED ../dev::test_concurrent_startup_no_database_locked - AssertionError: r...

## 3. Fix

- Set the SQLite busy timeout before switching to WAL mode and retry schema creation/WAL switching on lock errors so concurrent process startup on a fresh database succeeds.
- Changed files: app/repository.py
- Green confirmed: True
- Run: GREEN: all 6 test files pass, coverage 83%, self-healing attempts 0.

## 4. Classify & version

- This fixes a defect where concurrent startup on a fresh SQLite database crashed with 'database is locked'; setting a busy timeout and retrying schema/WAL initialization restores reliable startup. No public API changes, so a backwards-compatible patch bump is appropriate.
- Public API changes: none

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Metric.state, Metric.isStale, MetricState, _SqliteStore.busyTimeout, _SqliteStore.enableWalMode, _SqliteStore.initializeSchema, _SqliteStore.retryOnLock), code, tests, CHANGELOG.md

## Commit message

```
fix: set the SQLite busy timeout before switching to WAL mode and ret...

Maintenance CR-1 (corrective, patch): 1.0.0 -> 1.0.1

Request: Bug: when the web server, collector and evaluator start at the same time on a new database, one of them sometimes crashes with "sqlite3.OperationalError: database is locked" while creating the schema and switching to WAL mode. In single-container mode the container then stops. Expected: all processes start reliably; schema creation and the WAL switch wait for the lock (busy timeout) and are safe when several processes initialise the same database at the same time.
Fix: Set the SQLite busy timeout before switching to WAL mode and retry schema creation/WAL switching on lock errors so concurrent process startup on a fresh database succeeds.
Aligned in this commit: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Metric.state, Metric.isStale, MetricState, _SqliteStore.busyTimeout, _SqliteStore.enableWalMode, _SqliteStore.initializeSchema, _SqliteStore.retryOnLock), code, tests, CHANGELOG.md
New tests: tests/test_cr1_concurrent_startup.py
```
