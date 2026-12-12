# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: A single user can manage a personal to-do list by creating, viewing, editing, completing/uncompleting, and deleting tasks.
- UR-2: The user can search tasks by title and description using case-insensitive partial-word matching and can filter results to open or completed tasks.
- UR-3: Task data persists locally across app restarts in a single SQLite file on the user's computer, with no accounts, logins, permissions, or device synchronisation.
- UR-4: The app handles invalid task titles, zero search results, and unavailable storage with clear messages and without damaging existing tasks.
- UR-5: The app operates fully offline and never sends task content to any external service or makes network calls.
- UR-6: Each task carries a priority of low, normal, or high that defaults to normal, can be chosen when creating or editing a task, and the task list shows high-priority tasks first.

### System requirements

- **REQ-1.1 (Create a task)**: The app shall allow the user to create a task with a required title and an optional description. A new task shall default to open (not completed). The title shall be accepted only if it is not empty, not whitespace-only, and not longer than 100 characters. If the title is invalid, the app shall reject the creation with a short explanation and shall not save the task.
- **REQ-1.2 (View task list)**: The app shall display all stored tasks with at least the title, description, completion state, and priority. After a task is created, edited, completed, uncompleted, or deleted, the displayed list shall reflect the current stored state.
- **REQ-1.3 (Edit a task)**: The app shall allow the user to change the title and description of an existing task. The title validation rules from REQ-1.1 shall apply. Valid changes shall be persisted; invalid changes shall be rejected with a short explanation and the existing task shall remain unchanged.
- **REQ-1.4 (Toggle task completion)**: The app shall allow the user to mark an open task as completed and a completed task as open. The change shall be persisted immediately and reflected in the task list and in search filters.
- **REQ-1.5 (Delete a task)**: The app shall allow the user to delete an existing task. After deletion, the task shall no longer appear in the task list or in any search result, and the deletion shall be persisted.
- **REQ-1.6 (Task priority attribute)**: Each task shall have exactly one priority with the allowed values low, normal, and high. A task created without an explicit priority choice shall be stored with priority normal. The user shall be able to choose the priority when creating a task and when editing an existing task. The chosen priority shall be persisted with the task and shall survive app restarts. A priority value outside the allowed set shall be rejected with a short explanation and shall not create or modify a task.
- **REQ-1.7 (Task list ordering by priority)**: The displayed task list shall be ordered by priority so that all high-priority tasks appear before all normal-priority tasks, and all normal-priority tasks appear before all low-priority tasks. Tasks with the same priority shall keep a stable relative order between displays. The ordering shall be recomputed from the stored priority after any create, edit, or delete operation and after an app restart.
- **REQ-2.1 (Search title and description)**: For a non-empty search query, the app shall return tasks whose title or description contains the query as a case-insensitive substring, including partial-word matches. Matching shall not require whole words or exact phrases.
- **REQ-2.2 (Filter search results by completion state)**: The app shall allow the user to filter search results by completion state: all tasks, only open tasks, or only completed tasks. The filter shall combine with the text query using logical AND.
- **REQ-2.3 (No search results message)**: When a search or filtered search returns zero matching tasks, the app shall display a friendly message containing 'No tasks found' and shall not display an error or crash.
- **REQ-2.4 (Blank search query)**: When the search query is empty or whitespace-only, the app shall apply no text filter and shall return all tasks that match the selected completion filter.
- **REQ-3.1 (Local SQLite persistence)**: The app shall store all tasks in a single local SQLite database file on the user's computer. Task data, including each task's priority, shall survive normal app restarts. The app shall not require or provide synchronisation between devices.
- **REQ-3.2 (Single-user operation without accounts)**: The app shall operate as a single-user personal app with no user accounts, login, logout, roles, or permissions. All tasks belong to the one local user.
- **REQ-4.1 (Invalid title error handling)**: When a create or edit operation receives an empty, whitespace-only, or longer-than-100-character title, the app shall reject the operation and display a short explanation. No task shall be created or modified by the rejected operation.
- **REQ-4.2 (Storage open failure handling)**: If the SQLite data file cannot be opened, the app shall display a clear error message and stop. It shall not create, overwrite, truncate, or delete the existing data file.
- **REQ-5.1 (No AI and no network calls)**: The app shall have no AI features and shall make no network calls. Task content, including task priority, shall never be sent to any external service.

