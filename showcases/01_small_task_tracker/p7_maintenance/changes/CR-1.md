# CR-1: CR-1 requests automatic stderr overdue warnings on `list` and `search`, which the current CLI does not implement.

- Category: **additive**, SemVer: **minor** (1.0.0 -> 1.1.0)
- Status: closed

## Request

Overdue warning: tasks already have a due date. When the user runs `list` or `search`, the CLI must automatically print a warning to stderr if there are open tasks whose due date has passed, stating how many and their titles, without the user passing --overdue. Completed tasks and tasks without a due date never trigger the warning, and no warning is printed when nothing is overdue.

## 1. Reproduce

- Affected: REQ-1.2, REQ-3.1, REQ-3.2, REQ-3.3, NFR-7, CLI, TaskService, TaskRepository, Task
- Expected: On every `todo list` and `todo search` invocation, without requiring `--overdue`, the CLI must print a warning to stderr if any open tasks have a due date earlier than today, stating the count and titles of those overdue tasks; completed tasks and tasks without a due date must never be included, and no warning must be printed when no open task is overdue.
- Actual: The current `todo list` and `todo search` commands never emit an automatic overdue warning; overdue tasks are only filtered when `--overdue` is explicitly supplied, and `TaskService.listOverdue`/`TaskRepository.findOverdue` are not invoked by `list` or `search`.
1. Set `TODO_DB_PATH` to a temporary SQLite database path.
2. Run `todo add --title "Overdue open" --due 2020-01-01`.
3. Run `todo add --title "Overdue done" --due 2020-01-01` and then `todo done 2`.
4. Run `todo add --title "Future open" --due 2999-01-01`.
5. Run `todo add --title "No due open"`.
6. Run `todo list` and capture stdout and stderr separately.
7. Run `todo search Overdue` and capture stdout and stderr separately.

## 2. Failing test

- Files: tests/test_cr1_overdue_warning.py
- Red confirmed: True
- Run: RED as expected: 8 new test(s) fail.
FAILED ../dev::test_list_warns_about_overdue_open_task - AssertionError: asse...
FAILED ../dev::test_list_warning_excludes_completed_and_no_due - AssertionErr...
FAILED ../dev::test_list_warning_count_multiple - AssertionError: assert 'Ove...
FAILED ../dev::test_list_warns_even_with_done_filter - AssertionError: assert...
FAILED ../dev::test_search_warns_about_overdue_open_task - AssertionError: as...

## 3. Fix

- Added automatic stderr overdue warnings to the list and search CLI commands using the existing TaskService.listOverdue method.
- Changed files: app/cli.py
- Green confirmed: True
- Run: GREEN: all 14 test files pass, coverage 90%, self-healing attempts 0.

## 4. Classify & version

- The change adds new user-visible behavior (automatic overdue warnings on `list` and `search`) without altering existing public APIs, so it is additive maintenance. Since this is backwards-compatible new functionality rather than a fix or breaking change, the appropriate SemVer bump is minor.
- Public API changes: none

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Priority, SearchCriteria.state, Task.state, Task.delete, Task.edit, Task.update), code, tests, CHANGELOG.md

## Commit message

```
feat: added automatic stderr overdue warnings to the list and search...

Maintenance CR-1 (additive, minor): 1.0.0 -> 1.1.0

Request: Overdue warning: tasks already have a due date. When the user runs `list` or `search`, the CLI must automatically print a warning to stderr if there are open tasks whose due date has passed, stating how many and their titles, without the user passing --overdue. Completed tasks and tasks without a due date never trigger the warning, and no warning is printed when nothing is overdue.
Fix: Added automatic stderr overdue warnings to the list and search CLI commands using the existing TaskService.listOverdue method.
Aligned in this commit: requirements, all seven diagrams (P3 refine), class diagram (aligned to code: Priority, SearchCriteria.state, Task.state, Task.delete, Task.edit, Task.update), code, tests, CHANGELOG.md
New tests: tests/test_cr1_overdue_warning.py
```
