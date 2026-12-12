# Requirements

## Raw description

A small to-do app to manage and search tasks.

## User requirements

- UR-1: A single user can manage a personal to-do list by creating, viewing, editing, completing/uncompleting, and deleting tasks.
- UR-2: The user can search tasks by title and description using case-insensitive partial-word matching and can filter results to open or completed tasks.
- UR-3: Task data persists locally across app restarts in a single SQLite file on the user's computer, with no accounts, logins, permissions, or device synchronisation.
- UR-4: The app handles invalid task titles, zero search results, and unavailable storage with clear messages and without damaging existing tasks.
- UR-5: The app operates fully offline and never sends task content to any external service or makes network calls.
- UR-6: Each task carries a priority of low, normal, or high that defaults to normal, can be chosen when creating or editing a task, and the task list shows high-priority tasks first.

## System requirements

### REQ-1.1 - Create a task

Refines: UR-1

The app shall allow the user to create a task with a required title and an optional description. A new task shall default to open (not completed). The title shall be accepted only if it is not empty, not whitespace-only, and not longer than 100 characters. If the title is invalid, the app shall reject the creation with a short explanation and shall not save the task.

Acceptance criteria:
- A title of 1 to 100 non-whitespace characters creates a task with the entered title and description.
- A new task is stored with completion state open.
- An empty title is rejected with a short explanation and no task is saved.
- A whitespace-only title is rejected with a short explanation and no task is saved.
- A title of 101 characters is rejected with a short explanation and no task is saved.

### REQ-1.2 - View task list

Refines: UR-1

The app shall display all stored tasks with at least the title, description, completion state, and priority. After a task is created, edited, completed, uncompleted, or deleted, the displayed list shall reflect the current stored state.

Acceptance criteria:
- After creating a task, the task appears in the displayed list with its title, description, and completion state.
- After editing a task title or description, the displayed list shows the updated values.
- After toggling completion, the displayed list shows the updated completion state.
- After deleting a task, the task no longer appears in the displayed list.
- Each task in the displayed list shows its priority (low, normal, or high).
- After editing a task's priority, the displayed list shows the updated priority.

### REQ-1.3 - Edit a task

Refines: UR-1

The app shall allow the user to change the title and description of an existing task. The title validation rules from REQ-1.1 shall apply. Valid changes shall be persisted; invalid changes shall be rejected with a short explanation and the existing task shall remain unchanged.

Acceptance criteria:
- Editing a task to a valid title and description persists the new values.
- Editing a task to an empty title is rejected with a short explanation and the original title remains stored.
- Editing a task to a title longer than 100 characters is rejected with a short explanation and the original title remains stored.
- After a rejected edit, the task still appears in the list with its previous values.

### REQ-1.4 - Toggle task completion

Refines: UR-1

The app shall allow the user to mark an open task as completed and a completed task as open. The change shall be persisted immediately and reflected in the task list and in search filters.

Acceptance criteria:
- Marking an open task completed changes its stored completion state to completed.
- Marking a completed task open changes its stored completion state to open.
- The updated completion state is visible in the task list after the toggle.
- The updated completion state affects whether the task appears under the open-only or completed-only filter.

### REQ-1.5 - Delete a task

Refines: UR-1

The app shall allow the user to delete an existing task. After deletion, the task shall no longer appear in the task list or in any search result, and the deletion shall be persisted.

Acceptance criteria:
- Deleting a task removes it from the displayed task list.
- A deleted task does not appear in any subsequent search result.
- After restarting the app, the deleted task is still absent.

### REQ-1.6 - Task priority attribute

Refines: UR-6

Each task shall have exactly one priority with the allowed values low, normal, and high. A task created without an explicit priority choice shall be stored with priority normal. The user shall be able to choose the priority when creating a task and when editing an existing task. The chosen priority shall be persisted with the task and shall survive app restarts. A priority value outside the allowed set shall be rejected with a short explanation and shall not create or modify a task.

