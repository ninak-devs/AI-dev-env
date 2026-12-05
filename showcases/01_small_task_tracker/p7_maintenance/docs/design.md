# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: The user must be able to manage a personal to-do list from a command-line interface (create, view, update, complete and delete tasks).
- UR-2: Task data must be stored locally in a SQLite database so that it survives process restarts and machine reboots.
- UR-3: The user must be able to search their tasks by title and by tags.
- UR-4: The app must be single-user and operate entirely offline, with no accounts, no synchronisation and no external services.
- UR-5: The app must give clear, actionable feedback for invalid input, empty search results and storage failures.
- UR-6: The user must be warned automatically, without asking for it, when open tasks are overdue, so that overdue work is not overlooked.

### System requirements

- **REQ-1.1 (Create a task)**: The CLI command `todo add --title <text> [--tags <tag1,tag2,...>] [--due <YYYY-MM-DD>]` creates a new task with a non-empty title (1-200 characters), an optional comma-separated list of tags (each 1-50 characters, trimmed, case-normalised to lower case, duplicates removed), an optional due date (see REQ-1.6), a completion state defaulting to 'open', and a creation timestamp in UTC ISO-8601 format. On success it prints the new task id and exits with code 0.
- **REQ-1.2 (List tasks)**: The CLI command `todo list [--all | --open | --done]` prints all tasks matching the selected state filter (default: all), one task per line, showing id, state, title, tags and due date (if any), ordered by creation timestamp ascending. When no tasks match, it prints 'No tasks found.' and exits with code 0. After printing its normal output, `todo list` also emits the automatic overdue warning described in REQ-3.5.
- **REQ-1.3 (Update a task)**: The CLI command `todo update <id> [--title <text>] [--tags <tag1,tag2,...>] [--due <YYYY-MM-DD> | --clear-due]` updates the given fields of an existing task, applying the same validation rules as REQ-1.1 and REQ-1.6. If the id does not exist, it prints an error to stderr and exits with a non-zero code.
- **REQ-1.4 (Complete and reopen a task)**: The CLI commands `todo done <id>` and `todo reopen <id>` set the task state to 'done' and 'open' respectively and record a UTC ISO-8601 completion timestamp (cleared on reopen). Unknown ids produce an error on stderr and a non-zero exit code.
- **REQ-1.5 (Delete a task)**: The CLI command `todo delete <id>` permanently removes the task and its tag associations from the database. Unknown ids produce an error on stderr and a non-zero exit code.
- **REQ-1.6 (Set and clear a due date)**: A task may carry an optional due date stored as a calendar date in `YYYY-MM-DD` format. It is set with `todo add --due <YYYY-MM-DD>` or `todo update <id> --due <YYYY-MM-DD>`, and cleared with `todo update <id> --clear-due`. The value must be a syntactically valid `YYYY-MM-DD` string representing a real calendar date; otherwise the command prints a human-readable error to stderr mentioning 'due', exits with code 2 and performs no database write. `--due` and `--clear-due` are mutually exclusive.
- **REQ-2.1 (SQLite persistence and schema)**: All task data is stored in a single local SQLite database file at a path configurable via the `TODO_DB_PATH` environment variable, defaulting to `./todo.db` in the user's working directory. The schema contains a `tasks` table (id INTEGER PRIMARY KEY, title TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('open','done')), created_at TEXT NOT NULL, completed_at TEXT NULL, due_date TEXT NULL) and a `tags` table (task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, tag TEXT NOT NULL, PRIMARY KEY(task_id, tag)). The schema is created automatically on first run if absent; if an existing database lacks the `due_date` column, it is added on startup without data loss.
- **REQ-2.2 (Data durability across restarts)**: Every mutating command commits its transaction before exiting with code 0. Data written by one process invocation is visible to all subsequent invocations using the same database path.
- **REQ-3.1 (Search by title)**: The CLI command `todo search <query>` returns all tasks whose title contains the query as a case-insensitive substring match. Results are printed in the same format as `todo list`, ordered by creation timestamp ascending. After printing its normal output, `todo search` also emits the automatic overdue warning described in REQ-3.5.
- **REQ-3.2 (Search by tag)**: The CLI command `todo search --tag <tag>` returns all tasks associated with the given tag, matched case-insensitively against the normalised (lower-case) stored tag. Multiple `--tag` options combine with AND semantics. After printing its normal output, `todo search` also emits the automatic overdue warning described in REQ-3.5.
- **REQ-3.3 (Combined title and tag search)**: When both a positional query and one or more `--tag` options are supplied, `todo search <query> --tag <tag>` returns tasks that match the title substring AND all specified tags. The `--state open|done` option may be added to further restrict results. After printing its normal output, `todo search` also emits the automatic overdue warning described in REQ-3.5.
- **REQ-3.4 (Empty search results)**: When a search matches no tasks, the CLI prints 'No matching tasks found.' to stdout and exits with code 0 (an empty result is not an error). The overdue warning of REQ-3.5 is still evaluated and emitted independently of whether the search matched anything.
- **REQ-3.5 (Automatic overdue warning on list and search)**: After producing its normal stdout output, every `todo list` invocation (with or without a state filter) and every `todo search` invocation (title query, `--tag`, combined, with or without `--state`) evaluates the overdue set: all tasks whose state is 'open' and whose due_date is not NULL and is strictly earlier than the current UTC calendar date. If the overdue set is non-empty, the CLI prints exactly one warning line to stderr of the form `Warning: <N> overdue task(s): <title1>; <title2>; ...`, where N is the count and the titles are listed ordered by due_date ascending, then created_at ascending. The warning is emitted without the user passing any flag, is never written to stdout, does not change the exit code (which remains 0 on success), and is not printed when the overdue set is empty. Tasks with state 'done' and tasks with a NULL due_date are never counted.
- **REQ-4.1 (Input validation and error reporting)**: All commands validate arguments before touching the database. Invalid input (empty or >200-character title, tag longer than 50 characters, malformed or impossible `--due` date, `--due` combined with `--clear-due`, non-integer or unknown task id, unknown option, missing required argument) causes a human-readable message on stderr and exit code 2. Every error message names the offending argument.
- **REQ-4.2 (Storage failure handling)**: If the SQLite database cannot be opened, created or written (for example unwritable path, locked database, corrupt file), the CLI prints a single-line error to stderr identifying the database path and the failure reason, exits with code 3, and does not print a stack trace.
- **REQ-5.1 (Offline, single-user operation with no external services)**: The application performs no network I/O and contains no AI or third-party service integration. It operates on a single local SQLite database with no user accounts, authentication, roles or synchronisation. Task content never leaves the local machine. The overdue warning is computed locally from the stored due dates and the system clock, with no external time service.
- **REQ-5.2 (Built-in help and usage)**: The CLI provides `todo --help` and `todo <command> --help` output listing all commands, options and exit codes, and exits with code 0. Help output documents the `--due` and `--clear-due` options and states that `list` and `search` automatically print an overdue warning to stderr.

