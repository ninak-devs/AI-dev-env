"""Business logic and input validation for the to-do list application."""

from __future__ import annotations

from datetime import date, datetime
from typing import Iterable, Optional

from .models import (
    MAX_TAG_LENGTH,
    MAX_TITLE_LENGTH,
    Priority,
    SearchCriteria,
    Tag,
    Task,
    TaskStatus,
    normalise_tags,
)
from .repository import TaskRepository


class ValidationError(Exception):
    """Raised when user-supplied input fails validation."""


class NotFoundError(Exception):
    """Raised when a requested task does not exist."""


def validate_title(title: object) -> str:
    if not isinstance(title, str):
        raise ValidationError("title must be a string")
    cleaned = title.strip()
    if not cleaned:
        raise ValidationError("title must not be empty")
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise ValidationError(
            f"title must be at most {MAX_TITLE_LENGTH} characters (got {len(cleaned)})"
        )
    return cleaned


def validate_tags(tags: Optional[Iterable[object]]) -> list[Tag]:
    try:
        return normalise_tags(tags)
    except ValueError as exc:
        raise ValidationError(f"tag invalid: {exc}") from exc


def parse_due_date(value: object) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    try:
        return datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise ValidationError(
            f"due date {value!r} is not a valid ISO-8601 date"
        ) from exc


def parse_priority(value: object) -> Priority:
    try:
        return Priority.parse(value)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def parse_status(value: object) -> Optional[TaskStatus]:
    if value is None:
        return None
    try:
        return TaskStatus.parse(value)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


class TaskService:
    def __init__(self, repository: TaskRepository) -> None:
        self.repository = repository

    def createTask(
        self,
        title: object,
        priority: object = Priority.medium,
        tags: Optional[Iterable[object]] = None,
        dueDate: object = None,
    ) -> Task:
        task = Task.create(
            validate_title(title),
            parse_priority(priority),
            validate_tags(tags),
            parse_due_date(dueDate),
        )
        self.repository.insert(task)
        return task

    def updateTask(
        self,
        task_id: int,
        title: object = None,
        priority: object = None,
        tags: Optional[Iterable[object]] = None,
        dueDate: object = None,
    ) -> Task:
        task = self.getTask(task_id)
        task.edit(
            validate_title(title) if title is not None else None,
            parse_priority(priority) if priority is not None else None,
            validate_tags(tags) if tags is not None else None,
            parse_due_date(dueDate) if dueDate is not None else None,
        )
        self.repository.update(task)
        return task

    def markDone(self, task_id: int) -> Task:
        task = self.getTask(task_id)
        task.markDone()
        self.repository.update(task)
        return task

    def reopen(self, task_id: int) -> Task:
        task = self.getTask(task_id)
        task.reopen()
        self.repository.update(task)
        return task

    def deleteTask(self, task_id: int) -> None:
        self.getTask(task_id)
        self.repository.deleteById(task_id)

    def getTask(self, task_id: object) -> Task:
        if not isinstance(task_id, int) or isinstance(task_id, bool):
            raise ValidationError(f"id must be an integer (got {task_id!r})")
        task = self.repository.findById(task_id)
        if task is None:
            raise NotFoundError(f"task {task_id} not found")
        return task

    def listTasks(self, criteria: Optional[SearchCriteria] = None) -> list[Task]:
        return self.repository.findAll(criteria)

    def search(self, criteria: SearchCriteria) -> list[Task]:
        return self.repository.search(criteria)

    def listOverdue(self, today: Optional[date | datetime] = None) -> list[Task]:
        return self.repository.findOverdue(today or date.today())