Acceptance criteria:
- Creating a task without choosing a priority stores the task with priority normal.
- Creating a task with priority low, normal, or high stores exactly that priority.
- Editing a task's priority to low, normal, or high persists the new priority.
- After restarting the app, a task's stored priority is unchanged.
- A priority value outside {low, normal, high} is rejected with a short explanation and no task is created or modified.
- The priority of a task is independent of its completion state: toggling completion does not change the stored priority.

### REQ-1.7 - Task list ordering by priority

Refines: UR-6

The displayed task list shall be ordered by priority so that all high-priority tasks appear before all normal-priority tasks, and all normal-priority tasks appear before all low-priority tasks. Tasks with the same priority shall keep a stable relative order between displays. The ordering shall be recomputed from the stored priority after any create, edit, or delete operation and after an app restart.

Acceptance criteria:
- With tasks of all three priorities present, every high-priority task is listed before every normal-priority task, and every normal-priority task before every low-priority task.
- After editing a low-priority task to high priority, that task appears in the high-priority group on the next display of the list.
- After editing a high-priority task to low priority, that task appears in the low-priority group on the next display of the list.
- After creating a new high-priority task, it appears before all normal- and low-priority tasks in the list.
- After restarting the app, the task list is still ordered high, then normal, then low.
- Tasks sharing the same priority keep the same relative order across consecutive displays without intervening changes.

### REQ-2.1 - Search title and description

Refines: UR-2

For a non-empty search query, the app shall return tasks whose title or description contains the query as a case-insensitive substring, including partial-word matches. Matching shall not require whole words or exact phrases.

Acceptance criteria:
- A query of 'rep' matches a task titled 'Report'.
- A query of 'REP' matches a task titled 'Report'.
- A query of 'port' matches a task titled 'Report'.
- A query that appears only in a task description matches that task.
- A query that appears in neither title nor description does not match the task.

### REQ-2.2 - Filter search results by completion state

Refines: UR-2

The app shall allow the user to filter search results by completion state: all tasks, only open tasks, or only completed tasks. The filter shall combine with the text query using logical AND.

Acceptance criteria:
- With the all-tasks filter, matching open and completed tasks are both returned.
- With the open-only filter, matching completed tasks are excluded.
- With the completed-only filter, matching open tasks are excluded.
- A text query and a completion filter applied together return only tasks that satisfy both conditions.

### REQ-2.3 - No search results message

Refines: UR-2

When a search or filtered search returns zero matching tasks, the app shall display a friendly message containing 'No tasks found' and shall not display an error or crash.

Acceptance criteria:
- A search with no matching tasks displays a message containing 'No tasks found'.
- A filtered search with no matching tasks displays a message containing 'No tasks found'.
- The app remains running and usable after displaying the no-results message.

### REQ-2.4 - Blank search query

Refines: UR-2

When the search query is empty or whitespace-only, the app shall apply no text filter and shall return all tasks that match the selected completion filter.

Acceptance criteria:
- A blank query with the all-tasks filter displays all stored tasks.
- A blank query with the open-only filter displays all open tasks.
- A blank query with the completed-only filter displays all completed tasks.

### REQ-3.1 - Local SQLite persistence

Refines: UR-3

The app shall store all tasks in a single local SQLite database file on the user's computer. Task data, including each task's priority, shall survive normal app restarts. The app shall not require or provide synchronisation between devices.

Acceptance criteria:
- After creating a task and restarting the app, the task is still present.
- After editing, completing, or deleting a task and restarting the app, the change is still present.
- After setting a task's priority and restarting the app, the priority is still present.
- All tasks are stored in one local SQLite database file.
- No device-synchronisation feature or configuration is present.

### REQ-3.2 - Single-user operation without accounts

Refines: UR-3

The app shall operate as a single-user personal app with no user accounts, login, logout, roles, or permissions. All tasks belong to the one local user.

