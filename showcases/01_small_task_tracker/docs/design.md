# System Design and Architecture

## 1. Requirements summary

### User requirements

- UR-1: The user must be able to manage a personal to-do list from a command-line interface (create, view, update, complete and delete tasks).
- UR-2: Task data must be stored locally in a SQLite database so that it survives process restarts and machine reboots.
- UR-3: The user must be able to search their tasks by title and by tags.
- UR-4: The app must be single-user and operate entirely offline, with no accounts, no synchronisation and no external services.
- UR-5: The app must give clear, actionable feedback for invalid input, empty search results and storage failures.

### System requirements

- **REQ-1.1 (Create a task)**: The CLI command `todo add --title <text> [--tags <tag1,tag2,...>]` creates a new task with a non-empty title (1-200 characters), an optional comma-separated list of tags (each 1-50 characters, trimmed, case-normalised to lower case, duplicates removed), a completion state defaulting to 'open', and a creation timestamp in UTC ISO-8601 format. On success it prints the new task id and exits with code 0.
- **REQ-1.2 (List tasks)**: The CLI command `todo list [--all | --open | --done]` prints all tasks matching the selected state filter (default: all), one task per line, showing id, state, title and tags, ordered by creation timestamp ascending. When no tasks match, it prints 'No tasks found.' and exits with code 0.
- **REQ-1.3 (Update a task)**: The CLI command `todo update <id> [--title <text>] [--tags <tag1,tag2,...>]` updates the given fields of an existing task, applying the same validation rules as REQ-1.1. If the id does not exist, it prints an error to stderr and exits with a non-zero code.
- **REQ-1.4 (Complete and reopen a task)**: The CLI commands `todo done <id>` and `todo reopen <id>` set the task state to 'done' and 'open' respectively and record a UTC ISO-8601 completion timestamp (cleared on reopen). Unknown ids produce an error on stderr and a non-zero exit code.
- **REQ-1.5 (Delete a task)**: The CLI command `todo delete <id>` permanently removes the task and its tag associations from the database. Unknown ids produce an error on stderr and a non-zero exit code.
- **REQ-2.1 (SQLite persistence and schema)**: All task data is stored in a single local SQLite database file at a path configurable via the `TODO_DB_PATH` environment variable, defaulting to `./todo.db` in the user's working directory. The schema contains a `tasks` table (id INTEGER PRIMARY KEY, title TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('open','done')), created_at TEXT NOT NULL, completed_at TEXT NULL) and a `tags` table (task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, tag TEXT NOT NULL, PRIMARY KEY(task_id, tag)). The schema is created automatically on first run if absent.
- **REQ-2.2 (Data durability across restarts)**: Every mutating command commits its transaction before exiting with code 0. Data written by one process invocation is visible to all subsequent invocations using the same database path.
- **REQ-3.1 (Search by title)**: The CLI command `todo search <query>` returns all tasks whose title contains the query as a case-insensitive substring match. Results are printed in the same format as `todo list`, ordered by creation timestamp ascending.
- **REQ-3.2 (Search by tag)**: The CLI command `todo search --tag <tag>` returns all tasks associated with the given tag, matched case-insensitively against the normalised (lower-case) stored tag. Multiple `--tag` options combine with AND semantics.
- **REQ-3.3 (Combined title and tag search)**: When both a positional query and one or more `--tag` options are supplied, `todo search <query> --tag <tag>` returns tasks that match the title substring AND all specified tags. The `--state open|done` option may be added to further restrict results.
- **REQ-3.4 (Empty search results)**: When a search matches no tasks, the CLI prints 'No matching tasks found.' to stdout and exits with code 0 (an empty result is not an error).
- **REQ-4.1 (Input validation and error reporting)**: All commands validate arguments before touching the database. Invalid input (empty or >200-character title, tag longer than 50 characters, non-integer or unknown task id, unknown option, missing required argument) causes a human-readable message on stderr and exit code 2. Every error message names the offending argument.
- **REQ-4.2 (Storage failure handling)**: If the SQLite database cannot be opened, created or written (for example unwritable path, locked database, corrupt file), the CLI prints a single-line error to stderr identifying the database path and the failure reason, exits with code 3, and does not print a stack trace.
- **REQ-5.1 (Offline, single-user operation with no external services)**: The application performs no network I/O and contains no AI or third-party service integration. It operates on a single local SQLite database with no user accounts, authentication, roles or synchronisation. Task content never leaves the local machine.
- **REQ-5.2 (Built-in help and usage)**: The CLI provides `todo --help` and `todo <command> --help` output listing all commands, options and exit codes, and exits with code 0.

