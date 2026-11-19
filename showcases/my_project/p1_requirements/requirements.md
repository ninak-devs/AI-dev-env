# Requirements

## Raw description

I want to build an app, that helps me plan my exchange semester. It should have an todo list where the user can write what you need to do, then there should be a function where you can select any country and then you see a map of that country and there you can select and save locations you want to go and then you can plan day and weekend trips from there

## User requirements

- UR-1: The user must be able to keep a todo list of everything that needs to be done for the exchange semester.
- UR-2: The user must be able to select any country and see a map of that country.
- UR-3: The user must be able to select locations on the country map and save them for later.
- UR-4: The user must be able to plan day trips and weekend trips based on the saved locations.
- UR-5: Todos, saved locations and trips must be stored in a database, survive app restarts and reinstallation, and be transferable to a second device where possible.
- UR-6: The app must respond to missing map data, unsuccessful location searches and unreachable map services with clear, friendly messages.

## System requirements

### REQ-1.1 - Create a todo

Refines: UR-1

The app provides a todo list screen with an 'Add todo' action. A todo consists of a mandatory title (1-200 characters), an optional due date, optional notes (max 2000 characters) and a completion status that defaults to 'open'. Saving a todo with a valid title stores it in the local database and shows it in the list immediately.

Acceptance criteria:
- Adding a todo with title 'Apply for visa' and no other fields creates an open todo visible at the top of the list.
- Saving a todo with an empty or whitespace-only title is rejected and an inline message 'Please enter a title' is shown; no record is created.
- A title of 201 characters is rejected with an inline length message; a title of 200 characters is accepted.
- The created todo is still present after closing and reopening the app.

### REQ-1.2 - Edit, complete and delete todos

Refines: UR-1

Each todo can be edited (title, due date, notes), marked as done or reopened, and deleted. Deleting requires a confirmation dialog. All changes are written to the local database immediately.

Acceptance criteria:
- Tapping the checkbox of an open todo marks it done and the change persists after an app restart.
- Editing a todo's due date updates the displayed date without creating a duplicate entry.
- Deleting a todo shows a confirmation dialog; confirming removes it from the list and the database, cancelling keeps it.
- Reopening a done todo sets its status back to open.

### REQ-1.3 - Filter and sort todos

Refines: UR-1

The todo list can be filtered by status (All / Open / Done) and sorted by due date ascending (todos without a due date last) or by creation date. The selected filter and sort persist for the session.

Acceptance criteria:
- With three open and two done todos, selecting 'Open' shows exactly the three open todos.
- Sorting by due date places the earliest due date first and undated todos after all dated todos.
- Switching the filter does not modify any todo data.

### REQ-2.1 - Select a country

Refines: UR-2

The app provides a country selection screen listing all ISO 3166-1 countries in a searchable list. Typing in the search field filters the list case-insensitively by country name. Selecting a country opens its map view.

Acceptance criteria:
- The list contains all 249 ISO 3166-1 entries.
- Typing 'port' filters the list to Portugal (and any other matching country names) within 300 ms.
- Selecting 'Japan' opens the map view for Japan.
- The last selected country is remembered and preselected on the next app start.

### REQ-2.2 - Display a country map

Refines: UR-2

The map view renders an interactive map using OpenStreetMap raster tiles via the Leaflet map library, with the initial viewport fitted to the selected country's bounding box. Pan and zoom are enabled. An internet connection is required for map tiles.

Acceptance criteria:
- Selecting 'France' shows a map whose initial viewport contains the full territory of metropolitan France.
- Pinch-zoom and drag gestures change the map zoom level and center.
- With the device offline, the map area shows the map-error message defined in REQ-6.3 instead of a blank or broken view.

### REQ-2.3 - Country without map data

Refines: UR-2

If the selected country has no bounding box or no map tiles can be resolved for it, the app displays the message 'Sorry, for this country there is no map available.' in place of the map, with a back action to the country list.

Acceptance criteria:
- Forcing a country record with an empty bounding box shows exactly the text 'Sorry, for this country there is no map available.'
- The message screen offers a working 'Back' action returning to the country list.
- No crash or empty white screen occurs in this case.

### REQ-3.1 - Search and pick a location on the map

Refines: UR-3

