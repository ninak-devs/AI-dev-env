# CR-1: CR-1 requests adding a low/normal/high priority attribute that defaults to normal, can be chosen when creating or editing a task, is persisted, and causes the task list to show high-priority tasks first.

- Category: **additive**, SemVer: **minor** (1.0.0 -> 1.1.0)
- Status: closed

## Request

Each task should get a priority of low, normal or high that defaults to normal, can be chosen when creating or editing a task, and the task list should show high-priority tasks first.

## 1. Reproduce

- Affected: REQ-1.1, REQ-1.2, REQ-1.3, REQ-3.1, Task, TaskService, TaskCli, TaskRepository, SqliteTaskRepository
- Expected: Each task should have a priority of low, normal, or high; new tasks should default to normal; the user should be able to choose or change priority during create and edit; the priority should be persisted; and the task list should display high-priority tasks before normal and low-priority tasks.
- Actual: The Task model has no priority attribute, the CLI has no priority prompt on create or edit, the SQLite schema has no priority column, and listTasks/findAll returns tasks ordered by id, so priority cannot be set, persisted, or used for sorting.
1. Start the app with a fresh local SQLite database and choose 'Create task'.
2. Enter a title and description; observe that the CLI prompts only for title and description and offers no priority choice.
3. Create three tasks in this order: 'Normal task', 'High task', 'Low task'.
4. Choose 'List tasks'; observe that tasks are displayed in id/insertion order rather than high-priority first.
5. Inspect the SQLite 'tasks' table schema; observe that there is no priority column.
6. Choose 'Edit task' for an existing task; observe that the CLI prompts only for a new title and description and offers no priority change.

## 2. Failing test

- Files: tests/test_cr1_priority.py
- Red confirmed: True
- Run: RED as expected: 1 new test(s) fail.
ERROR tests/test_cr1_priority.py

## 3. Fix

- Added persisted low/normal/high task priority with normal default, create/edit support, CLI prompts, and high-priority-first ordering.
- Changed files: app/cli.py, app/models.py, app/repository.py, app/service.py
- Green confirmed: True
- Run: GREEN: all 11 test files pass, coverage 94%, self-healing attempts 0.

## 4. Classify & version

- The change adds new task priority functionality, including a new public TaskPriority API, without altering existing behavior in a breaking way. This is backwards-compatible new functionality, so it warrants a minor version bump.
- Public API changes: added TaskPriority

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), code, tests, CHANGELOG.md, deployment (regenerated in P6)

## Commit message

```
feat: added persisted low/normal/high task priority with normal defau...

Maintenance CR-1 (additive, minor): 1.0.0 -> 1.1.0

Request: Each task should get a priority of low, normal or high that defaults to normal, can be chosen when creating or editing a task, and the task list should show high-priority tasks first.
Fix: Added persisted low/normal/high task priority with normal default, create/edit support, CLI prompts, and high-priority-first ordering.
Aligned in this commit: requirements, all seven diagrams (P3 refine), code, tests, CHANGELOG.md, deployment (regenerated in P6)
New tests: tests/test_cr1_priority.py
```