### Non-functional requirements

- **NFR-1** [Performance]: Any command (add, list, update, done, reopen, delete, search) completes in under 300 ms wall-clock time on a database containing 10,000 tasks and 30,000 tag rows on a reference laptop, including the overdue check performed by list and search.
- **NFR-2** [Performance]: A title or tag search over 10,000 tasks returns results in under 200 ms, supported by indexes on tasks.title and tags.tag; the additional overdue query must not raise total command time above the NFR-1 budget.
- **NFR-3** [Security]: The SQLite database file is created with POSIX permissions 0600 (owner read/write only) on first creation.
- **NFR-4** [Security]: All SQL statements use parameter binding; no user-supplied string is concatenated into SQL. A title containing `'; DROP TABLE tasks; --` is stored and returned verbatim without altering the schema, including when it appears in the overdue warning.
- **NFR-5** [Privacy/GDPR]: Zero outbound network requests: no task content, tag, due date or metadata is transmitted off the local machine at any time, and no telemetry or analytics is collected.
- **NFR-6** [Availability]: All mutating operations are atomic (single SQLite transaction); after an abrupt process termination, the database remains readable and contains either the complete pre-operation or post-operation state, never a partial write.
- **NFR-7** [Usability]: Every error message is a single line of at most 200 characters, names the offending argument or file path, and is emitted on stderr; successful output goes to stdout only.
- **NFR-8** [Usability]: Cold start of any command (process launch to first output) is under 1 second on a reference laptop with an existing database.
- **NFR-9** [Usability]: The overdue warning is exactly one line on stderr, is never interleaved into stdout, does not alter stdout content, ordering or the exit code, and is emitted at most once per list or search invocation; when nothing is overdue, stderr stays empty.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Single-process, local-only CLI with no external or AI service in or outside the boundary | The system is one locally installed command-line executable. The use-case boundary contains only the CLI commands; the only actor outside the boundary is the local SQLite database file. No web server, cloud API, sync provider, telemetry endpoint or AI/LLM service is modelled, because none exists in the requirements. | UR-4, NFR-5 and NFR-3 demand zero outbound network requests, no telemetry and full offline usability. Placing any external service inside the boundary would create a runtime dependency that the requirements explicitly forbid. Because no AI or external decision service is involved, no confidence guard or human-review handover is required anywhere in the model. |
| AD-2 | SQLite file treated as an external system behind a repository/adapter | The SQLite database is drawn as an actor outside the use-case boundary and is reached only through TaskRepository and SQLiteAdapter components. All SQL is parameterised and the file is created with owner-only permissions (0600). | Keeping persistence outside the boundary isolates the domain rules (validation, hard delete, due-date handling, overdue derivation) from storage concerns and makes the privacy constraint auditable: there is exactly one data path, it is local file I/O, and NFR-4's parameterisation and NFR-3's permission requirements are enforced at that single adapter. It also keeps the CLI testable against an in-memory database. |
| AD-3 | Validate-before-persist with fail-fast exit codes 2 and 3 | Every command parses and validates its arguments (title 1-200 characters, each tag 1-50 characters, numeric and existing id, due date absent or a real YYYY-MM-DD calendar date, --due not combined with --clear-due) before any database statement is issued. Rejections print one line to stderr naming the offending argument and exit with code 2; storage failures print one line to stderr naming the database path and exit with code 3. In both cases the database is left unchanged. | REQ-4.1 fixes exit code 2 for invalid input and REQ-4.2 fixes exit code 3 for storage failures, and both require that no write occurs on a rejected command. NFR-7 requires single-line errors naming the offending argument or path. Ordering validation before the write also makes the sequence diagram's business argument visible: authorisation of input precedes any state change. The due date is validated in the same step so a malformed date can never reach the INSERT/UPDATE. |
| AD-4 | Hard delete with no confirmation prompt and no recovery artefacts | Deletion is a physical DELETE of the row, executed directly by `todo delete <id>` with no interactive confirmation and no --yes flag. The schema carries no deleted/archived/trashed column, no trash table, no undo command and no export of removed rows; tag rows are removed by ON DELETE CASCADE. | REQ-1.5 specifies `todo delete <id>` as a single non-interactive command that permanently removes the task and its tag associations, and its acceptance criteria require that no table, column or file retains the deleted title or tags. This is why the state machine reaches a final state on delete instead of entering a 'deleted' status, and why TaskStatus contains only open and done. |
| AD-5 | Case-insensitive substring search over title and tags, executed in SQLite with AND-combined filters | Search is implemented as a single parameterised query using case-insensitive LIKE over tasks.title and tags.tag, combined with an optional state predicate under logical AND, returning an empty result set that the CLI renders as 'No matching tasks found.' with exit code 0. No priority, full-text or fuzzy matching is modelled, because the requirements define none. | REQ-3.1, REQ-3.2 and REQ-3.3 require partial, case-insensitive matching over title and tags only, AND semantics across filters, and a clean distinction between 'no matches' and an error. Pushing the predicate into SQLite keeps the 10,000-task search inside NFR-2's 200 ms budget and avoids loading the table into the CLI process. |
| AD-6 | Due date stored as a nullable ISO-8601 date; overdue is derived at query time, never stored | Task carries a nullable dueDate attribute persisted as an ISO-8601 date string (YYYY-MM-DD) in the tasks.due_date column. Overdue is not a column, not an enum value and not a state: it is computed as due_date IS NOT NULL AND due_date < today AND state = 'open', both in the SQL predicate behind TaskRepository.findOverdue and in Task.isOverdue(today) for display. No background scheduler, timer, notification or reminder process is introduced. | A stored overdue flag would go stale the moment the clock passes midnight without a writer, and a scheduler would need a daemon that the single-process CLI does not have and that NFR-5's offline, dependency-free constraint discourages. Deriving the condition keeps the database the single source of truth, keeps TaskStatus at exactly {open, done} so Rule 4 (state/enum word-for-word match) still holds, and keeps the overdue query on the same local, parameterised, network-free data path as search (NFR-4, NFR-5). ISO-8601 text sorts lexicographically in SQLite, so the comparison needs no date parsing in the query and stays inside the NFR-1/NFR-2 budgets. |
| AD-7 | Automatic overdue warning on list and search, emitted to stderr with no flag | After producing its normal stdout output, every `todo list` and every `todo search` invocation calls the existing TaskService.listOverdue(today) and, when the returned set is non-empty, writes exactly one line to stderr of the form `Warning: <N> overdue task(s): <title1>; <title2>; ...`, ordered by due_date ascending then created_at ascending. There is no --overdue flag and no separate overdue command; the warning never touches stdout, never changes the exit code, is emitted at most once per invocation, and is suppressed entirely when the set is empty or when the command fails with exit code 3. | UR-6 and REQ-3.5 require the warning to be automatic, so modelling it as a user-invoked use case or a `list --overdue` option would contradict the requirement and would also make the warning easy to miss. Reusing TaskService.listOverdue keeps the public API unchanged (CR-1 declares no API changes) and keeps the overdue predicate on the same parameterised, local, network-free path as search. Writing to stderr rather than stdout preserves NFR-9's guarantee that stdout content and ordering are identical whether or not the warning fires, and keeps the exit code at 0 so scripts are unaffected. |

