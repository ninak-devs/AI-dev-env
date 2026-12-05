# Requirements

## Raw description

A small to-do app to manage and search tasks.

## User requirements

- UR-1: The user must be able to manage a personal to-do list from a command-line interface (create, view, update, complete and delete tasks).
- UR-2: Task data must be stored locally in a SQLite database so that it survives process restarts and machine reboots.
- UR-3: The user must be able to search their tasks by title and by tags.
- UR-4: The app must be single-user and operate entirely offline, with no accounts, no synchronisation and no external services.
- UR-5: The app must give clear, actionable feedback for invalid input, empty search results and storage failures.
- UR-6: The user must be warned automatically, without asking for it, when open tasks are overdue, so that overdue work is not overlooked.

## System requirements

### REQ-1.1 - Create a task

Refines: UR-1

The CLI command `todo add --title <text> [--tags <tag1,tag2,...>] [--due <YYYY-MM-DD>]` creates a new task with a non-empty title (1-200 characters), an optional comma-separated list of tags (each 1-50 characters, trimmed, case-normalised to lower case, duplicates removed), an optional due date (see REQ-1.6), a completion state defaulting to 'open', and a creation timestamp in UTC ISO-8601 format. On success it prints the new task id and exits with code 0.

Acceptance criteria:
- Running `todo add --title "Buy milk" --tags shopping,home` exits with code 0 and prints the new task id.
- The created task is retrievable via `todo list` with title 'Buy milk', tags ['shopping','home'], state 'open' and a UTC ISO-8601 created_at value.
- Running `todo add --title ""` exits with a non-zero code and prints an error to stderr; no row is inserted.
- Running `todo add --title "<201 characters>"` exits with a non-zero code and prints an error to stderr; no row is inserted.
- Running `todo add --title "X" --tags "Home,home,HOME"` stores exactly one tag 'home'.
- Running `todo add --title "File taxes" --due 2030-01-31` exits with code 0 and stores due_date '2030-01-31' for the new task.
- Running `todo add --title "X"` without `--due` stores a NULL due_date.

### REQ-1.2 - List tasks

Refines: UR-1

The CLI command `todo list [--all | --open | --done]` prints all tasks matching the selected state filter (default: all), one task per line, showing id, state, title, tags and due date (if any), ordered by creation timestamp ascending. When no tasks match, it prints 'No tasks found.' and exits with code 0. After printing its normal output, `todo list` also emits the automatic overdue warning described in REQ-3.5.

Acceptance criteria:
- With three tasks (two open, one done), `todo list --open` prints exactly the two open tasks and exits with code 0.
- `todo list` on an empty database prints 'No tasks found.' and exits with code 0.
- Output lines are ordered by creation timestamp ascending.
- Each printed line contains the task id, state, title and tags.
- When an overdue open task exists, `todo list` writes the overdue warning to stderr as specified in REQ-3.5 while stdout contains only task lines (or 'No tasks found.').
- `todo list --done` still emits the overdue warning for overdue open tasks, even though no overdue task appears in its stdout.

### REQ-1.3 - Update a task

Refines: UR-1

The CLI command `todo update <id> [--title <text>] [--tags <tag1,tag2,...>] [--due <YYYY-MM-DD> | --clear-due]` updates the given fields of an existing task, applying the same validation rules as REQ-1.1 and REQ-1.6. If the id does not exist, it prints an error to stderr and exits with a non-zero code.

Acceptance criteria:
- `todo update 1 --title "Buy oat milk"` changes the title of task 1 and exits with code 0; the new title is returned by `todo list`.
- `todo update 1 --tags "errands"` replaces the tag set of task 1 with ['errands'].
- `todo update 999 --title "X"` exits with a non-zero code and prints an error to stderr.
- `todo update 1 --title ""` exits with a non-zero code and leaves the stored title unchanged.
- `todo update 1 --due 2030-02-28` sets the due date of task 1 to '2030-02-28' and exits with code 0.
- `todo update 1 --clear-due` sets the due date of task 1 to NULL and exits with code 0.

### REQ-1.4 - Complete and reopen a task

Refines: UR-1

The CLI commands `todo done <id>` and `todo reopen <id>` set the task state to 'done' and 'open' respectively and record a UTC ISO-8601 completion timestamp (cleared on reopen). Unknown ids produce an error on stderr and a non-zero exit code.

