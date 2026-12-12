"""Persistence layer: TaskRepository interface and its SQLite implementation."""
from __future__ import annotations

import os
import sqlite3
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional

from .models import (
    SearchQuery,
    StatusFilter,
    StorageError,
    Task,
    TaskNotFoundError,
    TaskPriority,
    TaskStatus,
)

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL,
    priority    TEXT    NOT NULL DEFAULT 'Normal',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
)
"""

_ORDER_BY = (
    " ORDER BY CASE priority"
    " WHEN 'High' THEN 0"
    " WHEN 'Normal' THEN 1"
    " WHEN 'Low' THEN 2"
    " ELSE 1 END, id"
)


def _row_to_task(row: sqlite3.Row) -> Task:
    return Task(
        id=int(row["id"]),
        title=row["title"],
        description=row["description"] or "",
        status=TaskStatus(row["status"]),
        createdAt=datetime.fromisoformat(row["created_at"]),
        updatedAt=datetime.fromisoformat(row["updated_at"]),
        priority=TaskPriority(row["priority"]),
    )


class TaskRepository(ABC):
    """Abstract persistence contract for tasks."""

    @abstractmethod
    def open(self) -> bool:
        """Open the underlying store. Raises StorageError on failure."""

    @abstractmethod
    def findAll(self) -> list[Task]:
        """Return every stored task."""

    @abstractmethod
    def findById(self, taskId: int) -> Task:
        """Return one task or raise TaskNotFoundError."""

    @abstractmethod
    def save(self, task: Task) -> Task:
        """Insert or update *task* and return it with its id populated."""

    @abstractmethod
    def delete(self, taskId: int) -> None:
        """Delete a task or raise TaskNotFoundError."""

    @abstractmethod
    def search(self, query: SearchQuery) -> list[Task]:
        """Return tasks matching the query text and completion filter."""


class SqliteTaskRepository(TaskRepository):
    """Single-file local SQLite implementation of TaskRepository."""

    def __init__(self, dbPath: str) -> None:
        if not isinstance(dbPath, str) or not dbPath.strip():
            raise ValueError("dbPath must be a non-empty string")
        self._dbPath = dbPath
        self._conn: Optional[sqlite3.Connection] = None

    @property
    def dbPath(self) -> str:
        return self._dbPath

    def open(self) -> bool:
        if self._conn is not None:
            return True

        path = self._dbPath
        try:
            if os.path.exists(path):
                if not os.path.isfile(path):
                    raise StorageError(
                        f"Cannot open data file '{path}': it is not a regular file."
                    )
                if not os.access(path, os.R_OK | os.W_OK):
                    raise StorageError(
                        f"Cannot open data file '{path}': permission denied."
                    )
            else:
                parent = os.path.dirname(os.path.abspath(path))
                if not os.path.isdir(parent):
                    raise StorageError(
                        f"Cannot open data file '{path}': directory does not exist."
                    )
        except OSError as exc:
            raise StorageError(f"Cannot open data file '{path}': {exc}") from exc

        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(path)
            conn.row_factory = sqlite3.Row
            conn.execute(_CREATE_TABLE)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
            if "priority" not in columns:
                conn.execute(
                    "ALTER TABLE tasks ADD COLUMN priority TEXT NOT NULL DEFAULT 'Normal'"
                )
            conn.commit()
        except sqlite3.Error as exc:
            if conn is not None:
                conn.close()
            raise StorageError(f"Cannot open data file '{path}': {exc}") from exc

        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

        self._conn = conn
        return True

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise StorageError("The task database is not open.")
        return self._conn

    def findAll(self) -> list[Task]:
        conn = self._require_conn()
        try:
            rows = conn.execute("SELECT * FROM tasks" + _ORDER_BY).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"Could not read tasks: {exc}") from exc
        return [_row_to_task(row) for row in rows]

    def findById(self, taskId: int) -> Task:
        conn = self._require_conn()
        try:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (taskId,)).fetchone()
        except sqlite3.Error as exc:
            raise StorageError(f"Could not read task {taskId}: {exc}") from exc
        if row is None:
            raise TaskNotFoundError(f"No task with id {taskId}.")
        return _row_to_task(row)

    def save(self, task: Task) -> Task:
        if not isinstance(task, Task):
            raise TypeError("save() expects a Task instance")
        conn = self._require_conn()
        now = datetime.now(timezone.utc)
        try:
            if task.id is None:
                cursor = conn.execute(
                    "INSERT INTO tasks (title, description, status, priority, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        task.title,
                        task.description,
                        task.status.value,
                        task.priority.value,
                        task.createdAt.isoformat(),
                        now.isoformat(),
                    ),
                )
                task.id = int(cursor.lastrowid)
                task.updatedAt = now
                conn.commit()
            else:
                cursor = conn.execute(
                    "UPDATE tasks SET title = ?, description = ?, status = ?, priority = ?, updated_at = ? "
                    "WHERE id = ?",
                    (
                        task.title,
                        task.description,
                        task.status.value,
                        task.priority.value,
                        now.isoformat(),
                        task.id,
                    ),
                )
                if cursor.rowcount == 0:
                    conn.rollback()
                    raise TaskNotFoundError(f"No task with id {task.id}.")
                task.updatedAt = now
                conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise StorageError(f"Could not save task: {exc}") from exc
        return task

    def delete(self, taskId: int) -> None:
        conn = self._require_conn()
        try:
            cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (taskId,))
            if cursor.rowcount == 0:
                conn.rollback()
                raise TaskNotFoundError(f"No task with id {taskId}.")
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise StorageError(f"Could not delete task {taskId}: {exc}") from exc

    def search(self, query: SearchQuery) -> list[Task]:
        if not isinstance(query, SearchQuery):
            raise TypeError("search() expects a SearchQuery instance")
        conn = self._require_conn()

        sql = "SELECT * FROM tasks WHERE 1 = 1"
        params: list[object] = []

        if not query.isBlank():
            needle = query.text.strip().lower()
            escaped = (
                needle.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{escaped}%"
            sql += (
                " AND (lower(title) LIKE ? ESCAPE '\\'"
                " OR lower(description) LIKE ? ESCAPE '\\')"
            )
            params.extend([pattern, pattern])

        if query.filter is StatusFilter.OpenOnly:
            sql += " AND status = ?"
            params.append(TaskStatus.Open.value)
        elif query.filter is StatusFilter.CompletedOnly:
            sql += " AND status = ?"
            params.append(TaskStatus.Completed.value)

        sql += _ORDER_BY

        try:
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"Could not search tasks: {exc}") from exc
        return [_row_to_task(row) for row in rows]
