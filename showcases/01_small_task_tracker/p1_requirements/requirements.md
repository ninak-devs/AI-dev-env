# Requirements

## Raw description

A small to-do app to manage and search tasks.

## User requirements

- UR-1: The user must be able to manage a personal to-do list from a command-line interface (create, view, update, complete and delete tasks).
- UR-2: Task data must be stored locally in a SQLite database so that it survives process restarts and machine reboots.
- UR-3: The user must be able to search their tasks by title and by tags.
- UR-4: The app must be single-user and operate entirely offline, with no accounts, no synchronisation and no external services.
- UR-5: The app must give clear, actionable feedback for invalid input, empty search results and storage failures.

## System requirements

### REQ-1.1 - Create a task

Refines: UR-1

The CLI command `todo add --title <text> [--tags <tag1,tag2,...>]` creates a new task with a non-empty title (1-200 characters), an optional comma-separated list of tags (each 1-50 characters, trimmed, case-normalised to lower case, duplicates removed), a completion state defaulting to 'open', and a creation timestamp in UTC ISO-8601 format. On success it prints the new task id and exits with code 0.

Acceptance criteria:
- Running `todo add --title "Buy milk" --tags shopping,home` exits with code 0 and prints the new task id.
- The created task is retrievable via `todo list` with title 'Buy milk', tags ['shopping','home'], state 'open' and a UTC ISO-8601 created_at value.
- Running `todo add --title ""` exits with a non-zero code and prints an error to stderr; no row is inserted.
- Running `todo add --title "<201 characters>"` exits with a non-zero code and prints an error to stderr; no row is inserted.
- Running `todo add --title "X" --tags "Home,home,HOME"` stores exactly one tag 'home'.

### REQ-1.2 - List tasks

Refines: UR-1

The CLI command `todo list [--all | --open | --done]` prints all tasks matching the selected state filter (default: all), one task per line, showing id, state, title and tags, ordered by creation timestamp ascending. When no tasks match, it prints 'No tasks found.' and exits with code 0.

Acceptance criteria:
- With three tasks (two open, one done), `todo list --open` prints exactly the two open tasks and exits with code 0.
- `todo list` on an empty database prints 'No tasks found.' and exits with code 0.
- Output lines are ordered by creation timestamp ascending.
- Each printed line contains the task id, state, title and tags.

### REQ-1.3 - Update a task

Refines: UR-1

The CLI command `todo update <id> [--title <text>] [--tags <tag1,tag2,...>]` updates the given fields of an existing task, applying the same validation rules as REQ-1.1. If the id does not exist, it prints an error to stderr and exits with a non-zero code.

Acceptance criteria:
- `todo update 1 --title "Buy oat milk"` changes the title of task 1 and exits with code 0; the new title is returned by `todo list`.
- `todo update 1 --tags "errands"` replaces the tag set of task 1 with ['errands'].
- `todo update 999 --title "X"` exits with a non-zero code and prints an error to stderr.
- `todo update 1 --title ""` exits with a non-zero code and leaves the stored title unchanged.

### REQ-1.4 - Complete and reopen a task

Refines: UR-1

The CLI commands `todo done <id>` and `todo reopen <id>` set the task state to 'done' and 'open' respectively and record a UTC ISO-8601 completion timestamp (cleared on reopen). Unknown ids produce an error on stderr and a non-zero exit code.

Acceptance criteria:
- `todo done 1` sets task 1 state to 'done' and records a non-null completed_at timestamp; exit code 0.
- `todo reopen 1` sets task 1 state to 'open' and clears completed_at; exit code 0.
- `todo done 999` exits with a non-zero code and prints an error to stderr.
- `todo list --done` after `todo done 1` includes task 1.

### REQ-1.5 - Delete a task

Refines: UR-1

The CLI command `todo delete <id>` permanently removes the task and its tag associations from the database. Unknown ids produce an error on stderr and a non-zero exit code.

Acceptance criteria:
- `todo delete 1` removes task 1; a subsequent `todo list` does not contain it; exit code 0.
- After deleting task 1, no orphaned rows remain in the tag association table for task 1.
- `todo delete 999` exits with a non-zero code and prints an error to stderr.