The map view offers a search field that geocodes free-text queries restricted to the selected country using the OpenStreetMap Nominatim service. Results are shown as a list of up to 10 entries with name and short address. Selecting a result centers the map on it and drops a temporary marker.

Acceptance criteria:
- Searching 'Eiffel Tower' with France selected returns at least one result containing 'Eiffel Tower'.
- Selecting a result centers the map on the returned coordinates (within 50 m) and shows a marker.
- Results are limited to the selected country; searching a place outside the country returns no in-country results or the not-found message.

### REQ-3.2 - Location search returns no result

Refines: UR-3

When a location search returns zero results, the app displays the message 'This location was not found - try a different one.' below the search field and keeps the current map state unchanged.

Acceptance criteria:
- Searching the string 'zzzzqqqxx' shows exactly the text 'This location was not found - try a different one.'
- The map center, zoom level and existing markers are unchanged after a failed search.
- The message disappears when a new search is started.

### REQ-3.3 - Save a location

Refines: UR-3

From a temporary marker the user can save the location with a mandatory name (default: the geocoding result name, editable), the coordinates (latitude/longitude rounded to 6 decimals), an optional category (e.g. Sight, Food, Housing, University, Other) and optional notes. Saved locations are stored in the local database and shown as persistent markers on the country map.

Acceptance criteria:
- Saving a marker named 'Hostel' creates a record with the marker's coordinates and it appears as a persistent marker after reopening the map.
- Saving with an empty name is rejected with an inline message and no record is created.
- Coordinates are stored with 6-decimal precision (e.g. 48.858370, 2.294481).
- The saved location survives an app restart.

### REQ-3.4 - Manage saved locations

Refines: UR-3

A saved-locations list per country allows viewing, editing (name, category, notes) and deleting locations. Deleting requires confirmation. Tapping a location in the list centers the map on its marker.

Acceptance criteria:
- Editing a location's category updates the list and the marker popup.
- Deleting a location removes its marker from the map and its row from the list after confirmation.
- Tapping a list entry centers the map on that location's coordinates.

### REQ-4.1 - Create a day trip

Refines: UR-4

The user can create a day trip consisting of a mandatory name, a mandatory date, an ordered list of at least one saved location as stops, and optional notes. Stops are chosen from the saved locations of the currently selected country.

Acceptance criteria:
- Creating a day trip 'City walk' with date 2025-03-15 and two saved stops stores it and shows it in the trip list.
- Saving a day trip with zero stops is rejected with the message 'Add at least one stop'.
- Saving a day trip without a date is rejected with an inline message.
- The trip detail view lists the stops in the chosen order.

### REQ-4.2 - Create a weekend trip

Refines: UR-4

The user can create a weekend trip consisting of a mandatory name, a start date, an end date that is on or after the start date and at most 3 days after it, an ordered list of at least one saved location as stops, and optional notes.

Acceptance criteria:
- A weekend trip from Friday 2025-04-04 to Sunday 2025-04-06 is accepted.
- An end date before the start date is rejected with the message 'End date must be on or after the start date'.
- An end date more than 3 days after the start date is rejected with a clear inline message.
- A weekend trip with zero stops is rejected with 'Add at least one stop'.

### REQ-4.3 - Edit, reorder and delete trips

Refines: UR-4

Trips can be edited (name, dates, notes, stops), stops can be reordered by drag-and-drop or up/down controls, and trips can be deleted after confirmation. All changes persist immediately.

Acceptance criteria:
- Moving stop 2 above stop 1 changes the stored order and the detail view reflects it after restart.
- Deleting a trip removes it from the list and the database after confirmation.
- Removing the last remaining stop from a trip is blocked with 'Add at least one stop'.

### REQ-4.4 - Trip overview and map visualization

Refines: UR-4

The trip list shows all trips sorted by start date ascending, each with name, date range, number of stops and type (day/weekend). The trip detail view shows the stops on a map connected by a polyline in stop order.

Acceptance criteria:
- With trips on 2025-03-15 and 2025-02-01, the February trip is listed first.
- The trip detail map shows one marker per stop and a polyline connecting them in order.
- Each list row displays the correct type label 'Day trip' or 'Weekend trip'.

### REQ-5.1 - Local database persistence

Refines: UR-5

Todos, saved locations and trips are stored in a local SQLite database on the device. All writes are transactional so that an interrupted write leaves the previous consistent state. Data is retained across app restarts and app updates.