### Consistency audit

- Consistent: True
- Checks performed: 10
  - Rule 1 (Guards): the input guard 'title 1-200 chars AND each tag 1-50 chars AND id numeric AND due_date absent or a real YYYY-MM-DD AND --due not combined with --clear-due' is stated identically in the activity diagram's input-validity decision, the state machine's add/update transitions and the sequence diagram's Flow 1 alt block. The overdue guard 'due_date IS NOT NULL AND due_date < today AND state = open' is word-for-word identical in the activity diagram's overdue query node, the state machine note, the sequence diagram's listOverdue SELECT and AD-6/AD-7.
  - Rule 2 (Participants): every sequence lifeline (CommandParser, InputValidator, TaskService, TaskRepository, SQLiteDatabase) exists as a component in the component diagram (SQLiteDatabase realised by SQLiteAdapter); the todo-cli executable and todo.db are deployed as artefacts on the Laptop device in the deployment diagram, and no lifeline is left undeployed.
  - Rule 3 (Boundary and data protection): due_date, title, tags and state travel only on the local file-I/O path (ART1 -> ART2) and never cross the device boundary; the 'No Remote Node' path is labelled as carrying no protocol and no data, satisfying NFR-5. The overdue warning is rendered locally from stored due dates and the system clock, so no PII leaves the machine and no external time service is contacted.
  - Rule 4 (State/Enum): the state machine contains exactly the states open and done, matching the TaskStatus enumeration word for word and the schema CHECK(state IN ('open','done')). Overdue was deliberately NOT added as a state or enum value; it is documented as a derived condition in a state-machine note and in AD-6.
  - Rule 5 (Actors): the single actor User appears as the User lane in the activity diagram and as the `actor User` lifeline in the sequence diagram; the external SQLite Database actor appears as the DBLane in the activity diagram and as the SQLiteDatabase lifeline in the sequence diagram.
  - Change propagation (CR-1): the former user-invoked 'List Overdue Tasks' use case and the `list --overdue` option were removed. The capability is now UC12 'Warn About Overdue Tasks', which extends List Tasks and Search Tasks (automatic, no actor association), appears as the post-output warning branch in the activity diagram, as TaskService.listOverdue / TaskRepository.findOverdue in the class diagram, and as the trailing listOverdue call in sequence Flows 2 and 3.
  - Class vs. requirements: the non-required Priority enumeration and all priority filters were removed from the class, activity and sequence diagrams, since the approved requirements define search over title and tags only; Task.dueDate is nullable so `todo add` still works without --due; no deleted/archived column was introduced, preserving REQ-1.5.
  - Activity: every decision node has all outgoing edges labelled; the unhappy paths covered are invalid input (including a malformed due date and mutually exclusive --due/--clear-due), non-existent id, empty result set, storage failure (exit code 3) and an empty overdue set, and every branch reaches an end node.
  - Sequence: requests use ->> and responses -->>; alt blocks cover invalid input, zero rows, task-not-found and the empty/non-empty overdue set; the warning is shown as a stderr-only response that leaves the exit code at 0, matching REQ-3.5 and NFR-9.
  - Deployment: every communication path is labelled with both mechanism and the concrete data crossing it, including due_date in the SQLite file-I/O label and the overdue warning in the shell invocation label.