Acceptance criteria:
- `todo done 1` sets task 1 state to 'done' and records a non-null completed_at timestamp; exit code 0.
- `todo reopen 1` sets task 1 state to 'open' and clears completed_at; exit code 0.
- `todo done 999` exits with a non-zero code and prints an error to stderr.
- `todo list --done` after `todo done 1` includes task 1.
- After `todo done 1`, a task 1 whose due date has passed no longer contributes to the overdue warning (REQ-3.5).

### REQ-1.5 - Delete a task

Refines: UR-1

The CLI command `todo delete <id>` permanently removes the task and its tag associations from the database. Unknown ids produce an error on stderr and a non-zero exit code.

Acceptance criteria:
- `todo delete 1` removes task 1; a subsequent `todo list` does not contain it; exit code 0.
- After deleting task 1, no orphaned rows remain in the tag association table for task 1.
- `todo delete 999` exits with a non-zero code and prints an error to stderr.
- After deleting an overdue task, it no longer appears in the overdue warning.

### REQ-1.6 - Set and clear a due date

Refines: UR-1

A task may carry an optional due date stored as a calendar date in `YYYY-MM-DD` format. It is set with `todo add --due <YYYY-MM-DD>` or `todo update <id> --due <YYYY-MM-DD>`, and cleared with `todo update <id> --clear-due`. The value must be a syntactically valid `YYYY-MM-DD` string representing a real calendar date; otherwise the command prints a human-readable error to stderr mentioning 'due', exits with code 2 and performs no database write. `--due` and `--clear-due` are mutually exclusive.

Acceptance criteria:
- `todo add --title "File taxes" --due 2030-01-31` stores due_date '2030-01-31'.
- `todo update 1 --due 2030-02-28` changes task 1's due_date to '2030-02-28'.
- `todo update 1 --clear-due` sets task 1's due_date to NULL.
- `todo add --title "X" --due 2025-13-01` exits with code 2, stderr mentions 'due', and no row is inserted.
- `todo add --title "X" --due 31/01/2030` exits with code 2 and stderr mentions 'due'.
- `todo update 1 --due 2030-01-31 --clear-due` exits with code 2 and leaves the stored due_date unchanged.

### REQ-2.1 - SQLite persistence and schema

Refines: UR-2

All task data is stored in a single local SQLite database file at a path configurable via the `TODO_DB_PATH` environment variable, defaulting to `./todo.db` in the user's working directory. The schema contains a `tasks` table (id INTEGER PRIMARY KEY, title TEXT NOT NULL, state TEXT NOT NULL CHECK(state IN ('open','done')), created_at TEXT NOT NULL, completed_at TEXT NULL, due_date TEXT NULL) and a `tags` table (task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE, tag TEXT NOT NULL, PRIMARY KEY(task_id, tag)). The schema is created automatically on first run if absent; if an existing database lacks the `due_date` column, it is added on startup without data loss.

Acceptance criteria:
- On first run with no database file present, the file is created at the configured path with the `tasks` and `tags` tables.
- Setting `TODO_DB_PATH=/tmp/x.db` causes all reads and writes to use /tmp/x.db.
- Inserting a task with state 'invalid' is rejected by the CHECK constraint.
- Deleting a task cascades to remove all its rows in the `tags` table.
- The `tasks` table contains a nullable `due_date` column holding `YYYY-MM-DD` text or NULL.
- Opening a database created before version 1.1.0 (no `due_date` column) adds the column on startup and preserves all existing task and tag rows.

### REQ-2.2 - Data durability across restarts

Refines: UR-2

Every mutating command commits its transaction before exiting with code 0. Data written by one process invocation is visible to all subsequent invocations using the same database path.

Acceptance criteria:
- A task added in one process invocation is returned by `todo list` in a separate, later process invocation.
- If a mutating command exits with a non-zero code, the database is left unchanged (transaction rolled back).
- Killing the process during a write does not corrupt the database; a subsequent `todo list` succeeds.
- A due date set in one process invocation is visible to the overdue check in a later process invocation.

### REQ-3.1 - Search by title

Refines: UR-3

The CLI command `todo search <query>` returns all tasks whose title contains the query as a case-insensitive substring match. Results are printed in the same format as `todo list`, ordered by creation timestamp ascending. After printing its normal output, `todo search` also emits the automatic overdue warning described in REQ-3.5.

Acceptance criteria:
- With tasks titled 'Buy milk' and 'Call dentist', `todo search milk` returns only 'Buy milk'.
- `todo search MILK` returns the same result as `todo search milk` (case-insensitive).
- `todo search il` matches 'Buy milk' (partial-word substring matching).
- Results are ordered by creation timestamp ascending and exit code is 0.
- When an overdue open task exists, `todo search milk` writes the overdue warning to stderr while stdout contains only matching tasks.