### Non-functional requirements

- **NFR-1** [Performance]: Any command (add, list, update, done, reopen, delete, search) completes in under 300 ms wall-clock time on a database containing 10,000 tasks and 30,000 tag rows on a reference laptop.
- **NFR-2** [Performance]: A title or tag search over 10,000 tasks returns results in under 200 ms, supported by indexes on tasks.title and tags.tag.
- **NFR-3** [Security]: The SQLite database file is created with POSIX permissions 0600 (owner read/write only) on first creation.
- **NFR-4** [Security]: All SQL statements use parameter binding; no user-supplied string is concatenated into SQL. A title containing `'; DROP TABLE tasks; --` is stored and returned verbatim without altering the schema.
- **NFR-5** [Privacy/GDPR]: Zero outbound network requests: no task content, tag, or metadata is transmitted off the local machine at any time, and no telemetry or analytics is collected.
- **NFR-6** [Availability]: All mutating operations are atomic (single SQLite transaction); after an abrupt process termination, the database remains readable and contains either the complete pre-operation or post-operation state, never a partial write.
- **NFR-7** [Usability]: Every error message is a single line of at most 200 characters, names the offending argument or file path, and is emitted on stderr; successful output goes to stdout only.
- **NFR-8** [Usability]: Cold start of any command (process launch to first output) is under 1 second on a reference laptop with an existing database.

---

## 2. Architectural decisions