### REQ-2.1 - SQLite persistence and schema

Refines: UR-2

All task data is stored in a single local SQLite database file at a path configurable via the `TODO_DB_PATH` environment variable, defaulting to `./todo.db` in the user's working directory. The schema contains a `tasks` table (id INTEGER PRIMARY KEY, title TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('open','done')), created_at TEXT NOT NULL, completed_at TEXT NULL) and a `tags` table (task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, tag TEXT NOT NULL, PRIMARY KEY(task_id, tag)). The schema is created automatically on first run if absent.

Acceptance criteria:
- On first run with no database file present, the file is created at the configured path with the `tasks` and `tags` tables.
- Setting `TODO_DB_PATH=/tmp/x.db` causes all reads and writes to use /tmp/x.db.
- Inserting a task with state 'invalid' is rejected by the CHECK constraint.
- Deleting a task cascades to remove all its rows in the `tags` table.

### REQ-2.2 - Data durability across restarts

Refines: UR-2

Every mutating command commits its transaction before exiting with code 0. Data written by one process invocation is visible to all subsequent invocations using the same database path.

Acceptance criteria:
- A task added in one process invocation is returned by `todo list` in a separate, later process invocation.
- If a mutating command exits with a non-zero code, the database is left unchanged (transaction rolled back).
- Killing the process during a write does not corrupt the database; a subsequent `todo list` succeeds.

### REQ-3.1 - Search by title

Refines: UR-3

The CLI command `todo search <query>` returns all tasks whose title contains the query as a case-insensitive substring match. Results are printed in the same format as `todo list`, ordered by creation timestamp ascending.

Acceptance criteria:
- With tasks titled 'Buy milk' and 'Call dentist', `todo search milk` returns only 'Buy milk'.
- `todo search MILK` returns the same result as `todo search milk` (case-insensitive).
- `todo search il` matches 'Buy milk' (partial-word substring matching).
- Results are ordered by creation timestamp ascending and exit code is 0.

### REQ-3.2 - Search by tag

Refines: UR-3

The CLI command `todo search --tag <tag>` returns all tasks associated with the given tag, matched case-insensitively against the normalised (lower-case) stored tag. Multiple `--tag` options combine with AND semantics.

Acceptance criteria:
- With task 1 tagged 'shopping' and task 2 tagged 'work', `todo search --tag shopping` returns only task 1.
- `todo search --tag SHOPPING` returns the same result as `todo search --tag shopping`.
- `todo search --tag shopping --tag home` returns only tasks tagged with both 'shopping' and 'home'.
- Exit code is 0 when matches exist.

### REQ-3.3 - Combined title and tag search

Refines: UR-3

When both a positional query and one or more `--tag` options are supplied, `todo search <query> --tag <tag>` returns tasks that match the title substring AND all specified tags. The `--state open|done` option may be added to further restrict results.

Acceptance criteria:
- With task 1 ('Buy milk', tag 'shopping') and task 2 ('Buy paint', tag 'home'), `todo search buy --tag shopping` returns only task 1.
- `todo search buy --tag shopping --state done` returns no results when task 1 is open.
- Combined search results are ordered by creation timestamp ascending and exit code is 0.

### REQ-3.4 - Empty search results

Refines: UR-5

When a search matches no tasks, the CLI prints 'No matching tasks found.' to stdout and exits with code 0 (an empty result is not an error).

Acceptance criteria:
- `todo search zzzznomatch` prints 'No matching tasks found.' and exits with code 0.
- `todo search --tag nonexistent` prints 'No matching tasks found.' and exits with code 0.
- No stack trace or error text is written to stderr for an empty result.

### REQ-4.1 - Input validation and error reporting

Refines: UR-5

All commands validate arguments before touching the database. Invalid input (empty or >200-character title, tag longer than 50 characters, non-integer or unknown task id, unknown option, missing required argument) causes a human-readable message on stderr and exit code 2. Every error message names the offending argument.

Acceptance criteria:
- `todo add --title ""` exits with code 2 and stderr contains a message mentioning 'title'.
- `todo add --title "X" --tags "<51 characters>"` exits with code 2 and stderr mentions 'tag'.
- `todo done abc` exits with code 2 and stderr mentions 'id'.
- `todo --unknown-option` exits with code 2 and prints usage information to stderr.
- No database write occurs for any command that exits with code 2.