### REQ-3.2 - Search by tag

Refines: UR-3

The CLI command `todo search --tag <tag>` returns all tasks associated with the given tag, matched case-insensitively against the normalised (lower-case) stored tag. Multiple `--tag` options combine with AND semantics. After printing its normal output, `todo search` also emits the automatic overdue warning described in REQ-3.5.

Acceptance criteria:
- With task 1 tagged 'shopping' and task 2 tagged 'work', `todo search --tag shopping` returns only task 1.
- `todo search --tag SHOPPING` returns the same result as `todo search --tag shopping`.
- `todo search --tag shopping --tag home` returns only tasks tagged with both 'shopping' and 'home'.
- Exit code is 0 when matches exist.
- `todo search --tag shopping` emits the overdue warning to stderr when an overdue open task exists, even if that task is not tagged 'shopping'.

### REQ-3.3 - Combined title and tag search

Refines: UR-3

When both a positional query and one or more `--tag` options are supplied, `todo search <query> --tag <tag>` returns tasks that match the title substring AND all specified tags. The `--state open|done` option may be added to further restrict results. After printing its normal output, `todo search` also emits the automatic overdue warning described in REQ-3.5.

Acceptance criteria:
- With task 1 ('Buy milk', tag 'shopping') and task 2 ('Buy paint', tag 'home'), `todo search buy --tag shopping` returns only task 1.
- `todo search buy --tag shopping --state done` returns no results when task 1 is open.
- Combined search results are ordered by creation timestamp ascending and exit code is 0.
- `todo search buy --tag shopping --state done` still emits the overdue warning for overdue open tasks.

### REQ-3.4 - Empty search results

Refines: UR-5

When a search matches no tasks, the CLI prints 'No matching tasks found.' to stdout and exits with code 0 (an empty result is not an error). The overdue warning of REQ-3.5 is still evaluated and emitted independently of whether the search matched anything.

Acceptance criteria:
- `todo search zzzznomatch` prints 'No matching tasks found.' and exits with code 0.
- `todo search --tag nonexistent` prints 'No matching tasks found.' and exits with code 0.
- No stack trace or error text is written to stderr for an empty result, other than the overdue warning when overdue open tasks exist.
- `todo search zzzznomatch` with an overdue open task present prints 'No matching tasks found.' to stdout, the overdue warning to stderr, and exits with code 0.

### REQ-3.5 - Automatic overdue warning on list and search

Refines: UR-6

After producing its normal stdout output, every `todo list` invocation (with or without a state filter) and every `todo search` invocation (title query, `--tag`, combined, with or without `--state`) evaluates the overdue set: all tasks whose state is 'open' and whose due_date is not NULL and is strictly earlier than the current UTC calendar date. If the overdue set is non-empty, the CLI prints exactly one warning line to stderr of the form `Warning: <N> overdue task(s): <title1>; <title2>; ...`, where N is the count and the titles are listed ordered by due_date ascending, then created_at ascending. The warning is emitted without the user passing any flag, is never written to stdout, does not change the exit code (which remains 0 on success), and is not printed when the overdue set is empty. Tasks with state 'done' and tasks with a NULL due_date are never counted.

Acceptance criteria:
- With one open task 'File taxes' due 2020-01-01, `todo list` prints the normal task lines to stdout and exactly one stderr line containing '1' and 'File taxes'; exit code is 0.
- With two overdue open tasks 'File taxes' (due 2020-01-01) and 'Renew passport' (due 2021-06-30), the single stderr warning line contains both titles, ordered 'File taxes' then 'Renew passport'.
- A task with state 'done' and a past due date produces no warning.
- An open task with a NULL due date produces no warning.
- An open task due today (UTC) or in the future produces no warning.
- When no open task is overdue, `todo list` and `todo search <query>` write nothing to stderr and exit with code 0.
- `todo list --done` and `todo search --tag <tag>` emit the warning for overdue open tasks that do not appear in their stdout results.
- The warning is emitted without any `--overdue` flag being passed, and passing an unknown `--overdue` flag is rejected as an unknown option (exit code 2).
- stdout content and ordering are identical whether or not the warning is emitted.

### REQ-4.1 - Input validation and error reporting

Refines: UR-5

