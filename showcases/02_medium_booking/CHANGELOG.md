# Changelog

## [2.0.0] - 2026-12-04

### Additive (CR-1)
- Added a two-hour minimum cancellation notice in BookingService.cancelBooking, raising ConflictError (HTTP 409) and keeping the booking when its slot starts in less than two hours.
- Tests: tests/test_cr1_cancel_notice.py