### Non-functional requirements

- **NFR-1** [Performance]: Search over a database of up to 10,000 tasks returns and displays results within 1 second on a typical personal computer.
- **NFR-2** [Privacy/GDPR]: Zero outbound network connections and zero transmission of task content during all app operations.
- **NFR-3** [Security]: The SQLite data file is accessible only to the local OS user account running the app; no other user account has read/write access by default.
- **NFR-4** [Availability]: 100% of core task operations (create, list, edit, complete, delete, search) work without network connectivity.
- **NFR-5** [Usability]: All validation and storage error messages are displayed within 1 second of the triggering action and are no longer than 200 characters.
- **NFR-6** [Security]: On storage open failure, the existing SQLite file remains byte-for-byte unchanged (same checksum) after the app stops.
- **NFR-7** [Performance]: Priority-based ordering of the task list for up to 10,000 tasks is computed and displayed within 1 second on a typical personal computer.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Closed, offline system boundary with no external actors | The system boundary contains only the To-Do App; the single human actor is the local User. No AI service, no external API, no payment provider and no remote database is modelled as an actor, because REQ-5.1 and NFR-2 forbid network calls and any transmission of task content. | UR-5 and REQ-5.1 state the app has no AI features and makes no network calls, and NFR-2 requires zero outbound connections. Placing any external service inside or outside the boundary would contradict the approved requirements, so the boundary is deliberately closed and the only crossing is the human user. |
| AD-2 | Single local SQLite file behind a repository/adapter pair | All task data lives in one SQLite database file on the user's computer. Domain code talks to a TaskRepository interface, which declares the full persistence contract including open(), findAll(), findById(), save(), delete() and search(). SqliteTaskRepository implements that interface and is the only class that opens or touches the file. TaskRepository is a compile-time interface only and is therefore not deployed as an artifact: the deployed SqliteTaskRepository realizes it inside the ToDoApp process, and the deployment view records it as a non-deployed interface. | REQ-3.1 requires exactly one local SQLite file and survival across restarts, and REQ-3.2 forbids accounts and synchronisation. Isolating file access in one implementing class keeps the persistence rule in a single place and makes the storage-failure rule (REQ-4.2, NFR-6: file must stay byte-for-byte unchanged) enforceable without touching domain logic. Declaring open() on the interface means callers never depend on the concrete adapter, so the sequence diagram only uses operations the class diagram declares. Declaring the interface as non-deployed keeps the deployed artifact set (TaskCli, TaskService, SearchService, TitleValidator, SqliteTaskRepository) exactly aligned with the sequence lifelines and the component view, so Rule 2 holds without inventing a phantom artifact. |
| AD-3 | Validation in the service layer before any write | Title validation (non-blank, not whitespace-only, at most 100 characters) is performed by a TitleValidator invoked by TaskService before any repository write, for both create and edit. Priority validation (value in {Low, Normal, High}) is performed by TaskService before the same write. | REQ-1.1, REQ-1.3, REQ-1.6 and REQ-4.1 require rejected operations to leave stored data untouched. Validating before the write guarantees 'no task created or modified' and keeps the error message within the 1-second, 200-character usability limit of NFR-5. |
| AD-4 | Search executed in SQLite with case-insensitive substring matching plus status filter, blank query handled explicitly | Search is pushed down to SQLite as a case-insensitive substring match over title and description (LIKE with lower-cased operands) combined by AND with the completion-state filter. SearchService evaluates SearchQuery.isBlank() first: when the query is empty or whitespace-only the text predicate is dropped entirely and only the completion filter is applied, returning all tasks that match the selected filter (REQ-2.4); otherwise the substring predicate is applied together with the filter. Both branches are modelled as an explicit decision in the Activity Diagram ('SearchQuery.isBlank()?') and as an alt branch in the Sequence Diagram, and both delegate to TaskRepository.search(query). | REQ-2.1 requires partial-word, case-insensitive matching, REQ-2.2 requires AND-combination with the open/completed filter, and REQ-2.4 requires a blank query to return everything matching the filter. Doing this in the database keeps the whole result set on the local machine (NFR-2) and meets the 1-second budget for 10,000 tasks (NFR-1) without loading all rows into the UI. Making the blank-query case an explicit branch in both behavioural views keeps the guard identical to SearchQuery.isBlank() in the class model, so the behaviour diagrams and the domain model cannot drift apart. |
| AD-5 | Fail-stop on storage open failure and non-destructive write failure | If the SQLite file cannot be opened at app start, SqliteTaskRepository reports the failure, the app shows a clear error and stops; it never creates, truncates, overwrites or deletes the file. If a write fails during create, edit, toggle or delete, the app reports a short storage error and leaves the existing tasks unchanged, and the app remains usable. | REQ-4.2 and NFR-6 require the existing file to remain byte-for-byte unchanged (same checksum) after the app stops on open failure. A fail-stop policy with no fallback to an in-memory or new database is the only behaviour that satisfies that constraint and protects the user's only copy of their tasks. REQ-1.1, REQ-1.3 and REQ-4.1 require rejected operations to leave stored data untouched, so a failed write must not partially modify the task list; the activity and sequence diagrams therefore both branch on open failure at start and on write failure after any persistence attempt. |
| AD-6 | Thin CLI presentation layer delegating to services | TaskCli owns the menu for creating, editing, completing, deleting and searching tasks and only collects input and renders messages; it delegates startup to TaskService.start(), every command to TaskService and every search to SearchService, and holds no validation or persistence logic. TaskCli prompts for priority on create and edit and passes Normal when the user makes no choice. | Keeping presentation, validation and persistence separate means the title rule (REQ-1.1, REQ-4.1), the priority rule (REQ-1.6) and the storage rule (REQ-4.2) are enforced in exactly one place each, and the CLI can display the required short messages (NFR-5) without duplicating business conditions that the activity and sequence diagrams model. Routing startup through TaskService.start() means the CLI never talks to the repository directly, so the class diagram's associations are sufficient to explain every sequence message. |
| AD-7 | Use case extend relationships point from the optional behaviour to its base use case | Filter Tasks by Completion State and Show No Tasks Found Message extend Search Tasks, and Report Storage Failure extends View Task List; the dashed <<extend>> arrow always originates at the extending use case and terminates at the base use case. Mandatory behaviour (Validate Task Title, Set Task Priority, Order Task List by Priority, list refresh) is modelled with <<include>> from the base use case to the included use case. | REQ-2.2, REQ-2.3 and REQ-4.2 describe behaviour that conditionally augments a base flow, which is exactly UML extension semantics. Drawing the arrows in this direction keeps the use case view readable against the activity decision points (Results, DBOK, PriorityValid) and the sequence alt blocks, so the guards in Rule 1 line up with the use case relationships. |
| AD-8 | Startup orchestration owned by TaskService.start() | App startup is a service-layer operation: TaskCli calls TaskService.start(), which calls open() on the TaskRepository interface, which is realized by SqliteTaskRepository. The activity diagram models the same order (Start -> TaskService.start() -> open data file -> Data file opened?), and the sequence diagram shows the same call chain with the failure alt block. | REQ-4.2 and NFR-6 make open failure a first-class, fail-stop outcome that must be decided before any task is read or written. Putting the open call behind TaskService.start() keeps that decision in the service layer, gives the CLI a single entry point, and removes the direct TaskCli-to-TaskRepository dependency that previously had no counterpart in the class diagram. Declaring open() on the interface keeps the sequence diagram within the operations the class diagram declares. |
| AD-9 | Persisted task priority with Normal default and high-first ordering | Each Task carries exactly one TaskPriority value from the enumeration {Low, Normal, High}. TaskService.createTask and TaskService.editTask accept a TaskPriority argument; when the user does not choose one, TaskCli passes Normal. The priority is stored in the SQLite task row and survives restarts. TaskService.listTasks() returns tasks ordered High, then Normal, then Low, with a stable relative order inside each group; the ordering is recomputed from stored priority after every create, edit, delete and on startup. Priority is independent of TaskStatus and is never changed by toggleCompletion. | REQ-1.6 requires exactly one priority per task, a Normal default, create/edit selection, persistence across restarts, rejection of values outside the allowed set, and independence from completion state. REQ-1.7 and NFR-7 require high-before-normal-before-low ordering recomputed after every mutation and after restart within the 1-second budget. Keeping the ordering in the repository query (ORDER BY priority rank) and the default in the CLI-to-service call keeps the rule in one place and matches the activity diagram's Order action and the sequence diagram's ordered findAll() path. |