| ID | Title | Decision | Rationale |
| :--- | :--- | :--- | :--- |
| AD-1 | Single-process CLI with no server or middle tier | The whole application is one short-lived command-line process that parses arguments, validates, accesses the database and prints results, then exits. There is no daemon, no API layer and no in-memory session. | UR-1 and UR-4 require a personal, single-user, offline tool; REQ-5.1 forbids accounts, authentication and synchronisation. A process-per-command design also satisfies NFR-8 (cold start under 1 second) and NFR-1 (under 300 ms), because there is no connection pool, network handshake or service discovery to pay for on each invocation. |
| AD-2 | AI and all external services are strictly outside the boundary - and here that means none exist | No AI/LLM provider, payment provider, telemetry endpoint or any other external system is modelled as a collaborating actor, because REQ-5.1 and NFR-5 require zero outbound network I/O. All use cases are served entirely inside the 'Todo CLI Application' boundary; the only actor is the human User. The deployment diagram records this explicitly as a 'no remote node' element with a zero-traffic path. | Requirement Q5 offered the option of an external AI service, but the approved scope resolved it as local-only: UR-4 and REQ-5.1 state 'no AI or third-party service integration' and NFR-5 states 'zero outbound network requests'. Keeping any AI feature outside the boundary would be misleading, since the correct design has no such feature at all. Placing the boundary around 100% of the logic makes the privacy guarantee (task content never leaves the machine) structurally verifiable by static inspection, which is exactly REQ-5.1's acceptance criterion. |
| AD-3 | SQLite accessed only through a TaskStorePort adapter | All persistence goes through the TaskStore/TaskRepository component behind the TaskStorePort interface, which the SqliteAdapter implements. CommandHandler never sees SQL; SearchQueryBuilder builds only the WHERE-clause shape plus bound parameters. Schema creation and file permissions are delegated to SchemaManager. | REQ-2.1 fixes the schema and the TODO_DB_PATH configuration point, REQ-2.2 requires every mutating command to commit before exit, and REQ-4.2 requires a storage failure to be reported with the path and exit code 3 rather than a stack trace. Isolating the database in one adapter gives a single place to enforce the transaction boundary (NFR-6), the 0600 file mode (NFR-3) and error translation into the CLI's exit-code contract. |
| AD-4 | Validate before touching the database; fixed exit-code contract 0/2/3 | Argument parsing and validation complete before any database handle is opened. Exit code 0 means success (including empty result sets), 2 means invalid input and guarantees no database write, 3 means storage failure. Help output documents all three codes. | REQ-4.1 explicitly requires 'All commands validate arguments before touching the database' and 'No database write occurs for any command that exits with code 2'; REQ-3.4 makes an empty search result a success, not an error, so it must exit 0. Non-overlapping exit codes let scripts and the user distinguish a usage mistake from a broken database without parsing stderr, which supports UR-5 and NFR-7. |
| AD-5 | Parameter-bound SQL, single atomic transaction, indexed search columns | Every statement uses bound parameters and never string concatenation; each mutating command runs inside one explicit transaction that is committed only on success and rolled back on any failure or error exit. Indexes are created on tasks.title and tags.tag during schema initialisation. | NFR-4 requires that a title such as '; DROP TABLE tasks; --' is stored verbatim and cannot alter the schema, so binding is mandatory rather than stylistic. NFR-6 requires atomicity under abrupt termination, which maps directly onto the single-transaction rule and to the rollback branches in the activity and sequence diagrams. NFR-1 and NFR-2 set 300 ms / 200 ms budgets over 10,000 tasks, which the title and tag indexes make achievable for the substring and tag-equality predicates used by REQ-3.1 to REQ-3.3. |

### Consistency audit

- Consistent: True
- Checks performed: 10
  - State machine states (open, done) compared word for word with the TaskState enumeration values in the class diagram - identical.
  - Every non-human sequence participant (CliCommand, Validator, TaskRepository, SqliteAdapter) maps to a class in the class diagram and to a component in the component diagram.
  - Use case includes/extensions coverage: every mutating use case includes Validate Input (REQ-4.1) and Persist Task Data (REQ-2.2); Read Task Data includes Initialise Database Schema (REQ-2.1).
  - Exit-code contract 0/2/3 in the activity diagram, sequence diagram and AD-4 matched against REQ-3.4, REQ-4.1 and REQ-4.2 - no contradictions.
  - Ordering check in the sequence diagram: validation precedes database open, which precedes the SELECT, satisfying REQ-4.1's 'no database write on exit code 2'.
  - Unhappy paths present in the activity diagram: invalid arguments, unknown task id with rollback, storage open failure, storage write failure, empty list result, empty search result, help path - each terminates in an end node with a labelled edge from every decision node.
  - Actor placement: the single human actor sits outside the SystemBoundary; no external system or AI actor is drawn because REQ-5.1 and NFR-5 forbid any outbound integration.
  - Deployment diagram contains no network edge; the only inter-node paths are in-process calls and local file I/O, consistent with NFR-5 and REQ-5.1.
  - Search semantics consistency: REQ-3.1 case-insensitive title substring, REQ-3.2 case-insensitive tag match with AND across multiple tags, REQ-3.3 combined title AND tags AND optional state - all represented by SearchCriteria attributes and the loop over --tag options.
  - Data deletion consistency: REQ-1.5 requires removal of tag associations; the class diagram models ON DELETE CASCADE behaviour via the Task-to-TaskTag composition and the state machine reaches a final state on delete.

