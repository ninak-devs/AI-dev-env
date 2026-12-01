"""Domain model for the offline to-do list application."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Iterable, Optional

MAX_TITLE_LENGTH = 200
MAX_TAG_LENGTH = 50


class Priority(Enum):
    low = "low"
    medium = "medium"
    high = "high"

    @classmethod
    def parse(cls, value: object) -> "Priority":
        if isinstance(value, cls):
            return value
        if value is None:
            return cls.medium
        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            raise ValueError(
                f"invalid priority {value!r}: expected one of low, medium, high"
            ) from exc


class TaskStatus(Enum):
    Open = "open"
    Completed = "done"

    @classmethod
    def parse(cls, value: object) -> "TaskStatus":
        if isinstance(value, cls):
            return value
        if value is None:
            return cls.Open
        text = str(value).strip().lower()
        for member in cls:
            if member.value == text or member.name.lower() == text:
                return member
        raise ValueError(f"invalid status {value!r}: expected open or done")


@dataclass
class Tag:
    name: str

    def __post_init__(self) -> None:
        self.name = self.normalise()

    def normalise(self) -> str:
        if not isinstance(self.name, str):
            raise ValueError("tag name must be a string")
        normalised = self.name.strip().lower()
        if not normalised:
            raise ValueError("tag name must not be empty")
        if len(normalised) > MAX_TAG_LENGTH:
            raise ValueError(
                f"tag must be at most {MAX_TAG_LENGTH} characters (got {len(normalised)})"
            )
        return normalised


def normalise_tags(tags: Optional[Iterable[object]]) -> list[Tag]:
    """Normalise a comma-separated string or iterable into unique Tag objects."""
    if tags is None:
        return []
    if isinstance(tags, str):
        raw: list[object] = tags.split(",")
    else:
        raw = list(tags)
    seen: set[str] = set()
    result: list[Tag] = []
    for item in raw:
        if isinstance(item, Tag):
            tag = item
        else:
            text = str(item).strip()
            if not text:
                continue
            tag = Tag(text)
        if tag.name in seen:
            continue
        seen.add(tag.name)
        result.append(tag)
    return result


@dataclass
class Task:
    id: Optional[int] = None
    title: str = ""
    priority: Priority = Priority.medium
    status: TaskStatus = TaskStatus.Open
    dueDate: Optional[datetime] = None
    createdAt: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    tags: list[Tag] = field(default_factory=list)
    completedAt: Optional[datetime] = None

    @classmethod
    def create(
        cls,
        title: str,
        priority: Priority = Priority.medium,
        tags: Optional[Iterable[object]] = None,
        dueDate: Optional[datetime] = None,
    ) -> "Task":
        return cls(
            id=None,
            title=title,
            priority=priority if isinstance(priority, Priority) else Priority.parse(priority),
            status=TaskStatus.Open,
            dueDate=dueDate,
            createdAt=datetime.now(timezone.utc),
            tags=normalise_tags(tags),
            completedAt=None,
        )

    def edit(
        self,
        title: Optional[str] = None,
        priority: Optional[Priority] = None,
        tags: Optional[Iterable[object]] = None,
        dueDate: Optional[datetime] = None,
    ) -> None:
        if title is not None:
            self.title = title
        if priority is not None:
            self.priority = priority if isinstance(priority, Priority) else Priority.parse(priority)
        if tags is not None:
            self.tags = normalise_tags(tags)
        if dueDate is not None:
            self.dueDate = dueDate

    def markDone(self) -> None:
        self.status = TaskStatus.Completed
        self.completedAt = datetime.now(timezone.utc)

    def reopen(self) -> None:
        self.status = TaskStatus.Open
        self.completedAt = None

    def delete(self) -> None:
        self.id = None
        self.tags = []

    def isOverdue(self, today: date | datetime) -> bool:
        if self.dueDate is None or self.status != TaskStatus.Open:
            return False
        due = self.dueDate.date() if isinstance(self.dueDate, datetime) else self.dueDate
        reference = today.date() if isinstance(today, datetime) else today
        return due < reference


@dataclass
class SearchCriteria:
    query: Optional[str] = None
    priority: Optional[Priority] = None
    status: Optional[TaskStatus] = None
    overdueOnly: bool = False
    tags: list[str] = field(default_factory=list)

    def matches(self, task: Task) -> bool:
        if self.query:
            if self.query.strip().lower() not in task.title.lower():
                return False
        if self.priority is not None and task.priority != self.priority:
            return False
        if self.status is not None and task.status != self.status:
            return False
        if self.overdueOnly and not task.isOverdue(date.today()):
            return False
        if self.tags:
            task_tags = {tag.name for tag in task.tags}
            for tag in self.tags:
                if str(tag).strip().lower() not in task_tags:
                    return False
        return True