Suggestions:
- Overdue is intentionally modelled as a derived condition rather than a state or enum value. Adding an Overdue state would either break Rule 4 (states must match TaskStatus word for word) or force a stored overdue flag that goes stale at midnight without a writer. If a persisted overdue flag is ever required, TaskStatus, the state machine and the schema must change together.
- The activity diagram merges the write commands into one 'execute parameterised SQL write' step to stay readable; the per-command difference (add needs no existing id) is preserved by the 'operation needs an existing id?' decision node, and the due-date handling is stated once in that step's label.
- Tag is modelled as its own class with its own table. A denormalised comma-separated tags column would also satisfy REQ-2.1, but would make the tag substring search and any future index harder; the normalised form is preferred.
- Search uses LIKE '%query%', which cannot use a B-tree index. For 10,000 rows this stays well inside NFR-2, but SQLite FTS5 is the fallback if the 200 ms budget is ever missed. The overdue predicate can use a plain index on (state, due_date) if the table grows.
- The sequence diagram shows the delete flow without a confirmation prompt, matching REQ-1.5's non-interactive `todo delete <id>`; if a confirmation is ever reintroduced it must be added to the activity diagram, the sequence diagram and AD-4 together.
- SQLite's default LIKE is case-insensitive for ASCII only. The adapter should apply NOCASE collation or normalise both sides so that REQ-3.1's case-insensitivity holds for non-ASCII titles; this is an implementation note, not a contradiction in the model.
- 'Today' for the overdue comparison is the machine's local calendar date, computed once per invocation so a single listing is internally consistent even if the clock crosses midnight mid-command.
- The overdue warning is emitted after the normal output rather than before it, so a caller that pipes stdout still receives complete results before any stderr text; this ordering is a deliberate choice and is not observable in the exit code.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
  User(["User"])
  DB(["SQLite Database\n(local file, external system)"])
  subgraph SystemBoundary["Local To-Do CLI"]
    UC1(["Create Task"])
    UC2(["List Tasks"])
    UC3(["Update Task"])
    UC4(["Mark Task Done"])
    UC5(["Reopen Task"])
    UC6(["Delete Task"])
    UC7(["Search Tasks"])
    UC8(["Validate Input"])
    UC9(["Access Task Data"])
    UC10(["Report No Matches"])
    UC11(["Show Help"])
    UC12(["Warn About Overdue Tasks"])
  end
  User --> UC1
  User --> UC2
  User --> UC3
  User --> UC4
  User --> UC5
  User --> UC6
  User --> UC7
  User --> UC11
  UC1 -.->|"<<include>>"| UC8
  UC3 -.->|"<<include>>"| UC8
  UC4 -.->|"<<include>>"| UC8
  UC5 -.->|"<<include>>"| UC8
  UC6 -.->|"<<include>>"| UC8
  UC1 -.->|"<<include>>"| UC9
  UC2 -.->|"<<include>>"| UC9
  UC3 -.->|"<<include>>"| UC9
  UC4 -.->|"<<include>>"| UC9
  UC5 -.->|"<<include>>"| UC9
  UC6 -.->|"<<include>>"| UC9
  UC7 -.->|"<<include>>"| UC9
  UC12 -.->|"<<include>>"| UC9
  UC2 -.->|"<<extend>>"| UC10
  UC7 -.->|"<<extend>>"| UC10
  UC12 -.->|"<<extend>>"| UC2
  UC12 -.->|"<<extend>>"| UC7
  UC9 --> DB
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
  subgraph UserLane["User"]
    S([Start]) --> C1["Enter subcommand and options\n(add | list | update | done | reopen | delete | search)"]
    C1 --> C2["Submit command"]
  end
  subgraph SystemLane["CLI / System"]
    C2 --> V1{"Input valid?\n(title 1-200 chars, each tag 1-50 chars,\nid numeric, due date YYYY-MM-DD or absent,\n--due not combined with --clear-due)"}
    V1 -->|no| ERR["Print single-line error to stderr\nnaming the offending argument"]
    ERR --> E2([End: exit code 2, database unchanged])
    V1 -->|yes| NEED{"Operation needs an existing id?\n(update | done | reopen | delete)"}
    NEED -->|yes| D1{"Task id exists?"}
    D1 -->|no| ERR2["Print 'task <id> not found' to stderr"]
    ERR2 --> E3([End: exit code 2, database unchanged])
    D1 -->|yes| OP{"Which operation?"}
    NEED -->|no| OP
    OP -->|"add / update / done / reopen / delete"| W["Execute parameterised SQL write\n(due_date stored as YYYY-MM-DD or NULL)"]
    OP -->|"list / search"| Q["Build parameterised query\ntitle substring AND every --tag AND optional --state"]
    OV["Build parameterised overdue query\ndue_date IS NOT NULL AND due_date < today AND state = 'open'"]
  end
  subgraph DBLane["SQLite Database"]
    W --> DBW[("Insert / update / delete row")]
    Q --> DBR[("Read matching rows")]
    OV --> DBO[("Read overdue rows")]
  end
  DBW --> SFW{"Storage error?"}
  SFW -->|yes| ERR3["Print single-line error to stderr\nnaming the database path and the reason"]
  ERR3 --> E8([End: exit code 3, no overdue warning])
  SFW -->|no| OK["Print result line(s) to stdout\n(id, state, title, tags, due date)"]
  DBR --> SFR{"Storage error?"}
  SFR -->|yes| ERR3
  SFR -->|no| R1{"Any rows matched?"}
  R1 -->|no| NF["Print 'No tasks found.' (list)\nor 'No matching tasks found.' (search) to stdout"]
  R1 -->|yes| OK
  NF --> WARN{"Command is list or search?"}
  OK --> WARN
  WARN -->|no| E5([End: exit code 0])
  WARN -->|yes| OV
  DBO --> OVE{"Overdue read succeeded?"}
  OVE -->|no| ERR3
  OVE -->|yes| OVQ{"Overdue set non-empty?"}
  OVQ -->|no| E6([End: exit code 0, stderr empty])
  OVQ -->|yes| OVL["Print exactly one line to stderr:\nWarning: N overdue task(s): title1; title2; ...\nordered by due_date, then created_at"]
  OVL --> E7([End: exit code 0])