Acceptance criteria:
- The app opens and provides task management without requiring credentials.
- No account creation, login, logout, role, or permission screens are present.
- All stored tasks are visible to the single local user.

### REQ-4.1 - Invalid title error handling

Refines: UR-4

When a create or edit operation receives an empty, whitespace-only, or longer-than-100-character title, the app shall reject the operation and display a short explanation. No task shall be created or modified by the rejected operation.

Acceptance criteria:
- An empty title on create is rejected with a short explanation and no task is created.
- A whitespace-only title on create is rejected with a short explanation and no task is created.
- A title longer than 100 characters on create is rejected with a short explanation and no task is created.
- An invalid title on edit is rejected with a short explanation and the existing task remains unchanged.

### REQ-4.2 - Storage open failure handling

Refines: UR-4

If the SQLite data file cannot be opened, the app shall display a clear error message and stop. It shall not create, overwrite, truncate, or delete the existing data file.

Acceptance criteria:
- When the data file cannot be opened, the app displays a clear error message.
- After displaying the error, the app stops and does not continue normal operation.
- The existing data file remains byte-for-byte unchanged after the app stops, verified by an unchanged checksum.

### REQ-5.1 - No AI and no network calls

Refines: UR-5

The app shall have no AI features and shall make no network calls. Task content, including task priority, shall never be sent to any external service.

Acceptance criteria:
- Network monitoring during create, list, edit, complete, delete, and search operations shows zero outbound network connections.
- No AI feature, external-service configuration, or network configuration is present in the app.
- Task content remains only in the local SQLite database file and is not transmitted externally.

## Non-functional requirements

- **NFR-1** [Performance]: Search over a database of up to 10,000 tasks returns and displays results within 1 second on a typical personal computer.
- **NFR-2** [Privacy/GDPR]: Zero outbound network connections and zero transmission of task content during all app operations.
- **NFR-3** [Security]: The SQLite data file is accessible only to the local OS user account running the app; no other user account has read/write access by default.
- **NFR-4** [Availability]: 100% of core task operations (create, list, edit, complete, delete, search) work without network connectivity.
- **NFR-5** [Usability]: All validation and storage error messages are displayed within 1 second of the triggering action and are no longer than 200 characters.
- **NFR-6** [Security]: On storage open failure, the existing SQLite file remains byte-for-byte unchanged (same checksum) after the app stops.
- **NFR-7** [Performance]: Priority-based ordering of the task list for up to 10,000 tasks is computed and displayed within 1 second on a typical personal computer.

## Clarification questions

- **Q1** [Scope] Which task attributes must be searchable (for example title only, or also description, due date, priority, tags, completion state), and must search support partial-word matching, exact phrases, or filtering combined with search?
  - Answer: Search should look through the title and the description of a task, match parts of words regardless of upper or lower case, and let the user narrow the results to only open or only completed tasks.
- **Q2** [Data Persistence] Where must task data be stored and for how long (for example local device only, or a server-side database), and must data survive app reinstall or be synchronised across multiple devices?
  - Answer: All tasks are kept in a single local SQLite file on the user's own computer so they survive restarts of the app, and no synchronisation between devices is needed.
- **Q3** [Scope] Is the app single-user on one device, or must multiple users have separate accounts with isolated task lists and role-based permissions?
  - Answer: It is a personal app for one person on one computer, so there are no user accounts, logins or permissions.
- **Q4** [Error Handling] What must happen when a search returns no results, when input is invalid (for example an empty or over-long task title), or when the storage layer is unavailable?
  - Answer: An empty search should print a friendly 'no tasks found' message, a title that is empty or longer than 100 characters should be rejected with a short explanation, and if the data file cannot be opened the app should say so and stop without damaging the existing tasks.
- **Q5** [AI Boundary] Does any part of the app send task content to an external service (for example an AI-based search, summarisation or prioritisation feature), and if so which data may leave the system?
  - Answer: No task content ever leaves the computer: the app has no AI feature and makes no network calls at all.

_Status: approved; ambiguous: False_
