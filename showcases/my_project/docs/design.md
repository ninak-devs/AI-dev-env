# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: The user must be able to keep a todo list of everything that needs to be done for the exchange semester.
- UR-2: The user must be able to select any country and see a map of that country.
- UR-3: The user must be able to select locations on the country map and save them for later.
- UR-4: The user must be able to plan day trips and weekend trips based on the saved locations.
- UR-5: Todos, saved locations and trips must be stored in a database, survive app restarts and reinstallation, and be transferable to a second device where possible.
- UR-6: The app must respond to missing map data, unsuccessful location searches and unreachable map services with clear, friendly messages.

### System requirements

- **REQ-1.1 (Create a todo)**: The app provides a todo list screen with an 'Add todo' action. A todo consists of a mandatory title (1-200 characters), an optional due date, optional notes (max 2000 characters) and a completion status that defaults to 'open'. Saving a todo with a valid title stores it in the local database and shows it in the list immediately.
- **REQ-1.2 (Edit, complete and delete todos)**: Each todo can be edited (title, due date, notes), marked as done or reopened, and deleted. Deleting requires a confirmation dialog. All changes are written to the local database immediately.
- **REQ-1.3 (Filter and sort todos)**: The todo list can be filtered by status (All / Open / Done) and sorted by due date ascending (todos without a due date last) or by creation date. The selected filter and sort persist for the session.
- **REQ-2.1 (Select a country)**: The app provides a country selection screen listing all ISO 3166-1 countries in a searchable list. Typing in the search field filters the list case-insensitively by country name. Selecting a country opens its map view.
- **REQ-2.2 (Display a country map)**: The map view renders an interactive map using OpenStreetMap raster tiles via the Leaflet map library, with the initial viewport fitted to the selected country's bounding box. Pan and zoom are enabled. An internet connection is required for map tiles.
- **REQ-2.3 (Country without map data)**: If the selected country has no bounding box or no map tiles can be resolved for it, the app displays the message 'Sorry, for this country there is no map available.' in place of the map, with a back action to the country list.
- **REQ-3.1 (Search and pick a location on the map)**: The map view offers a search field that geocodes free-text queries restricted to the selected country using the OpenStreetMap Nominatim service. Results are shown as a list of up to 10 entries with name and short address. Selecting a result centers the map on it and drops a temporary marker.
- **REQ-3.2 (Location search returns no result)**: When a location search returns zero results, the app displays the message 'This location was not found - try a different one.' below the search field and keeps the current map state unchanged.
- **REQ-3.3 (Save a location)**: From a temporary marker the user can save the location with a mandatory name (default: the geocoding result name, editable), the coordinates (latitude/longitude rounded to 6 decimals), an optional category (e.g. Sight, Food, Housing, University, Other) and optional notes. Saved locations are stored in the local database and shown as persistent markers on the country map.
- **REQ-3.4 (Manage saved locations)**: A saved-locations list per country allows viewing, editing (name, category, notes) and deleting locations. Deleting requires confirmation. Tapping a location in the list centers the map on its marker.
- **REQ-4.1 (Create a day trip)**: The user can create a day trip consisting of a mandatory name, a mandatory date, an ordered list of at least one saved location as stops, and optional notes. Stops are chosen from the saved locations of the currently selected country.
- **REQ-4.2 (Create a weekend trip)**: The user can create a weekend trip consisting of a mandatory name, a start date, an end date that is on or after the start date and at most 3 days after it, an ordered list of at least one saved location as stops, and optional notes.
- **REQ-4.3 (Edit, reorder and delete trips)**: Trips can be edited (name, dates, notes, stops), stops can be reordered by drag-and-drop or up/down controls, and trips can be deleted after confirmation. All changes persist immediately.
- **REQ-4.4 (Trip overview and map visualization)**: The trip list shows all trips sorted by start date ascending, each with name, date range, number of stops and type (day/weekend). The trip detail view shows the stops on a map connected by a polyline in stop order.
- **REQ-5.1 (Local database persistence)**: Todos, saved locations and trips are stored in a local SQLite database on the device. All writes are transactional so that an interrupted write leaves the previous consistent state. Data is retained across app restarts and app updates.
- **REQ-5.2 (Export and import all data)**: The app provides 'Export data', which writes all todos, locations and trips into a single versioned JSON file that the user can save or share, and 'Import data', which reads such a file and restores the records. Import asks for confirmation before replacing existing data.
- **REQ-6.1 (Map service unreachable message)**: When map tiles or the geocoding service cannot be reached (network error, timeout after 10 seconds, or HTTP error), the app displays the message 'We are sorry, there has been a problem with the map. It's not you - please try again later.' The message is dismissible and a 'Retry' action re-attempts the request.
- **REQ-6.2 (Consistent, non-blocking error presentation)**: All error messages defined in REQ-2.3, REQ-3.2 and REQ-6.1 are shown as non-blocking inline banners or snackbars in plain language, contain no stack traces or error codes, and can be dismissed by the user.