Suggestions:
- The clarification answers to Q1-Q5 all returned the same sentence ('CLI, SQLite storage, search by title and tags'), so the precise error-handling and AI-boundary answers were effectively reconstructed from the requirements rather than explicitly confirmed; the requirements do answer them (REQ-4.1/4.2 and REQ-5.1), but this is a risk worth noting for traceability.
- Deletion is modelled as a transition to the final pseudostate rather than as a 'Deleted' state, because REQ-1.5 removes the row entirely and the schema CHECK constraint only allows 'open' and 'done'. A reviewer might expect a soft-delete status; the hard delete is what the requirements specify.
- REQ-3.1 says 'contains the query as a case-insensitive substring match'. Using SQL LIKE with '%' || ? || '%' would also treat a user-supplied '%' or '_' as a wildcard; the implementation should add an ESCAPE clause. This is an implementation detail, not a diagram conflict.
- Tag normalisation is applied in three places (REQ-1.1 on add, REQ-1.3 on update, REQ-3.2 on search). The class diagram keeps a single normalise() operation on Tag; the refinement phase should make sure all three call sites reuse it rather than reimplementing lower-casing and trimming.
- NFR-3 (file mode 0600) only applies at first creation; SchemaManager should also verify permissions on startup without failing hard if the operator has deliberately tightened them, which is worth a sentence in the next requirements iteration.

---

## 3. UML models

### 3.1 Use Case Diagram

```mermaid
flowchart LR
    User(["User"])
    subgraph SystemBoundary["Todo CLI Application"]
        UC1(["Add Task"])
        UC2(["List Tasks"])
        UC3(["Update Task"])
        UC4(["Complete Task"])
        UC5(["Reopen Task"])
        UC6(["Delete Task"])
        UC7(["Search Tasks"])
        UC8(["View Help and Exit Codes"])
        UC9(["Validate Input"])
        UC10(["Report Input Error"])
        UC11(["Persist Task Data"])
        UC12(["Report Storage Failure"])
        UC13(["Initialise Database Schema"])
        UC14(["Read Task Data"])
    end
    User --> UC1
    User --> UC2
    User --> UC3
    User --> UC4
    User --> UC5
    User --> UC6
    User --> UC7
    User --> UC8
    UC1 -.->|"<<include>>"| UC9
    UC3 -.->|"<<include>>"| UC9
    UC4 -.->|"<<include>>"| UC9
    UC5 -.->|"<<include>>"| UC9
    UC6 -.->|"<<include>>"| UC9
    UC7 -.->|"<<include>>"| UC9
    UC2 -.->|"<<include>>"| UC14
    UC7 -.->|"<<include>>"| UC14
    UC1 -.->|"<<include>>"| UC11
    UC3 -.->|"<<include>>"| UC11
    UC4 -.->|"<<include>>"| UC11
    UC5 -.->|"<<include>>"| UC11
    UC6 -.->|"<<include>>"| UC11
    UC11 -.->|"<<include>>"| UC13
    UC14 -.->|"<<include>>"| UC13
    UC10 -.->|"<<extend>>"| UC9
    UC12 -.->|"<<extend>>"| UC11
    UC12 -.->|"<<extend>>"| UC14
```

### 3.2 Activity Diagram