### Consistency audit

- Consistent: True
- Checks performed: 25
  - Mapped every system requirement (REQ-1.1 through REQ-5.1) to at least one use case and at least one activity or sequence path; all 15 requirements are realised.
  - Verified REQ-1.1/REQ-1.3/REQ-4.1 title validation is realised by UC8, the Activity 'Valid' decision, and the Sequence 'title invalid' alt block.
  - Verified REQ-1.6 priority attribute is realised by UC11, the Class Diagram TaskPriority enumeration and Task.priority, the Activity 'PriorityValid' decision, and the Sequence 'priority invalid' alt block.
  - Verified REQ-1.7 priority ordering is realised by UC12, the Activity 'Order' action, the Class Diagram TaskService.listTasks() note, and the Sequence ordered findAll() path.
  - Verified REQ-2.1/REQ-2.2 search and filter are realised by UC6/UC7, the Activity 'Search' action, and the Sequence SQL LIKE + status filter path.
  - Verified REQ-2.3 no-results is realised by UC9, the Activity 'Results'/'NoRes' branch, and the Sequence 'no matching tasks' alt.
  - Verified REQ-2.4 blank query is realised by the Activity 'SearchQuery.isBlank()?' decision and the Sequence 'query is blank or whitespace-only' alt.
  - Verified REQ-4.2 storage open failure is realised by UC10, the Activity 'DBOK'/'ErrDB'/'Stop' path, and the Sequence 'data file cannot be opened' alt.
  - Compared the title-validation guard across Activity ('Title non-blank, not whitespace-only, and <= 100 chars?'), State Machine ('create task with valid title and priority') and Sequence ('title invalid (blank, whitespace-only, or > 100 chars)') - they agree.
  - Compared the priority-validation guard across Activity ('Priority in {Low, Normal, High}?'), Sequence ('priority in {Low, Normal, High}?') and Class Diagram TaskPriority values Low, Normal, High - they agree word for word.
  - Compared the blank-query guard across Activity ('SearchQuery.isBlank()?'), Sequence ('query.isBlank()?') and Class Diagram (SearchQuery.isBlank()) - same predicate and semantics.
  - Compared the results guard across Activity ('Any matching tasks?') and Sequence ('no matching tasks') - both lead to the 'No tasks found' message.
  - Compared the storage-open guard across Activity ('Data file opened?') and Sequence ('data file cannot be opened') - both fail-stop without modifying the file.
  - Compared the write-failure guard across Activity ('Write succeeded?') and Sequence ('write fails') - both leave existing tasks unchanged and keep the app usable.
  - Verified every Sequence lifeline (TaskCli, TaskService, TitleValidator, TaskRepository, SqliteTaskRepository, SearchService) exists as a class/interface in the Class Diagram and as a component/interface in the Component Diagram.
  - Verified concrete components in the Component Diagram are deployed as artifacts in the Deployment Diagram; TaskRepository is explicitly recorded as a non-deployed compile-time interface.
  - Traced deployment data paths: the only edge leaving the process is local file I/O to todo.db; no network edge exists, so NFR-2 privacy and NFR-4 offline operation are respected.
  - Confirmed the SQLite file sits inside the desktop OS user account execution environment, matching NFR-3 local-account-only access.
  - Compared State Machine states Open and Completed word for word against the TaskStatus enumeration values Open and Completed - exact match.
  - Confirmed Task is the only domain entity with a lifecycle (status enumeration plus createdAt/updatedAt) and it is modelled in the State Machine Diagram; TaskPriority is recorded as orthogonal to lifecycle state.
  - Confirmed the single Use Case actor User appears as the UserLane swimlane in the Activity Diagram and as the actor User lifeline in the Sequence Diagram.
  - Verified unhappy paths exist for Activity decision points DBOK, Valid, PriorityValid, WriteOK, Blank, Results and Choice, and for Sequence alt blocks open failure, invalid title, invalid priority, write failure, blank query and no search results.
  - Verified the Sequence Diagram calls the declared operation search(query) on TaskRepository in both query branches, matching the Class Diagram signature.
  - Verified the Sequence Diagram calls createTask(title, description, priority) and save(Task(status = Open, priority = priority)), matching the Class Diagram signatures and the TaskPriority enumeration.
  - Deterministic structural checks re-run after the class diagram was aligned to the code.

