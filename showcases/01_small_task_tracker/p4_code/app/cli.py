"""Command line entry point for the personal to-do application."""
from __future__ import annotations

import os

from .models import (
    SearchQuery,
    StatusFilter,
    StorageError,
    Task,
    TaskNotFoundError,
    TaskPriority,
    TaskStatus,
    ValidationError,
)
from .repository import SqliteTaskRepository
from .service import SearchService, TaskService

_FILTER_CHOICES = {
    "1": StatusFilter.All,
    "2": StatusFilter.OpenOnly,
    "3": StatusFilter.CompletedOnly,
}

_PRIORITY_CHOICES = {
    "low": TaskPriority.Low,
    "normal": TaskPriority.Normal,
    "high": TaskPriority.High,
}


class TaskCli:
    """Interactive text interface for the to-do application."""

    def __init__(self, taskService: TaskService, searchService: SearchService) -> None:
        self._taskService = taskService
        self._searchService = searchService

    def run(self) -> None:
        try:
            self._taskService.start()
        except StorageError as exc:
            print(f"Storage error: {exc}")
            print("The application will now stop. Existing tasks were not modified.")
            return

        print("Personal To-Do List")
        while True:
            self.showMenu()
            try:
                choice = input("Choose an option: ").strip()
            except (EOFError, KeyboardInterrupt, StopIteration):
                print("\nGoodbye.")
                return

            if choice == "1":
                self._showTasks()
            elif choice == "2":
                self.promptForTask()
            elif choice == "3":
                self._editTask()
            elif choice == "4":
                self._toggleTask()
            elif choice == "5":
                self._deleteTask()
            elif choice == "6":
                self.promptForSearch()
            elif choice == "0":
                print("Goodbye.")
                return
            else:
                print("Unknown option. Please choose 0-6.")

    def showMenu(self) -> None:
        print("")
        print("1) List tasks")
        print("2) Create task")
        print("3) Edit task")
        print("4) Toggle completion")
        print("5) Delete task")
        print("6) Search tasks")
        print("0) Quit")

    def promptForTask(self) -> None:
        title = input("Title: ")
        description = input("Description (optional): ")
        priority = self._promptPriority(TaskPriority.Normal)
        try:
            task = self._taskService.createTask(title, description, priority=priority)
        except ValidationError as exc:
            print(f"Cannot create task: {exc}")
            return
        except StorageError as exc:
            print(f"Storage error: {exc}")
            return
        print(f"Created task #{task.id}: {task.title} [{task.status.value}]")

    def promptForSearch(self) -> None:
        text = input("Search text (blank for all): ")
        print("Filter: 1) All  2) Open only  3) Completed only")
        raw = input("Filter choice [1]: ").strip() or "1"
        if raw not in _FILTER_CHOICES:
            print("Invalid filter choice; using All.")
        query = SearchQuery(text=text, filter=_FILTER_CHOICES.get(raw, StatusFilter.All))
        try:
            tasks = self._searchService.search(query)
        except StorageError as exc:
            print(f"Storage error: {exc}")
            return
        if not tasks:
            print("No tasks found.")
            return
        self._printTasks(tasks)

    def _showTasks(self) -> None:
        try:
            tasks = self._taskService.listTasks()
        except StorageError as exc:
            print(f"Storage error: {exc}")
            return
        if not tasks:
            print("No tasks yet.")
            return
        self._printTasks(tasks)

    def _editTask(self) -> None:
        taskId = self._promptTaskId("Task id to edit: ")
        if taskId is None:
            return
        title = input("New title: ")
        description = input("New description (optional): ")
        priority = self._promptPriority(None)
        try:
            task = self._taskService.editTask(
                taskId, title, description, priority=priority
            )
        except ValidationError as exc:
            print(f"Cannot edit task: {exc}")
            return
        except TaskNotFoundError as exc:
            print(f"Cannot edit task: {exc}")
            return
        except StorageError as exc:
            print(f"Storage error: {exc}")
            return
        print(f"Updated task #{task.id}: {task.title}")

    def _toggleTask(self) -> None:
        taskId = self._promptTaskId("Task id to toggle: ")
        if taskId is None:
            return
        try:
            task = self._taskService.toggleCompletion(taskId)
        except TaskNotFoundError as exc:
            print(f"Cannot toggle task: {exc}")
            return
        except StorageError as exc:
            print(f"Storage error: {exc}")
            return
        print(f"Task #{task.id} is now {task.status.value}.")

    def _deleteTask(self) -> None:
        taskId = self._promptTaskId("Task id to delete: ")
        if taskId is None:
            return
        try:
            self._taskService.deleteTask(taskId)
        except TaskNotFoundError as exc:
            print(f"Cannot delete task: {exc}")
            return
        except StorageError as exc:
            print(f"Storage error: {exc}")
            return
        print(f"Deleted task #{taskId}.")

    @staticmethod
    def _promptTaskId(prompt: str) -> int | None:
        raw = input(prompt).strip()
        try:
            return int(raw)
        except ValueError:
            print("Please enter a numeric task id.")
            return None

    @staticmethod
    def _promptPriority(default: TaskPriority | None) -> TaskPriority | None:
        if default is TaskPriority.Normal:
            prompt = "Priority (low/normal/high) [normal]: "
        elif default is None:
            prompt = "Priority (low/normal/high) [keep current]: "
        else:
            prompt = "Priority (low/normal/high): "
        raw = input(prompt).strip().lower()
        if not raw:
            return default
        priority = _PRIORITY_CHOICES.get(raw)
        if priority is None:
            print("Invalid priority; using default.")
            return default
        return priority

    @staticmethod
    def _printTasks(tasks: list[Task]) -> None:
        for task in tasks:
            marker = "x" if task.status is TaskStatus.Completed else " "
            print(f"[{marker}] #{task.id} {task.title}")
            if task.description:
                print(f"      {task.description}")


def main() -> None:
    dbPath = os.environ.get("TODO_DB_PATH", "todo.db")
    repository = SqliteTaskRepository(dbPath)
    taskService = TaskService(repository)
    searchService = SearchService(repository)
    TaskCli(taskService, searchService).run()


if __name__ == "__main__":
    main()