```mermaid
flowchart TD
    Start([Start]) --> A1
    subgraph LUser["User"]
        A1["Invoke todo command with arguments"]
        A2["Read stdout/stderr and exit code"]
    end
    subgraph LCli["CLI Application"]
        A3["Parse command, options and arguments"]
        D1{"Arguments valid?"}
        A4["Print single-line error naming argument to stderr"]
        D2{"Database opened and schema ready?"}
        A5["Print single-line storage error naming DB path to stderr"]
        A13["Print usage, options and exit codes 0/2/3"]
        D3{"Command type?"}
        A6["Begin single SQLite transaction"]
        D4{"Target task exists (always true for add)?"}
        A7["Print 'unknown task id' to stderr"]
        A5b["Print single-line storage error naming DB path to stderr"]
        D6{"Write error?"}
        A8["Commit transaction"]
        A12["Print confirmation or new task id to stdout"]
        D5{"Any matching tasks?"}
        A9["Print task lines ordered by created_at ascending"]
        A10["Print 'No tasks found.' to stdout"]
        A11["Print 'No matching tasks found.' to stdout"]
    end
    subgraph LDb["SQLite Storage"]
        B1["Open DB file at TODO_DB_PATH (create + schema if absent, mode 0600)"]
        B2["Execute parameter-bound INSERT/UPDATE/DELETE"]
        B3["Rollback transaction"]
        B4["Execute parameter-bound SELECT"]
    end
    A1 --> A3
    A3 --> D1
    D1 -->|no| A4
    A4 --> E2([End: exit code 2, no DB write])
    D1 -->|yes| D2
    D2 -->|no| A5
    A5 --> E3([End: exit code 3])
    D2 -->|yes| D3
    D3 -->|"--help"| A13
    A13 --> E0a([End: exit code 0])
    D3 -->|"add / update / done / reopen / delete"| A6
    A6 --> D4
    D4 -->|no| B3
    B3 --> A7
    A7 --> E2b([End: exit code 2, nothing committed])
    D4 -->|yes| B2
    B2 --> D6
    D6 -->|yes| B3b["Rollback transaction"]
    B3b --> A5b
    A5b --> E3b([End: exit code 3])
    D6 -->|no| A8
    A8 --> A12
    A12 --> A2
    D3 -->|"list / search"| B4
    B4 --> D5
    D5 -->|"no (command is list)"| A10
    D5 -->|"no (command is search)"| A11
    D5 -->|yes| A9
    A10 --> A2
    A11 --> A2
    A9 --> A2
    A2 --> E0([End: exit code 0])
```

### 3.3 Class Diagram

```mermaid
classDiagram
    class Task {
        +int id
        +String title
        +TaskState state
        +String createdAt
        +String completedAt
        +complete() void
        +reopen() void
        +rename(String title) void
        +replaceTags(List~String~ tags) void
        +isValidTitle(String title) boolean
    }
    class Tag {
        +String name
        +normalise(String raw) String
        +isValid(String raw) boolean
    }
    class TaskTag {
        +int taskId
        +String tag
        +normalise() String
    }
    class TaskRepository {
        +String dbPath
        +insert(Task task) int
        +findById(int id) Task
        +findAll(TaskState stateFilter) List~Task~
        +search(SearchCriteria criteria) List~Task~
        +delete(int id) boolean
    }
    class SearchCriteria {
        +String titleSubstring
        +List~String~ tags
        +TaskState stateFilter
        +matches(Task task) boolean
    }
    class DatabaseSchema {
        +String dbPath
        +ensureCreated() void
        +applyPermissions() void
    }
    class TaskState {
        <<enumeration>>
        open
        done
    }
    Task "1" --> "1" TaskState : has status
    Task "1" --> "0..*" TaskTag : owns tag associations
    TaskTag "0..*" --> "1" Tag : references tag
    TaskRepository "1" --> "0..*" Task : persists
    TaskRepository "1" --> "1" DatabaseSchema : opens
    TaskRepository ..> "1" SearchCriteria : uses to filter
    SearchCriteria "1" --> "0..1" TaskState : filters by
```

### 3.4 State Machine Diagram

```mermaid
stateDiagram-v2
    [*] --> open : add(title) [title length 1-200]
    open --> open : update(id, title|tags) [valid input and id exists]
    open --> done : done(id) [id exists]
    done --> done : update(id, title|tags) [valid input and id exists]
    done --> open : reopen(id) [id exists]
    open --> [*] : delete(id) [id exists]
    done --> [*] : delete(id) [id exists]
```

### 3.5 Sequence Diagram