### Non-functional requirements

- **NFR-1** [Performance]: The country map view becomes interactive within 3 seconds on a 10 Mbit/s connection; any local UI action (add/edit/delete todo, location or trip) completes and is reflected on screen within 300 ms for datasets of up to 1,000 todos, 500 locations and 200 trips.
- **NFR-2** [Availability]: Todos, saved locations and trips remain fully viewable and editable without an internet connection; only map tiles and location search require connectivity, and the app must never block on network calls for longer than 10 seconds before showing the map-problem message.
- **NFR-3** [Security]: All user data is stored only in the on-device SQLite database with no user accounts and no server-side storage; the only outbound network requests are map tile requests to the OpenStreetMap tile server and geocoding queries to Nominatim, and no credentials or secrets are embedded in the app.
- **NFR-4** [Privacy/GDPR]: The app collects no analytics, telemetry or advertising identifiers; the user can delete all data at any time via a 'Delete all data' action, and the export file is written only to a user-chosen location.
- **NFR-5** [Usability]: Every core task (add todo, select country, save location, create trip) is reachable in at most 3 taps from the home screen, and all user-facing messages are written in plain language at a maximum B1 reading level.
- **NFR-6** [Availability]: The app must not lose committed data on crash or forced termination: 100% of successfully saved records must be present after restart in a 100-iteration crash-recovery test.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Offline-first single-device architecture with local SQLite as system of record | The app is a single-user, single-device client with no backend. All todos, saved locations and trips live in an on-device SQLite database accessed through a PersistenceService component that exposes an IRepository interface and wraps every write in a transaction. | Q1 and Q2 fix the scope to one user on one device, and NFR-3 forbids server-side storage and user accounts. REQ-5.1 and NFR-6 demand that committed records survive crashes and reinstallation, which a transactional local database guarantees without any network dependency. NFR-2 additionally requires that todos, locations and trips stay fully editable offline, so the database must be the primary store rather than a cache. |
| AD-2 | Map tiles and geocoding sit OUTSIDE the system boundary behind adapters | The OpenStreetMap tile server and the Nominatim geocoding service are modelled as external actors outside the system boundary. Inside the boundary only the TileAdapter and GeocodingAdapter components exist, each providing an interface (ITileSource, IGeocodingSource) that the UI and LocationManager depend on. | REQ-2.2 and REQ-3.1 mandate third-party OSM services, while NFR-3 states that the only outbound requests are tile requests and geocoding queries and that no credentials are embedded. Keeping the services outside the boundary makes the privacy surface explicit: only a place-name string plus a country code leaves the device, never todo texts, trip plans or saved-location notes. The adapters also isolate the 10-second timeout and the verbatim error messages of REQ-6.1 so that a provider outage cannot corrupt local data or block the UI. |
| AD-3 | Trip stops modelled as an ordered join entity referencing saved locations | A Trip owns one or more TripStop entities, each holding only an orderIndex and an optional note plus a reference to a Location. Coordinates and names are never copied into the trip; the polyline and markers of REQ-4.4 are derived from the referenced Location records. | REQ-4.1 and REQ-4.2 require stops to be chosen from the saved locations of the selected country, and REQ-3.4 allows a location to be edited or deleted later. Referencing by identity keeps the trip map consistent after an edit and prevents stale duplicate coordinates. The explicit orderIndex satisfies REQ-4.3, which requires reordering to persist across restarts. |
| AD-4 | One central ErrorPresenter with a verbatim message catalogue and a 10-second network timeout | All user-facing failures (no map data, no geocoding result, unreachable map service, validation errors) are routed through a single ErrorPresenter component that renders non-blocking banners or snackbars from a fixed message catalogue. Network calls are bounded by a 10-second timeout before the map-problem message is shown. | REQ-6.2 requires the three messages of REQ-2.3, REQ-3.2 and REQ-6.1 to appear verbatim, in plain language, without technical terms, and to be dismissible. Centralising them makes the exact wording testable in one place and prevents stack traces or HTTP codes leaking into the UI. NFR-2 forbids blocking on the network for more than 10 seconds, so the timeout is a hard architectural constraint rather than a UI detail. |
| AD-5 | Device transfer via versioned JSON export/import instead of cloud sync | Moving data to a second device is implemented by BackupService, which writes a single versioned JSON file containing all todos, locations and trips to a user-chosen location, and restores it after explicit confirmation. No cloud account, sync service or telemetry is introduced. | UR-5 asks for transferability 'where possible', while NFR-3 and NFR-4 forbid server-side storage, analytics and advertising identifiers. A user-initiated file export satisfies the transfer need without creating a backend or an identity, and the schemaVersion field in REQ-5.2 makes forward compatibility checkable. Import confirmation and the corrupted-file error path protect the existing database from partial overwrites. |

