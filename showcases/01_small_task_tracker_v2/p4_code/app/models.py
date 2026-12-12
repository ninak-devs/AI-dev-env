"""Domain model for the personal to-do application.

Realises the UML classes Task, TaskStatus, StatusFilter and SearchQuery.
"""
from __future__ import annotations

import enum
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

MAX_TITLE_LENGTH = 100


class TaskStatus(enum.Enum):
    """Completion state of a task."""

    Open = "Open"
    Completed = "Completed"


class TaskPriority(enum.Enum):
    """Importance of a task."""

    Low = "Low"
    Normal = "Normal"
    High = "High"


class StatusFilter(enum.Enum):
    """Completion filter applied to a search."""

    All = "All"
    OpenOnly = "OpenOnly"
    CompletedOnly = "CompletedOnly"


class ValidationError(ValueError):
    """Raised when user supplied data fails validation."""


class StorageError(RuntimeError):
    """Raised when the local SQLite store cannot be used."""


class TaskNotFoundError(LookupError):
    """Raised when a task id does not exist."""


@dataclass
class ValidationResult:
    """Outcome of validating a task title."""

    is_valid: bool
    message: str = ""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Task:
    """A single personal to-do item."""

    id: Optional[int] = None
    title: str = ""
    description: str = ""
    status: TaskStatus = TaskStatus.Open
    createdAt: datetime = field(default_factory=_utcnow)
    updatedAt: datetime = field(default_factory=_utcnow)
    priority: TaskPriority = TaskPriority.Normal

    @staticmethod
    def isValidTitle(title: str) -> bool:
        """Return True when *title* is 1-100 non-whitespace characters."""
        if not isinstance(title, str):
            return False
        if not title.strip():
            return False
        return len(title) <= MAX_TITLE_LENGTH

    def toggleStatus(self) -> None:
        """Flip the task between Open and Completed."""
        if self.status is TaskStatus.Open:
            self.status = TaskStatus.Completed
        else:
            self.status = TaskStatus.Open
        self.updatedAt = _utcnow()


@dataclass
class SearchQuery:
    """A text query combined with a completion-state filter."""

    text: str = ""
    filter: StatusFilter = StatusFilter.All

    def isBlank(self) -> bool:
        """True when the query carries no usable text."""
        return not self.text or not self.text.strip()

    def matches(self, task: Task) -> bool:
        """True when *task* satisfies both the text and the filter."""
        if self.filter is StatusFilter.OpenOnly and task.status is not TaskStatus.Open:
            return False
        if self.filter is StatusFilter.CompletedOnly and task.status is not TaskStatus.Completed:
            return False
        if self.isBlank():
            return True
        needle = self.text.strip().lower()
        if needle in task.title.lower():
            return True
        return needle in (task.description or "").lower()
