# Changelog

## [1.0.1] - 2026-12-04

### Corrective (CR-1)
- Set the SQLite busy timeout before switching to WAL mode and retry schema creation/WAL switching on lock errors so concurrent process startup on a fresh database succeeds.
- Tests: tests/test_cr1_concurrent_startup.py