### REQ-4.2 - Storage failure handling

Refines: UR-5

If the SQLite database cannot be opened, created or written (for example unwritable path, locked database, corrupt file), the CLI prints a single-line error to stderr identifying the database path and the failure reason, exits with code 3, and does not print a stack trace.

Acceptance criteria:
- With `TODO_DB_PATH=/nonexistent-dir/x.db`, any command exits with code 3 and stderr names the path.
- With a corrupt (non-SQLite) file at the configured path, any command exits with code 3 and stderr contains an error message.
- No unhandled exception traceback is printed in either case.

### REQ-5.1 - Offline, single-user operation with no external services

Refines: UR-4

The application performs no network I/O and contains no AI or third-party service integration. It operates on a single local SQLite database with no user accounts, authentication, roles or synchronisation. Task content never leaves the local machine.

Acceptance criteria:
- Running any command with all network interfaces disabled succeeds identically to the networked case.
- Static inspection of the codebase shows no HTTP client, socket or external-service dependency.
- No command prompts for credentials or creates a user/account record.
- The database contains no user-account or session tables.

### REQ-5.2 - Built-in help and usage

Refines: UR-1

The CLI provides `todo --help` and `todo <command> --help` output listing all commands, options and exit codes, and exits with code 0.

Acceptance criteria:
- `todo --help` exits with code 0 and lists add, list, update, done, reopen, delete and search.
- `todo search --help` exits with code 0 and documents the query argument, --tag and --state options.
- Help output documents exit codes 0, 2 and 3.

## Non-functional requirements

- **NFR-1** [Performance]: Any command (add, list, update, done, reopen, delete, search) completes in under 300 ms wall-clock time on a database containing 10,000 tasks and 30,000 tag rows on a reference laptop.
- **NFR-2** [Performance]: A title or tag search over 10,000 tasks returns results in under 200 ms, supported by indexes on tasks.title and tags.tag.
- **NFR-3** [Security]: The SQLite database file is created with POSIX permissions 0600 (owner read/write only) on first creation.
- **NFR-4** [Security]: All SQL statements use parameter binding; no user-supplied string is concatenated into SQL. A title containing `'; DROP TABLE tasks; --` is stored and returned verbatim without altering the schema.
- **NFR-5** [Privacy/GDPR]: Zero outbound network requests: no task content, tag, or metadata is transmitted off the local machine at any time, and no telemetry or analytics is collected.
- **NFR-6** [Availability]: All mutating operations are atomic (single SQLite transaction); after an abrupt process termination, the database remains readable and contains either the complete pre-operation or post-operation state, never a partial write.
- **NFR-7** [Usability]: Every error message is a single line of at most 200 characters, names the offending argument or file path, and is emitted on stderr; successful output goes to stdout only.
- **NFR-8** [Usability]: Cold start of any command (process launch to first output) is under 1 second on a reference laptop with an existing database.

## Clarification questions

- **Q1** [Scope] Which task attributes must be searchable (for example title only, or also description, due date, priority, tags, completion state), and must search support partial-word matching, exact phrases, or filtering combined with search?
  - Answer: CLI, SQLite storage, search by title and tags.
- **Q2** [Data Persistence] Where must task data be stored and for how long (for example local device only, or a server-side database), and must data survive app reinstall or be synchronised across multiple devices?
  - Answer: CLI, SQLite storage, search by title and tags.
- **Q3** [Scope] Is the app single-user on one device, or must multiple users have separate accounts with isolated task lists and role-based permissions?
  - Answer: CLI, SQLite storage, search by title and tags.
- **Q4** [Error Handling] What must happen when a search returns no results, when input is invalid (for example an empty or over-long task title), or when the storage layer is unavailable?
  - Answer: CLI, SQLite storage, search by title and tags.
- **Q5** [AI Boundary] Does any part of the app send task content to an external service (for example an AI-based search, summarisation or prioritisation feature), and if so which data may leave the system?
  - Answer: CLI, SQLite storage, search by title and tags.

_Status: approved; ambiguous: False_
