# CR-1: CR-1 adds a two-hour minimum cancellation notice to DELETE /bookings/{id}, requiring HTTP 409 with a JSON error and no deletion when the booking starts in less than two hours.

- Category: **additive**, SemVer: **major** (1.0.0 -> 2.0.0)
- Status: closed

## Request

Minimum cancellation notice: a booking can only be cancelled if its slot starts at least 2 hours from now. DELETE /bookings/{id} for a booking that starts in less than 2 hours returns HTTP 409 with a JSON error message and keeps the booking. Bookings that start 2 hours or more in the future can still be cancelled with HTTP 204 as before.

## 1. Reproduce

- Affected: REQ-4.1, REQ-7.1, NFR-7, BookingService, Booking, SlotValidator, BookingRequestHandler
- Expected: DELETE /bookings/{id} for a booking whose slot_start is less than two hours from the current UTC time must return HTTP 409 with a JSON error message and leave the booking unchanged; bookings starting two hours or more in the future must still return HTTP 204 and be deleted.
- Actual: DELETE /bookings/{id} currently deletes any booking whose slot_start is strictly after the current UTC time and returns HTTP 204, so a booking starting less than two hours from now is cancelled instead of being rejected with HTTP 409.
1. Start the API with a temporary BOOKING_DB_PATH.
2. POST /staff with {"email":"alice@example.com"} and record the returned staff id.
3. POST /rooms with {"name":"Room A"} and record the returned room id.
4. Compute the next full UTC hour (for example, if now is 10:30 UTC use 11:00:00Z); this slot is future and less than two hours away.
5. POST /bookings with {"staff_id":<staff id>,"room_id":<room id>,"slot_start":"<next full hour>"} and record the returned booking id.
6. DELETE /bookings/<booking id>.
7. GET /bookings/<booking id> to check whether the booking still exists.

## 2. Failing test

- Files: tests/test_cr1_cancel_notice.py
- Red confirmed: True
- Run: RED as expected: 1 new test(s) fail.
FAILED ../dev::test_cancel_booking_within_two_hours_returns_409_and_keeps_booking

## 3. Fix

- Added a two-hour minimum cancellation notice in BookingService.cancelBooking, raising ConflictError (HTTP 409) and keeping the booking when its slot starts in less than two hours.
- Changed files: app/service.py
- Green confirmed: True
- Run: GREEN: all 15 test files pass, coverage 92%, self-healing attempts 0.

## 4. Classify & version

- CR-1 adds a new minimum-notice cancellation rule and a new 409 error path, which is new functionality, but it changes the existing DELETE /bookings/{id} contract so clients that previously cancelled within two hours now fail, making it a breaking public API behavior change.
- Public API changes: none

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: BookingRequestHandler, BookingService.deleteStaff, BookingStatus, HealthHandler, HtmlUiHandler, JsonApiHandler), code, tests, CHANGELOG.md

## Commit message

```
feat!: added a two-hour minimum cancellation notice in BookingService...

Maintenance CR-1 (additive, major): 1.0.0 -> 2.0.0

Request: Minimum cancellation notice: a booking can only be cancelled if its slot starts at least 2 hours from now. DELETE /bookings/{id} for a booking that starts in less than 2 hours returns HTTP 409 with a JSON error message and keeps the booking. Bookings that start 2 hours or more in the future can still be cancelled with HTTP 204 as before.
Fix: Added a two-hour minimum cancellation notice in BookingService.cancelBooking, raising ConflictError (HTTP 409) and keeping the booking when its slot starts in less than two hours.
Aligned in this commit: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: BookingRequestHandler, BookingService.deleteStaff, BookingStatus, HealthHandler, HtmlUiHandler, JsonApiHandler), code, tests, CHANGELOG.md
New tests: tests/test_cr1_cancel_notice.py
```