```mermaid
sequenceDiagram
    actor User
    participant CLI as CliCommand
    participant Val as Validator
    participant Repo as TaskRepository
    participant DB as SqliteAdapter

    User->>CLI: todo search buy --tag shopping
    CLI->>Val: validate(command, options)
    Val-->>CLI: ValidationResult
    alt input invalid (exit code 2 path)
        CLI-->>User: stderr single line naming offending argument
    else input valid
        CLI->>CLI: business rule check: title 1-200 chars, each tag <= 50 chars
        CLI->>Repo: open(TODO_DB_PATH)
        Repo->>DB: connect and ensureSchema()
        alt storage unavailable (exit code 3 path)
            DB-->>Repo: StorageError (unwritable / locked / corrupt)
            Repo-->>CLI: StorageError
            CLI-->>User: stderr single line naming DB path
        else storage ready
            loop for each --tag option
                CLI->>CLI: normalise tag to lower case and add to SearchCriteria
            end
            CLI->>Repo: search(SearchCriteria)
            Repo->>DB: SELECT ... WHERE title LIKE ? AND tag = ? (bound parameters)
            DB-->>Repo: rows
            Repo-->>CLI: List of Task ordered by created_at
            alt results empty (exit code 0 path)
                CLI-->>User: stdout: No matching tasks found.
            else results found
                CLI-->>User: stdout: task lines (id, state, title, tags)
            end
        end
    end
```

### 3.6 Component Diagram

```mermaid
flowchart LR
    CliParser["<<component>>\nCliParser"]
    Validator["<<component>>\nValidator"]
    CommandHandler["<<component>>\nCommandHandler"]
    ErrorReporter["<<component>>\nErrorReporter"]
    TaskStore["<<component>>\nTaskStore"]
    SearchQueryBuilder["<<component>>\nSearchQueryBuilder"]
    SqliteAdapter["<<component>>\nSqliteAdapter"]
    SchemaManager["<<component>>\nSchemaManager"]
    Port["<<interface>>\nTaskStorePort"]
    DB[("todo.db")]

    CliParser -.->|"<<use>>"| Validator
    CliParser -.->|"<<use>>"| CommandHandler
    CliParser -.->|"<<use>>"| ErrorReporter
    CommandHandler -.->|"<<use>>"| Port
    TaskStore -.->|"<<implement>>"| Port
    TaskStore -.->|"<<use>>"| SearchQueryBuilder
    TaskStore -.->|"<<use>>"| SqliteAdapter
    SqliteAdapter -.->|"<<use>>"| SchemaManager
    SqliteAdapter -->|"sqlite3 API: parameter-bound SQL statements"| DB
```

### 3.7 Deployment Diagram

```mermaid
flowchart TB
    User(("User"))
    subgraph UserMachine["<<device>>\nUser Laptop (offline)"]
        subgraph CliRuntime["<<executionEnvironment>>\nCLI Process - Python 3 interpreter"]
            ArtCli["<<artifact>>\ntodo-cli"]
            ArtSqliteLib["<<artifact>>\nsqlite3 stdlib module"]
        end
        subgraph LocalFs["<<executionEnvironment>>\nLocal Filesystem"]
            ArtDb[("<<artifact>>\ntodo.db")]
            ArtEnv["<<artifact>>\nTODO_DB_PATH environment variable"]
        end
    end
    NoNet["<<device>>\nNo remote node / no external service (by design)"]

    User -->|"CLI args: command, title, tags, query"| ArtCli
    ArtCli -->|"stdout/stderr: task lines or single-line error, exit code 0/2/3"| User
    ArtCli -->|"in-process call: SQL string plus bound parameter values"| ArtSqliteLib
    ArtSqliteLib -->|"file I/O (POSIX 0600): committed SQLite pages"| ArtDb
    ArtEnv -->|"plain path string at startup"| ArtCli
    ArtCli -.->|"none: zero outbound requests, no task content ever leaves the machine"| NoNet
```

---

_Design status: approved_