All commands validate arguments before touching the database. Invalid input (empty or >200-character title, tag longer than 50 characters, malformed or impossible `--due` date, `--due` combined with `--clear-due`, non-integer or unknown task id, unknown option, missing required argument) causes a human-readable message on stderr and exit code 2. Every error message names the offending argument.

Acceptance criteria:
- `todo add --title ""` exits with code 2 and stderr contains a message mentioning 'title'.
- `todo add --title "X" --tags "<51 characters>"` exits with code 2 and stderr mentions 'tag'.
- `todo done abc` exits with code 2 and stderr mentions 'id'.
- `todo --unknown-option` exits with code 2 and prints usage information to stderr.
- `todo add --title "X" --due 2025-02-30` exits with code 2 and stderr mentions 'due'.
- No database write occurs for any command that exits with code 2.

### REQ-4.2 - Storage failure handling

Refines: UR-5

If the SQLite database cannot be opened, created or written (for example unwritable path, locked database, corrupt file), the CLI prints a single-line error to stderr identifying the database path and the failure reason, exits with code 3, and does not print a stack trace.

Acceptance criteria:
- With `TODO_DB_PATH=/nonexistent-dir/x.db`, any command exits with code 3 and stderr names the path.
- With a corrupt (non-SQLite) file at the configured path, any command exits with code 3 and stderr contains an error message.
- No unhandled exception traceback is printed in either case.
- If the overdue check cannot be evaluated because the database is unreadable, the command exits with code 3 and prints no overdue warning.

### REQ-5.1 - Offline, single-user operation with no external services

Refines: UR-4

The application performs no network I/O and contains no AI or third-party service integration. It operates on a single local SQLite database with no user accounts, authentication, roles or synchronisation. Task content never leaves the local machine. The overdue warning is computed locally from the stored due dates and the system clock, with no external time service.

Acceptance criteria:
- Running any command with all network interfaces disabled succeeds identically to the networked case.
- Static inspection of the codebase shows no HTTP client, socket or external-service dependency.
- No command prompts for credentials or creates a user/account record.
- The database contains no user-account or session tables.
- The overdue warning is produced with all network interfaces disabled.

### REQ-5.2 - Built-in help and usage

Refines: UR-1

The CLI provides `todo --help` and `todo <command> --help` output listing all commands, options and exit codes, and exits with code 0. Help output documents the `--due` and `--clear-due` options and states that `list` and `search` automatically print an overdue warning to stderr.

Acceptance criteria:
- `todo --help` exits with code 0 and lists add, list, update, done, reopen, delete and search.
- `todo search --help` exits with code 0 and documents the query argument, --tag and --state options.
- `todo add --help` and `todo update --help` document `--due` (and `--clear-due` for update).
- `todo list --help` and `todo search --help` state that an overdue warning is printed to stderr automatically.
- Help output documents exit codes 0, 2 and 3.

## Non-functional requirements

- **NFR-1** [Performance]: Any command (add, list, update, done, reopen, delete, search) completes in under 300 ms wall-clock time on a database containing 10,000 tasks and 30,000 tag rows on a reference laptop, including the overdue check performed by list and search.
- **NFR-2** [Performance]: A title or tag search over 10,000 tasks returns results in under 200 ms, supported by indexes on tasks.title and tags.tag; the additional overdue query must not raise total command time above the NFR-1 budget.
- **NFR-3** [Security]: The SQLite database file is created with POSIX permissions 0600 (owner read/write only) on first creation.
- **NFR-4** [Security]: All SQL statements use parameter binding; no user-supplied string is concatenated into SQL. A title containing `'; DROP TABLE tasks; --` is stored and returned verbatim without altering the schema, including when it appears in the overdue warning.
- **NFR-5** [Privacy/GDPR]: Zero outbound network requests: no task content, tag, due date or metadata is transmitted off the local machine at any time, and no telemetry or analytics is collected.
- **NFR-6** [Availability]: All mutating operations are atomic (single SQLite transaction); after an abrupt process termination, the database remains readable and contains either the complete pre-operation or post-operation state, never a partial write.
- **NFR-7** [Usability]: Every error message is a single line of at most 200 characters, names the offending argument or file path, and is emitted on stderr; successful output goes to stdout only.
- **NFR-8** [Usability]: Cold start of any command (process launch to first output) is under 1 second on a reference laptop with an existing database.
- **NFR-9** [Usability]: The overdue warning is exactly one line on stderr, is never interleaved into stdout, does not alter stdout content, ordering or the exit code, and is emitted at most once per list or search invocation; when nothing is overdue, stderr stays empty.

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
