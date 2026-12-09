# Changelog

## [Unreleased] - 2026-12-09

### Deployment (manual fix, outside the pipeline)
- `docker compose up` restarted all three services in a loop ("unable to open database file"): the Dockerfile never created `/data`, so the named volume belonged to root and the app (uid 10001) could not write to it. The Dockerfile now creates `/data` for the app user.
- `collector` and `evaluator` inherited the image's health check, which probes the web server, and were always unhealthy. The compose file disables it for them.
- Removed the obsolete `version:` key from the compose file.
- The P6 verification had passed: it uses a Dockerfile of its own with state in `/tmp` and never starts the compose file. Found with `scripts/package_deployment.py --check`; P6 now validates named-volume directories, and its prompt covers both problems.

## [1.0.1] - 2026-12-04

### Corrective (CR-1)
- Set the SQLite busy timeout before switching to WAL mode and retry schema creation/WAL switching on lock errors so concurrent process startup on a fresh database succeeds.
- Tests: tests/test_cr1_concurrent_startup.py