```

### 3.3 Class Diagram

```mermaid
classDiagram
  class Task {
    +int id
    +String title
    +String dueDate
    +String createdAt
    +String completedAt
    +create(title, tags, dueDate) Task
    +markDone() void
    +reopen() void
    +isOverdue(today) bool
    +delete()
    +edit(title, priority, tags, dueDate)
  }
  class Tag {
    +String name
    +normalise() String
  }
  class TaskStatus {
    <<enumeration>>
    open
    done
  }
  class SearchCriteria {
    +String query
    +List~String~ tags
    +matches(Task) bool
  }
  class TaskRepository {
    +insert(Task) int
    +update(Task) void
    +deleteById(int) void
    +findById(int) Task
    +findAll(SearchCriteria) List~Task~
    +search(SearchCriteria) List~Task~
    +findOverdue(date) List~Task~
  }
  class TaskService {
    +repository
    +createTask(title, tags, dueDate)
    +updateTask(task_id, title, tags, dueDate)
    +markDone(task_id)
    +reopen(task_id)
    +deleteTask(task_id)
    +getTask(task_id)
    +listTasks(criteria)
    +search(criteria)
    +listOverdue(today)
  }
  class Priority {
    <<enumeration>>
    low
    medium
    high
  }
  Task "1" --> "0..*" Tag : labelled with
  Task "0..*" --> "1" TaskStatus : has state
  TaskRepository "1" --> "0..*" Task : persists
  SearchCriteria "1" --> "0..*" Task : filters
  Task ..> SearchCriteria : matched by