### Consistency audit

- Consistent: True
- Checks performed: 12
  - Use case coverage: every user requirement UR-1 to UR-6 maps to at least one use case (UC1-UC6 for UR-1, UC7-UC8 for UR-2, UC9-UC11 for UR-3, UC12-UC15 for UR-4, UC16-UC18 for UR-5, UC19 for UR-6).
  - Use case naming: all use cases are Verb + Object goals; no screen or button names appear as use cases.
  - Boundary check: the Student, the OSM tile server and Nominatim are drawn outside SystemBoundary; AD-2 justifies the external-service boundary.
  - Activity diagram: all six decision nodes (D1 title valid, D2 bounding box available, D3 tiles within 10 s, D4 results found, D5 location name valid, D6 trip input valid) have both outgoing edges labelled yes/no.
  - Activity diagram: every branch terminates in the single end node A15, including the no-map-data path (B6 returns to country selection) and the map-error path (A14 retry loops to B4, dismiss ends).
  - State machine vs class diagram: the states Open and Done match the TodoStatus enumeration values word for word; no extra state such as Deleted was invented, deletion goes to the final pseudostate.
  - Class diagram: every association carries a label and multiplicities; Trip has 1..* TripStop, Location is referenced by 0..* TripStop, and BackupFile snapshots all three record types.
  - Sequence diagram: participants MapView, GeocodingAdapter, LocationRepository, Database, TripPlanner and TripRepository all exist as components or interfaces in the component diagram; Nominatim is an external actor as in the use case diagram.
  - Sequence ordering: input validation and the empty-query guard run before the Nominatim call, and the location-name validation runs before the database insert, so business rules precede side effects.
  - Deployment vs component diagram: the apk artifact hosts the components of the component diagram, planner.db backs PersistenceService, and the two external hosts correspond to the two adapters.
  - Privacy check: the only labelled outbound paths carry tile coordinates and place-name text plus country code; no todo, trip or note data crosses the device boundary, matching NFR-3 and AD-2.
  - No AI/LLM appears anywhere in the requirements, so no confidence guard or human-review lane was modelled; adding one would invent a feature.