Suggestions:
- Add explicit Sequence flows for edit, toggle, delete and the post-operation list refresh; currently only startup, create and search are sequenced, so those requirements are realised only via the Activity Diagram.
- Add task-selection steps for edit, toggle and delete in the Activity Diagram so the target task is explicitly identified before the write.
- Make the search data path explicit in the Activity Diagram by connecting the FilterOnly and Search actions to a Storage read, matching the Sequence SQL query path.
- Consider anchoring 'Report Storage Failure' to an explicit 'Open App/Startup' use case rather than 'View Task List', since REQ-4.2 triggers before the list can be viewed.
- Clarify or remove the duplicate title-validation responsibility between Task.isValidTitle and TitleValidator so the validation rule has one authoritative owner.
- Align the Component Diagram's TaskRepository operation list with the Class Diagram (findAll, findById) or note that the component view intentionally omits them.
- Show an explicit 'display task list' action in the Activity Diagram after ReadTasks, mirroring the Sequence 'show task list' message.
- Search results are not explicitly ordered by priority; REQ-1.7 only mandates the task list, but consider applying the same High/Normal/Low ordering to search results for consistency.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  User(["User"])
  subgraph SystemBoundary["To-Do App"]
    UC1(["Create Task"])
    UC2(["View Task List"])
    UC3(["Edit Task"])
    UC4(["Toggle Task Completion"])
    UC5(["Delete Task"])
    UC6(["Search Tasks"])
    UC7(["Filter Tasks by Completion State"])
    UC8(["Validate Task Title"])
    UC9(["Show No Tasks Found Message"])
    UC10(["Report Storage Failure"])
    UC11(["Set Task Priority"])
    UC12(["Order Task List by Priority"])
  end
  User --> UC1
  User --> UC2
  User --> UC3
  User --> UC4
  User --> UC5
  User --> UC6
  UC1 -.->|"<<include>>"| UC8
  UC3 -.->|"<<include>>"| UC8
  UC1 -.->|"<<include>>"| UC11
  UC3 -.->|"<<include>>"| UC11
  UC1 -.->|"<<include>>"| UC2
  UC3 -.->|"<<include>>"| UC2
  UC4 -.->|"<<include>>"| UC2
  UC5 -.->|"<<include>>"| UC2
  UC2 -.->|"<<include>>"| UC12
  UC7 -.->|"<<extend>>"| UC6
  UC9 -.->|"<<extend>>"| UC6
  UC10 -.->|"<<extend>>"| UC2
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  subgraph UserLane["User"]
    Start([Start])
    Menu["Open app and view task list"]
    Choice{"Which action?"}
    Input["Enter title, description, and priority (default Normal)"]
    Query["Enter search text and completion filter"]
    ReadMsg["Read message"]
    End([End])
  end
  subgraph SystemLane["System"]
    StartSvc["TaskService.start()"]
    OpenDB["Open SQLite data file via TaskRepository.open()"]
    DBOK{"Data file opened?"}
    ErrDB["Show clear storage error message"]
    Stop([Stop app without touching the file])
    Valid{"Title non-blank, not whitespace-only, and <= 100 chars?"}
    ErrTitle["Show short validation explanation"]
    PriorityValid{"Priority in {Low, Normal, High}?"}
    ErrPriority["Show short priority explanation"]
    WriteOK{"Write succeeded?"}
    ErrWrite["Show short storage error message; existing tasks unchanged"]
    Apply["Refresh displayed task list"]
    Order["Order tasks High, then Normal, then Low; stable within same priority"]
    Blank{"SearchQuery.isBlank()?"}
    FilterOnly["Skip text match: select all tasks matching the completion filter"]
    Search["Match query as case-insensitive substring in title or description, then apply completion filter"]
    Results{"Any matching tasks?"}
    NoRes["Show 'No tasks found' message"]
    Show["Display matching tasks"]
  end
  subgraph StorageLane["Storage (SQLite file)"]
    ReadTasks["Read all tasks"]
    WriteTask["Insert / update / delete task"]
  end
  Start --> StartSvc
  StartSvc --> OpenDB
  OpenDB --> DBOK
  DBOK -->|no| ErrDB
  ErrDB --> Stop
  DBOK -->|yes| ReadTasks
  ReadTasks --> Order
  Order --> Menu
  Menu --> Choice
  Choice -->|create or edit| Input
  Choice -->|toggle or delete| WriteTask
  Choice -->|search| Query
  Choice -->|exit| End
  Input --> Valid
  Valid -->|no| ErrTitle
  ErrTitle --> ReadMsg
  ReadMsg --> Menu
  Valid -->|yes| PriorityValid
  PriorityValid -->|no| ErrPriority
  ErrPriority --> ReadMsg
  PriorityValid -->|yes| WriteTask
  WriteTask --> WriteOK
  WriteOK -->|no| ErrWrite
  ErrWrite --> ReadMsg
  WriteOK -->|yes| Apply
  Apply --> Order
  Query --> Blank
  Blank -->|yes| FilterOnly
  Blank -->|no| Search
  FilterOnly --> Results
  Search --> Results
  Results -->|no| NoRes
  NoRes --> ReadMsg
  Results -->|yes| Show
  Show --> Menu
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class Task {
    +int id
    +String title
    +String description
    +TaskStatus status
    +TaskPriority priority
    +DateTime createdAt
    +DateTime updatedAt
    +isValidTitle(String title) bool
    +toggleStatus() void
  }
  class TaskStatus {
    <<enumeration>>
    Open
    Completed
  }
  class TaskPriority {
    <<enumeration>>
    Low
    Normal
    High
  }
  class StatusFilter {
    <<enumeration>>
    All
    OpenOnly
    CompletedOnly
  }
  class SearchQuery {
    +String text
    +StatusFilter filter
    +isBlank() bool
    +matches(Task task) bool
  }
  class TaskRepository {
    <<interface>>
    +open() bool
    +findAll() List~Task~
    +findById(int id) Task
    +save(Task task) Task
    +delete(int id) void
    +search(SearchQuery query) List~Task~
  }
  class SqliteTaskRepository {
    -String dbPath
    +open() bool
    +findAll() List~Task~
    +findById(int id) Task
    +save(Task task) Task
    +delete(int id) void
    +search(SearchQuery query) List~Task~
  }
  class TitleValidator {
    +validate(String title) ValidationResult
  }
  class TaskService {
    -TaskRepository repository
    -TitleValidator validator
    +start() void
    +createTask(String title, String description, TaskPriority priority) Task
    +editTask(int id, String title, String description, TaskPriority priority) Task
    +toggleCompletion(int id) Task
    +deleteTask(int id) void
    +listTasks() List~Task~
  }
  class SearchService {
    -TaskRepository repository
    +search(SearchQuery query) List~Task~
  }
  class TaskCli {
    +run() void
    +showMenu() void
    +promptForTask() void
    +promptForSearch() void
  }
  class ValidationResult {
    +is_valid
    +message
  }
  Task "1" --> "1" TaskStatus : has status
  Task "1" --> "1" TaskPriority : has priority
  SearchQuery "1" --> "1" StatusFilter : uses filter
  TaskRepository "1" --> "0..*" Task : persists
  SqliteTaskRepository ..|> TaskRepository : implements
  TaskService "1" --> "1" TaskRepository : writes through
  TaskService "1" --> "1" TitleValidator : validates titles with
  SearchService "1" --> "1" TaskRepository : queries
  TaskCli "1" --> "1" TaskService : delegates commands and startup to
  TaskCli "1" --> "1" SearchService : delegates searches to
  SearchQuery "1" ..> "0..*" Task : matches
  note for Task "priority defaults to Normal when not chosen"
  note for TaskService "listTasks() returns tasks ordered High, then Normal, then Low"
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
  %% entities: Task
  [*] --> Open : create task with valid title and priority
  Open --> Completed : mark completed
  Completed --> Open : mark open
  Open --> [*] : delete task
  Completed --> [*] : delete task
  note right of Open : Priority (Low, Normal, High) is orthogonal to status
  note right of Completed : Priority (Low, Normal, High) is orthogonal to status
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  actor User
  participant CLI as TaskCli
  participant TaskService
  participant Validator as TitleValidator
  participant Repository as TaskRepository
  participant SqliteRepo as SqliteTaskRepository
  participant SearchService

  User->>CLI: start app
  CLI->>TaskService: start()
  TaskService->>Repository: open()
  Repository->>SqliteRepo: open()
  alt data file cannot be opened
    SqliteRepo-->>Repository: StorageError
    Repository-->>TaskService: StorageError
    TaskService-->>CLI: StorageError
    CLI-->>User: show clear storage error message
    CLI->>CLI: stop app without modifying the file
  else data file opened
    SqliteRepo-->>Repository: opened
    Repository-->>TaskService: opened
    TaskService->>Repository: findAll()
    Repository->>SqliteRepo: SELECT tasks ORDER BY priority rank (High, Normal, Low)
    SqliteRepo-->>Repository: tasks ordered High, then Normal, then Low
    Repository-->>TaskService: ordered task list
    TaskService-->>CLI: ordered task list
    CLI-->>User: show task list ordered High, then Normal, then Low
  end

  User->>CLI: choose "create task" and submit title, description, and priority (default Normal)
  CLI->>TaskService: createTask(title, description, priority)
  TaskService->>Validator: validate(title)
  Validator-->>TaskService: valid or invalid
  alt title invalid (blank, whitespace-only, or > 100 chars)
    TaskService-->>CLI: ValidationError("Title must be 1-100 characters")
    CLI-->>User: show short explanation, no task saved
  else title valid
    TaskService->>TaskService: priority in {Low, Normal, High}?
    alt priority invalid
      TaskService-->>CLI: ValidationError("Priority must be Low, Normal, or High")
      CLI-->>User: show short explanation, no task saved
    else priority valid
      TaskService->>Repository: save(Task(status = Open, priority = priority))
      Repository->>SqliteRepo: save(task)
      SqliteRepo->>SqliteRepo: INSERT task row with priority
      alt write fails
        SqliteRepo-->>Repository: SQLite error
        Repository-->>TaskService: StorageError
        TaskService-->>CLI: StorageError
        CLI-->>User: show storage error message; existing tasks unchanged
      else write succeeds
        SqliteRepo-->>Repository: saved Task with new id
        Repository-->>TaskService: saved Task
        TaskService-->>CLI: saved Task
        CLI-->>User: refreshed list shows new open task with its priority, ordered High first
      end
    end
  end

  User->>CLI: choose "search" and submit query and completion filter
  CLI->>SearchService: search(SearchQuery)
  SearchService->>SearchService: query.isBlank()?
  alt query is blank or whitespace-only
    SearchService->>Repository: search(query) with text predicate dropped
    Repository->>SqliteRepo: search(query): SELECT rows WHERE status filter only
    SqliteRepo-->>Repository: rows matching the completion filter
    Repository-->>SearchService: List~Task~
  else query has text
    SearchService->>Repository: search(query)
    Repository->>SqliteRepo: search(query): SELECT rows WHERE lower(title/description) LIKE query AND status filter
    SqliteRepo-->>Repository: matching rows
    Repository-->>SearchService: List~Task~
  end
  alt no matching tasks
    SearchService-->>CLI: empty list
    CLI-->>User: show "No tasks found"
  else matches found
    SearchService-->>CLI: matching tasks
    CLI-->>User: display matching tasks
  end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  CLI["<<component>>\nTaskCli"]
  TaskService["<<component>>\nTaskService"]
  SearchService["<<component>>\nSearchService"]
  Validator["<<component>>\nTitleValidator"]
  Repo["<<interface>>\nTaskRepository\n+open()\n+search()\n+save()\n+delete()"]
  SqliteRepo["<<component>>\nSqliteTaskRepository"]
  Store[("SQLite data file\ntodo.db")]
  CLI -.->|"<<use>>"| TaskService
  CLI -.->|"<<use>>"| SearchService
  TaskService -.->|"<<use>>"| Validator
  TaskService -.->|"<<use>>"| Repo
  SearchService -.->|"<<use>>"| Repo
  SqliteRepo -.->|"implements"| Repo
  SqliteRepo -.->|"local file I/O: SQL statements and rows"| Store
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  subgraph PC["<<device>>\nUser Personal Computer"]
    subgraph OSUser["<<executionEnvironment>>\nDesktop OS user account"]
      subgraph AppProc["<<executionEnvironment>>\nToDoApp process"]
        CLIArt["<<artifact>>\nTaskCli"]
        SvcArt["<<artifact>>\nTaskService"]
        SearchArt["<<artifact>>\nSearchService"]
        ValidatorArt["<<artifact>>\nTitleValidator"]
        RepoArt["<<artifact>>\nSqliteTaskRepository"]
        RepoIface["<<interface>>\nTaskRepository\n(compile-time only, not deployed)"]
      end
      FileArt[("<<artifact>>\ntodo.db (single SQLite file)")]
    end
  end
  CLIArt -->|"in-process call: start() and task commands"| SvcArt
  CLIArt -->|"in-process call: search query and filter"| SearchArt
  SvcArt -->|"in-process call: validate title"| ValidatorArt
  SvcArt -->|"in-process call: open() and repository calls via TaskRepository"| RepoArt
  SearchArt -->|"in-process call: SQL SELECT with optional LIKE and status filter via TaskRepository"| RepoArt
  RepoArt -.->|"realizes"| RepoIface
  RepoArt -->|"local file I/O: SQLite pages (no network, no PII leaves the device)"| FileArt
```

---

_Design status: approved_