```

### 3.4 State Machine Diagram

```mermaid
%% entities: Task
stateDiagram-v2
  [*] --> open : add [title 1-200 chars AND tags valid AND due_date absent or YYYY-MM-DD]
  open --> done : done [task id exists]
  done --> done : done [already done, no duplicate row]
  done --> open : reopen [task id exists]
  open --> open : update [task id exists AND fields valid]
  done --> done : update [task id exists AND fields valid]
  open --> [*] : delete [task id exists, row removed]
  done --> [*] : delete [task id exists, row removed]
  note right of open
    Overdue is a derived condition, not a state:
    due_date IS NOT NULL AND due_date < today AND state = 'open'.
    TaskStatus therefore stays exactly {open, done};
    no overdue state and no stored overdue flag exist.
    The warning is emitted by list and search, never by a state change.
  end note
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
  actor User
  participant CLI as CommandParser
  participant Val as InputValidator
  participant Svc as TaskService
  participant Repo as TaskRepository
  participant DB as SQLiteDatabase

  Note over User,DB: Flow 1 - create a task (validation strictly before persistence)
  User->>CLI: todo add --title "Buy milk" --tags shopping,home --due 2030-01-31
  CLI->>Val: validate(title, tags, dueDate)
  alt title empty or >200 chars, tag >50 chars, or dueDate not a real YYYY-MM-DD
    Val-->>CLI: ValidationError
    CLI-->>User: stderr single-line error naming the argument, exit code 2
  else input valid
    Val-->>CLI: ok
    CLI->>Svc: createTask(title, tags, dueDate)
    Svc->>Repo: insert(Task)
    Repo->>DB: INSERT (parameterised, due_date as YYYY-MM-DD text or NULL)
    DB-->>Repo: newId
    Repo-->>Svc: Task(id, state=open, dueDate)
    Svc-->>CLI: Task
    CLI-->>User: stdout "1", exit code 0
  end

  Note over User,DB: Flow 2 - list tasks, then the automatic overdue warning
  User->>CLI: todo list --open
  CLI->>Val: validate(filters)
  Val-->>CLI: ok
  CLI->>Svc: listTasks(criteria)
  Svc->>Repo: findAll(criteria)
  Repo->>DB: SELECT ... WHERE state = ? ORDER BY created_at ASC (parameterised)
  DB-->>Repo: rows
  Repo-->>Svc: List<Task>
  Svc-->>CLI: List<Task>
  CLI-->>User: stdout task lines (or "No tasks found."), exit code 0
  CLI->>Svc: listOverdue(today)
  Svc->>Repo: findOverdue(today)
  Repo->>DB: SELECT ... WHERE due_date IS NOT NULL AND due_date < ? AND state = 'open' (parameterised)
  DB-->>Repo: rows
  Repo-->>Svc: List<Task>
  Svc-->>CLI: List<Task>
  alt overdue set empty
    CLI-->>User: nothing written to stderr
  else one or more overdue tasks
    CLI-->>User: stderr "Warning: N overdue task(s): title1; title2; ..." ordered by due_date, then created_at
  end

  Note over User,DB: Flow 3 - search by title and tag, then the same automatic warning
  User->>CLI: todo search milk --tag shopping --state open
  CLI->>Val: validate(query, tags, state)
  Val-->>CLI: ok
  CLI->>Svc: search(criteria)
  Svc->>Repo: search(criteria)
  Repo->>DB: SELECT ... WHERE title LIKE ? AND tag IN (...) AND state = ? (parameterised)
  DB-->>Repo: rows
  Repo-->>Svc: List<Task>
  Svc-->>CLI: List<Task>
  alt zero rows
    CLI-->>User: stdout "No matching tasks found.", exit code 0
  else one or more rows
    CLI-->>User: stdout one line per task, exit code 0
  end
  CLI->>Svc: listOverdue(today)
  Svc->>Repo: findOverdue(today)
  Repo->>DB: SELECT ... WHERE due_date IS NOT NULL AND due_date < ? AND state = 'open' (parameterised)
  DB-->>Repo: rows
  Repo-->>Svc: List<Task>
  Svc-->>CLI: List<Task>
  alt overdue set empty
    CLI-->>User: nothing written to stderr
  else one or more overdue tasks
    CLI-->>User: stderr "Warning: N overdue task(s): title1; title2; ..." ordered by due_date, then created_at
  end

  Note over User,DB: Flow 4 - delete a task permanently
  User->>CLI: todo delete 1
  CLI->>Val: validateId(1)
  Val-->>CLI: ok
  CLI->>Svc: deleteTask(1)
  Svc->>Repo: findById(1)
  Repo->>DB: SELECT ... WHERE id = ? (parameterised)
  DB-->>Repo: row
  alt task not found
    Repo-->>Svc: null
    Svc-->>CLI: NotFound
    CLI-->>User: stderr "task 1 not found", exit code 2
  else task found
    Svc->>Repo: deleteById(1)
    Repo->>DB: DELETE FROM tasks WHERE id = ? (tag rows removed by ON DELETE CASCADE)
    DB-->>Repo: 1 row removed
    Repo-->>Svc: ok
    Svc-->>CLI: ok
    CLI-->>User: stdout "deleted", exit code 0
  end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
  User(["User"])
  subgraph App["<<component>>\nTodoCLI Application"]
    CP["<<component>>\nCommandParser"]
    VAL["<<component>>\nInputValidator"]
    SVC["<<component>>\nTaskService"]
    REPO["<<component>>\nTaskRepository"]
    FMT["<<component>>\nOutputFormatter"]
    SCH["<<component>>\nSchemaInitializer"]
  end
  ADP["<<component>>\nSQLiteAdapter"]
  DB[("todo.db\nSQLite file, mode 0600")]
  User -->|"argv, exit code"| CP
  CP -.->|"<<use>>"| VAL
  CP -.->|"<<use>>"| SVC
  CP -.->|"<<use>>"| FMT
  SVC -.->|"<<use>>"| REPO
  REPO -.->|"<<use>>"| ADP
  SCH -.->|"<<use>>"| ADP
  ADP -->|"parameterised SQL statements (incl. due_date, overdue predicate)"| DB
  FMT -->|"stdout task lines; stderr overdue warning line"| User
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
  subgraph Laptop["<<device>>\nUser Laptop (Linux / macOS / Windows)"]
    subgraph Shell["<<executionEnvironment>>\nUser Shell (TTY)"]
      ART1["<<artifact>>\ntodo-cli executable"]
    end
    subgraph FS["<<executionEnvironment>>\nLocal File System (POSIX mode 0600)"]
      ART2["<<artifact>>\ntodo.db (SQLite database file, incl. due_date column)"]
    end
  end
  NET["<<device>>\nNo Remote Node\n(no server, no cloud, no AI service, no scheduler)"]
  Shell -->|"CLI invocation: argv, stdout, stderr (incl. overdue warning), exit code (no PII leaves the device)"| ART1
  ART1 -->|"SQLite file I/O: parameterised SQL rows (title, tags, state, due_date, created_at, completed_at)"| ART2
  ART1 -.->|"none: no protocol, no data crosses the device boundary"| NET
```

---

_Design status: approved_