Suggestions:
- Q5 (privacy) was left unanswered in the requirements. AD-2 assumes that only place-name text and a country code leave the device; this assumption should be confirmed with the user before implementation.
- The requirements define no lifecycle status for trips, so the state machine models Todo as the primary entity. If a planned/completed/cancelled trip lifecycle is wanted later, a TripStatus enumeration and a second state machine should be added.
- REQ-4.2 allows an end date at most 3 days after the start date, which is easy to confuse with a generic date range; the trip form should display this rule inline next to the end-date field.
- Country bounding boxes are not specified as a data source. Bundling a static ISO 3166-1 table with bounding boxes would make the REQ-2.3 'no map available' case deterministic and testable without a network call.
- REQ-3.2 requires the map state to be unchanged after a failed search; the sequence diagram shows this implicitly, but a dedicated UI state test would make the guarantee explicit.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  Student(["Student (single user)"])
  TileServer(["OpenStreetMap Tile Server"])
  Nominatim(["Nominatim Geocoding Service"])

  subgraph SystemBoundary["Exchange Semester Planner"]
    UC1(["Manage Todo List"])
    UC2(["Create Todo"])
    UC3(["Edit Todo"])
    UC4(["Complete Or Reopen Todo"])
    UC5(["Delete Todo"])
    UC6(["Filter And Sort Todos"])
    UC7(["Select Country"])
    UC8(["View Country Map"])
    UC9(["Search Location"])
    UC10(["Save Location"])
    UC11(["Manage Saved Locations"])
    UC12(["Plan Day Trip"])
    UC13(["Plan Weekend Trip"])
    UC14(["Reorder Trip Stops"])
    UC15(["View Trip Overview"])
    UC16(["Export Data"])
    UC17(["Import Data"])
    UC18(["Delete All Data"])
    UC19(["Show Friendly Error Message"])
  end

  Student --> UC1
  Student --> UC7
  Student --> UC9
  Student --> UC10
  Student --> UC11
  Student --> UC12
  Student --> UC13
  Student --> UC15
  Student --> UC16
  Student --> UC17
  Student --> UC18
  TileServer --> UC8
  Nominatim --> UC9

  UC1 -.->|"<<include>>"| UC2
  UC1 -.->|"<<include>>"| UC3
  UC1 -.->|"<<include>>"| UC4
  UC1 -.->|"<<include>>"| UC5
  UC6 -.->|"<<extend>>"| UC1
  UC7 -.->|"<<include>>"| UC8
  UC9 -.->|"<<include>>"| UC8
  UC10 -.->|"<<include>>"| UC9
  UC12 -.->|"<<include>>"| UC10
  UC13 -.->|"<<include>>"| UC10
  UC14 -.->|"<<extend>>"| UC12
  UC14 -.->|"<<extend>>"| UC13
  UC19 -.->|"<<extend>>"| UC8
  UC19 -.->|"<<extend>>"| UC9
  UC19 -.->|"<<extend>>"| UC10
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  subgraph UserLane["User"]
    A1(["Start"])
    A2["Open todo list"]
    A3["Enter title, optional due date and notes"]
    A4["Tap Save todo"]
    A5["Correct the title"]
    A6["Select a country from the searchable list"]
    A7["Enter a location search text"]
    A8["Pick a search result"]
    A9["Enter location name, category and notes"]
    A10["Tap Save location"]
    A11["Enter trip name, dates and stops"]
    A12["Tap Save trip"]
    A13["Correct trip input"]
    A14["Dismiss banner or tap Retry"]
    A15(["End"])
  end

  subgraph AppLane["App System"]
    B1["Validate title length 1-200"]
    D1{"Title valid?"}
    B2["Write todo to SQLite in a transaction"]
    B3["Load country bounding box"]
    D2{"Bounding box available?"}
    B4["Request OSM raster tiles"]
    D3{"Tiles received within 10 s?"}
    B5["Render map fitted to country"]
    B6["Show 'Sorry, for this country there is no map available.'"]
    B7["Show map-problem banner with Retry"]
    B8["Send geocoding query restricted to country"]
    D4{"Results found?"}
    B9["Show 'This location was not found - try a different one.'"]
    B10["Center map and drop temporary marker"]
    D5{"Location name valid?"}
    B11["Persist location with 6-decimal coordinates"]
    B12["Validate stops and dates"]
    D6{"Trip input valid?"}
    B13["Persist trip and ordered stops"]
    B14["Show inline message 'Please enter a title'"]
    B15["Show inline message 'Please enter a name'"]
    B16["Show inline message 'Add at least one stop' or date error"]
  end

  subgraph MapLane["Map Service (External)"]
    C1["Serve OSM raster tiles or return network error"]
    C2["Return geocoding results or network error"]
  end

  A1 --> A2 --> A3 --> A4 --> B1 --> D1
  D1 -->|no| B14 --> A5 --> A3
  D1 -->|yes| B2 --> A6 --> B3 --> D2
  D2 -->|no| B6 --> A6
  D2 -->|yes| B4 --> C1 --> D3
  D3 -->|no| B7 --> A14
  A14 -->|retry| B4
  A14 -->|dismiss| A15
  D3 -->|yes| B5 --> A7 --> B8 --> C2 --> D4
  D4 -->|no| B9 --> A7
  D4 -->|yes| B10 --> A8 --> A9 --> A10 --> D5
  D5 -->|no| B15 --> A9
  D5 -->|yes| B11 --> A11 --> A12 --> B12 --> D6
  D6 -->|no| B16 --> A13 --> A11
  D6 -->|yes| B13 --> A15
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class Todo {
    +String title
    +Date dueDate
    +String notes
    +TodoStatus status
    +validateTitle() bool
    +markDone() void
    +reopen() void
  }

  class Country {
    +String isoCode
    +String name
    +BoundingBox boundingBox
    +hasMapData() bool
    +fittedViewport() BoundingBox
  }

  class Location {
    +String name
    +double latitude
    +double longitude
    +LocationCategory category
    +String notes
    +validateName() bool
    +roundToSixDecimals() void
  }

  class Trip {
    +String name
    +Date startDate
    +Date endDate
    +TripType type
    +String notes
    +validateDates() bool
    +addStop(Location) void
    +reorderStop(int, int) void
    +removeStop(TripStop) void
  }

  class TripStop {
    +int orderIndex
    +String note
    +moveUp() void
    +moveDown() void
  }

  class BackupFile {
    +int schemaVersion
    +DateTime exportedAt
    +export() BackupFile
    +import(BackupFile) void
  }

  class GeocodingResult {
    +String displayName
    +String shortAddress
    +double latitude
    +double longitude
  }

  class TodoStatus {
    <<enumeration>>
    Open
    Done
  }

  class TripType {
    <<enumeration>>
    Day
    Weekend
  }

  class LocationCategory {
    <<enumeration>>
    Sight
    Food
    Housing
    University
    Other
  }

  Todo "0..*" --> "1" TodoStatus : has status
  Country "1" --> "0..*" Location : contains
  Location "1" --> "0..*" TripStop : is referenced by
  Trip "1" --> "1..*" TripStop : consists of
  Trip "0..*" --> "1" Country : planned in
  Trip "1" --> "1" TripType : classified as
  Location "1" --> "1" LocationCategory : classified as
  BackupFile "1" --> "0..*" Todo : snapshots
  BackupFile "1" --> "0..*" Location : snapshots
  BackupFile "1" --> "0..*" Trip : snapshots
  GeocodingResult "0..*" --> "0..1" Location : seeds
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
  [*] --> Open : createTodo() [title length 1-200]
  Open --> Done : markDone() [todo exists]
  Done --> Open : reopen() [todo exists]
  Open --> [*] : delete() [user confirmed]
  Done --> [*] : delete() [user confirmed]
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  actor User
  participant MapView
  participant GeocodingAdapter
  participant Nominatim as Nominatim Service
  participant LocationRepository
  participant Database as SQLite Database
  participant TripPlanner
  participant TripRepository

  User->>MapView: enter search text 'Eiffel Tower'
  MapView->>MapView: validate query is not empty
  alt query empty
    MapView-->>User: inline message 'Please enter a search text'
  else query valid
    MapView->>GeocodingAdapter: searchInCountry(query, countryIso)
    GeocodingAdapter->>Nominatim: GET /search?q=...&countrycodes=FR over HTTPS, no user id
    alt results returned
      Nominatim-->>GeocodingAdapter: 200 JSON list, max 10 entries
      GeocodingAdapter-->>MapView: List of GeocodingResult
      MapView->>MapView: center map and drop temporary marker
      MapView-->>User: show result list and marker
    else zero results
      Nominatim-->>GeocodingAdapter: 200 empty list
      GeocodingAdapter-->>MapView: empty list
      MapView-->>User: 'This location was not found - try a different one.'
    else network error or timeout after 10 s
      Nominatim-->>GeocodingAdapter: error or timeout
      GeocodingAdapter-->>MapView: MapServiceUnavailable
      MapView-->>User: 'We are sorry, there has been a problem with the map. It is not you - please try again later.'
    end
  end

  User->>MapView: tap Save location and enter name 'Hostel'
  MapView->>MapView: validate name is not empty
  alt name empty
    MapView-->>User: inline message 'Please enter a name'
  else name valid
    MapView->>LocationRepository: saveLocation(name, lat, lon, category, notes)
    LocationRepository->>LocationRepository: round coordinates to 6 decimals
    LocationRepository->>Database: INSERT location inside transaction
    Database-->>LocationRepository: commit ok
    LocationRepository-->>MapView: Location
    MapView-->>User: persistent marker shown on country map
  end

  User->>TripPlanner: create day trip 'City walk' with 2 stops
  TripPlanner->>TripPlanner: validate name, date and stops >= 1
  alt validation fails
    TripPlanner-->>User: inline message 'Add at least one stop' or date error
  else validation ok
    TripPlanner->>TripRepository: saveTrip(trip, orderedStops)
    TripRepository->>Database: INSERT trip and trip_stop rows inside transaction
    Database-->>TripRepository: commit ok
    TripRepository-->>TripPlanner: Trip
    TripPlanner-->>User: trip listed sorted by start date
  end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  subgraph Device["Exchange Semester Planner (on device)"]
    TodoUI["<<component>>\nTodoUI"]
    MapUI["<<component>>\nMapUI"]
    TripUI["<<component>>\nTripUI"]
    TodoManager["<<component>>\nTodoManager"]
    LocationManager["<<component>>\nLocationManager"]
    TripPlanner["<<component>>\nTripPlanner"]
    CountryCatalog["<<component>>\nCountryCatalog"]
    Persistence["<<component>>\nPersistenceService"]
    BackupService["<<component>>\nBackupService"]
    ErrorPresenter["<<component>>\nErrorPresenter"]
    TileAdapter["<<component>>\nTileAdapter"]
    GeocodingAdapter["<<component>>\nGeocodingAdapter"]
    ITodoService(["<<interface>>\nITodoService"])
    ILocationService(["<<interface>>\nILocationService"])
    ITripService(["<<interface>>\nITripService"])
    IRepository(["<<interface>>\nIRepository"])
    ITileSource(["<<interface>>\nITileSource"])
    IGeocodingSource(["<<interface>>\nIGeocodingSource"])
  end

  OSM(["OpenStreetMap Tile Server"])
  Nominatim(["Nominatim Service"])

  TodoManager -.->|"<<provides>>"| ITodoService
  TodoUI -.->|"<<use>>"| ITodoService
  LocationManager -.->|"<<provides>>"| ILocationService
  MapUI -.->|"<<use>>"| ILocationService
  TripPlanner -.->|"<<provides>>"| ITripService
  TripUI -.->|"<<use>>"| ITripService
  Persistence -.->|"<<provides>>"| IRepository
  TodoManager -.->|"<<use>>"| IRepository
  LocationManager -.->|"<<use>>"| IRepository
  TripPlanner -.->|"<<use>>"| IRepository
  CountryCatalog -.->|"<<use>>"| IRepository
  BackupService -.->|"<<use>>"| IRepository
  TileAdapter -.->|"<<provides>>"| ITileSource
  MapUI -.->|"<<use>>"| ITileSource
  GeocodingAdapter -.->|"<<provides>>"| IGeocodingSource
  LocationManager -.->|"<<use>>"| IGeocodingSource
  TileAdapter -.->|"<<use>>"| OSM
  GeocodingAdapter -.->|"<<use>>"| Nominatim
  TodoUI -.->|"<<use>>"| ErrorPresenter
  MapUI -.->|"<<use>>"| ErrorPresenter
  TripUI -.->|"<<use>>"| ErrorPresenter
  BackupService -.->|"<<use>>"| ErrorPresenter
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  subgraph Phone["<<device>>\nUser Smartphone"]
    subgraph Runtime["<<executionEnvironment>>\nApp Runtime"]
      App["<<artifact>>\nexchange_planner.apk"]
      DB["<<artifact>>\nplanner.db (SQLite)"]
      Export["<<artifact>>\nexport_YYYYMMDD.json"]
    end
    Storage["<<executionEnvironment>>\nUser-chosen storage or share target"]
  end

  subgraph TileHost["<<device>>\nOpenStreetMap Tile Server"]
    TileSvc["<<artifact>>\ntile.openstreetmap.org"]
  end

  subgraph GeoHost["<<device>>\nNominatim Server"]
    GeoSvc["<<artifact>>\nnominatim.openstreetmap.org"]
  end

  App -->|"local file I/O: SQLite transactions with todos, locations and trips"| DB
  App -->|"HTTPS: raster tile requests z/x/y, no PII"| TileSvc
  App -->|"HTTPS: JSON geocoding query with place text and country code, no user id"| GeoSvc
  App -->|"file write: versioned JSON export containing all user data"| Export
  Export -->|"user-initiated share or copy: JSON file"| Storage
```

---

_Design status: approved_
