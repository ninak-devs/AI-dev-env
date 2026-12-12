# CR-1: CR-1 requests adding a short booking title of at most 60 characters that is stored, returned by the API, and displayed next to the time in the HTML room schedule.

- Category: **additive**, SemVer: **minor** (1.0.0 -> 1.1.0)
- Status: closed

## Request

Staff should be able to give a booking a short title such as Team meeting of at most 60 characters, which the API returns with the booking and the HTML page shows in the room schedule next to the time.

## 1. Reproduce

- Affected: REQ-2.1, REQ-4.4, REQ-4.5, Booking, BookingService, SqliteRepository, BookingHttpHandler
- Expected: A booking accepts a short title of at most 60 characters, stores it persistently, returns it in booking API responses, and displays it in the HTML room schedule next to the booked time; titles longer than 60 characters are rejected with a clear validation error.
- Actual: Bookings have no title field in the model, database schema, API response, or HTML form; any supplied title is ignored, no title is returned by the API, and the HTML room schedule shows only free hours and booking times without titles.
1. Start the application and authenticate as an administrator using a valid API token.
2. Create an open room via POST /rooms with a unique name.
3. Create a booking via POST /bookings with JSON fields roomId, date, startHour, endHour, and title set to 'Team meeting'.
4. Call GET /bookings with the same staff token and inspect the returned booking JSON for a title field.
5. Open GET / in a browser or HTTP client, sign in with the staff token, and inspect the room schedule for the booking title next to the booked time.
6. Submit another booking with a title longer than 60 characters and observe whether it is rejected with HTTP 400.

## 2. Failing test

- Files: tests/test_cr1_booking_title.py
- Red confirmed: True
- Run: RED as expected: 7 new test(s) fail.
FAILED tests/test_cr1_booking_title.py::test_booking_title_returned_in_api - ...
FAILED tests/test_cr1_booking_title.py::test_booking_title_too_long_rejected
FAILED tests/test_cr1_booking_title.py::test_booking_title_exactly_60_accepted
FAILED tests/test_cr1_booking_title.py::test_html_page_shows_booking_title - ...
FAILED tests/test_cr1_booking_title.py::test_html_form_accepts_title - Assert...

## 3. Fix

- Added a persisted booking title of at most 60 characters, validated it, returned it in API responses, and displayed it in the HTML booking schedule and form.
- Changed files: app/models.py, app/repository.py, app/service.py, app/web.py
- Green confirmed: True
- Run: GREEN: all 11 test files pass, coverage 90%, self-healing attempts 0.

## 4. Classify & version

- CR-1 adds new booking-title functionality (storage, validation, API return, and HTML display), which is additive rather than corrective or perfective. The change is backwards-compatible new functionality, so it warrants a minor SemVer bump.
- Public API changes: none

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Booking.anonymizedStaffRef, BookingService.listFreeHours, Session), code, tests, CHANGELOG.md, deployment (regenerated in P6)

## Commit message

```
feat: added a persisted booking title of at most 60 characters, valid...

Maintenance CR-1 (additive, minor): 1.0.0 -> 1.1.0

Request: Staff should be able to give a booking a short title such as Team meeting of at most 60 characters, which the API returns with the booking and the HTML page shows in the room schedule next to the time.
Fix: Added a persisted booking title of at most 60 characters, validated it, returned it in API responses, and displayed it in the HTML booking schedule and form.
Aligned in this commit: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Booking.anonymizedStaffRef, BookingService.listFreeHours, Session), code, tests, CHANGELOG.md, deployment (regenerated in P6)
New tests: tests/test_cr1_booking_title.py
```