Acceptance criteria:
- After force-closing and reopening the app, all previously created todos, locations and trips are present.
- Simulating a write failure mid-transaction leaves the database readable with no partial record.
- Updating the app to a new version preserves all existing data.

### REQ-5.2 - Export and import all data

Refines: UR-5

The app provides 'Export data', which writes all todos, locations and trips into a single versioned JSON file that the user can save or share, and 'Import data', which reads such a file and restores the records. Import asks for confirmation before replacing existing data.

Acceptance criteria:
- Exporting produces a JSON file containing all todos, locations and trips with a schema version field.
- Importing a previously exported file on a freshly installed app restores identical counts and field values for all three record types.
- Importing an invalid or corrupted file shows an error message and leaves existing data unchanged.
- Import requires explicit confirmation before overwriting existing data.

### REQ-6.1 - Map service unreachable message

Refines: UR-6

When map tiles or the geocoding service cannot be reached (network error, timeout after 10 seconds, or HTTP error), the app displays the message 'We are sorry, there has been a problem with the map. It's not you - please try again later.' The message is dismissible and a 'Retry' action re-attempts the request.

Acceptance criteria:
- With the device in airplane mode, opening a country map shows exactly the specified map-problem message.
- Tapping 'Retry' after restoring connectivity loads the map without restarting the app.
- The app does not crash or show a raw technical error in this scenario.

### REQ-6.2 - Consistent, non-blocking error presentation

Refines: UR-6

All error messages defined in REQ-2.3, REQ-3.2 and REQ-6.1 are shown as non-blocking inline banners or snackbars in plain language, contain no stack traces or error codes, and can be dismissed by the user.

Acceptance criteria:
- Each of the three specified messages is displayed verbatim, including punctuation.
- No message contains technical terms such as 'HTTP', 'exception' or 'null'.
- Every message can be dismissed and the app remains usable afterwards.

## Non-functional requirements

- **NFR-1** [Performance]: The country map view becomes interactive within 3 seconds on a 10 Mbit/s connection; any local UI action (add/edit/delete todo, location or trip) completes and is reflected on screen within 300 ms for datasets of up to 1,000 todos, 500 locations and 200 trips.
- **NFR-2** [Availability]: Todos, saved locations and trips remain fully viewable and editable without an internet connection; only map tiles and location search require connectivity, and the app must never block on network calls for longer than 10 seconds before showing the map-problem message.
- **NFR-3** [Security]: All user data is stored only in the on-device SQLite database with no user accounts and no server-side storage; the only outbound network requests are map tile requests to the OpenStreetMap tile server and geocoding queries to Nominatim, and no credentials or secrets are embedded in the app.
- **NFR-4** [Privacy/GDPR]: The app collects no analytics, telemetry or advertising identifiers; the user can delete all data at any time via a 'Delete all data' action, and the export file is written only to a user-chosen location.
- **NFR-5** [Usability]: Every core task (add todo, select country, save location, create trip) is reachable in at most 3 taps from the home screen, and all user-facing messages are written in plain language at a maximum B1 reading level.
- **NFR-6** [Availability]: The app must not lose committed data on crash or forced termination: 100% of successfully saved records must be present after restart in a 100-iteration crash-recovery test.

## Clarification questions

- **Q1** [Scope] Is the app intended for a single user on a single device, or must multiple users each have their own account and data set?
  - Answer: single user on a single device
- **Q2** [Data Persistence] Where must todos, saved locations and trips be stored, and must they survive app reinstallation and be available on a second device?
  - Answer: make a database for that, yes and if possible yes.
- **Q3** [Ambiguity] Which map source provides the country map and the location search, and must the map work without an internet connection?
  - Answer: think of something, and no, it can require internet connection if needed
- **Q4** [Error Handling] What should the app do when a country has no map data available, a location search returns no result, or the map service cannot be reached?
  - Answer: then say, sorry for this country there is no map available, this location was not found - try a different one, if the map cant be reached say that we are sorry there has been a problem with the map, its not you, try again later.
- **Q5** [Privacy] May saved locations, trip plans or todo texts be transmitted to any external service, and if so which data and for what purpose?
  - Answer: _unanswered_

_Status: approved; ambiguous: False_
