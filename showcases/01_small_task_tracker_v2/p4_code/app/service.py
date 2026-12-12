"""Business logic: title validation, task commands and search."""
from __future__ import annotations

from .models import (
    MAX_TITLE_LENGTH,
    SearchQuery,
    StorageError,
    Task,
    TaskPriority,
    TaskStatus,
    ValidationError,
    ValidationResult,
)
from .repository import TaskRepository


class TitleValidator:
    """Validates task titles according to REQ-1.1 / REQ-4.1."""

    def validate(self, title: str) -> ValidationResult:
        if not isinstance(title, str):
            return ValidationResult(False, "Title must be text.")
        if not title.strip():
            return ValidationResult(False, "Title must not be empty.")
        if len(title) > MAX_TITLE_LENGTH:
            return ValidationResult(
                False, f"Title must be {MAX_TITLE_LENGTH} characters or fewer."
            )
        return ValidationResult(True, "")


class TaskService:
    """Create, edit, complete, delete and list tasks."""

    def __init__(
        self, repository: TaskRepository, validator: TitleValidator | None = None
    ) -> None:
        self._repository = repository
        self._validator = validator if validator is not None else TitleValidator()

    def start(self) -> None:
        """Open the store; raises StorageError when it cannot be opened."""
        if not self._repository.open():
            raise StorageError("The task database could not be opened.")

    def _validated_title(self, title: str) -> str:
        result = self._validator.validate(title)
        if not result.is_valid:
            raise ValidationError(result.message)
        return title

    def createTask(
        self,
        title: str,
        description: str = "",
        priority: TaskPriority = TaskPriority.Normal,
    ) -> Task:
        self._validated_title(title)
        if priority is None:
            priority = TaskPriority.Normal
        task = Task(
            title=title,
            description=description or "",
            status=TaskStatus.Open,
            priority=priority,
        )
        return self._repository.save(task)

    def editTask(
        self,
        taskId: int,
        title: str,
        description: str = "",
        priority: TaskPriority | None = None,
    ) -> Task:
        self._validated_title(title)
        task = self._repository.findById(taskId)
        task.title = title
        task.description = description or ""
        if priority is not None:
            task.priority = priority
        return self._repository.save(task)

    def toggleCompletion(self, taskId: int) -> Task:
        task = self._repository.findById(taskId)
        task.toggleStatus()
        return self._repository.save(task)

    def deleteTask(self, taskId: int) -> None:
        self._repository.delete(taskId)

    def listTasks(self) -> list[Task]:
        return self._repository.findAll()


class SearchService:
    """Search tasks by text and completion filter."""

    def __init__(self, repository: TaskRepository) -> None:
        self._repository = repository

    def search(self, query: SearchQuery) -> list[Task]:
        if not isinstance(query, SearchQuery):
            raise TypeError("search() expects a SearchQuery instance")
        return self._repository.search(query)
