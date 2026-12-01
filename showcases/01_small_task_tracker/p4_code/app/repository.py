"""SQLite persistence layer for the to-do list application."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from typing import Iterator, Optional

from .models import Priority, SearchCriteria, Tag, Task, TaskStatus

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('open', 'done')),
    priority TEXT NOT NULL CHECK (priority IN ('low', 'medium', 'high')),
    created_at TEXT NOT NULL,
    completed_at TEXT NULL,
    due_date TEXT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    PRIMARY KEY (task_id, tag)
);

CREATE INDEX IF NOT EXISTS idx_tasks_title ON tasks (title);
CREATE INDEX IF NOT EXISTS idx_tags_tag ON tags (tag);
"""


class StorageError(Exception):
    """Raised when the SQLite storage layer cannot be used."""


class TaskRepository:
    def __init__(self, db_path: Optional[str] = None) -> None:
        self.db_path = db_path or os.environ.get("TODO_DB_PATH", "./todo.db")
        self._ensure_schema()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            conn.execute("PRAGMA foreign_keys = ON")
            return conn
        except sqlite3.Error as exc:
            raise StorageError(f"cannot open database {self.db_path}: {exc}") from exc

    def _ensure_schema(self) -> None:
        existed = os.path.exists(self.db_path)
        try:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA)
                conn.commit()
            finally:
                conn.close()
        except StorageError:
            raise
        except sqlite3.Error as exc:
            raise StorageError(
                f"cannot initialise database {self.db_path}: {exc}"
            ) from exc
        if not existed:
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass

    def _row_to_task(self, conn: sqlite3.Connection, row: tuple) -> Task:
        task_id, title, state, priority, created_at, completed_at, due_date = row
        tag_rows = conn.execute(
            "SELECT tag FROM tags WHERE task_id = ? ORDER BY tag", (task_id,)
        ).fetchall()
        return Task(
            id=task_id,
            title=title,
            priority=Priority.parse(priority),
            status=TaskStatus.parse(state),
            dueDate=datetime.fromisoformat(due_date) if due_date else None,
            createdAt=datetime.fromisoformat(created_at),
            tags=[Tag(tag_row[0]) for tag_row in tag_rows],
            completedAt=datetime.fromisoformat(completed_at) if completed_at else None,
        )

    def insert(self, task: Task) -> int:
        try:
            with self._connection() as conn:
                cursor = conn.execute(
                    "INSERT INTO tasks (title, state, priority, created_at, completed_at, due_date) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        task.title,
                        task.status.value,
                        task.priority.value,
                        task.createdAt.isoformat(),
                        task.completedAt.isoformat() if task.completedAt else None,
                        task.dueDate.isoformat() if task.dueDate else None,
                    ),
                )
                task_id = int(cursor.lastrowid)
                for tag in task.tags:
                    conn.execute(
                        "INSERT OR IGNORE INTO tags (task_id, tag) VALUES (?, ?)",
                        (task_id, tag.name),
                    )
        except sqlite3.Error as exc:
            raise StorageError(
                f"database write failed at {self.db_path}: {exc}"
            ) from exc
        task.id = task_id
        return task_id

    def update(self, task: Task) -> None:
        if task.id is None:
            raise StorageError("cannot update a task without an id")
        try:
            with self._connection() as conn:
                cursor = conn.execute(
                    "UPDATE tasks SET title = ?, state = ?, priority = ?, "
                    "completed_at = ?, due_date = ? WHERE id = ?",
                    (
                        task.title,
                        task.status.value,
                        task.priority.value,
                        task.completedAt.isoformat() if task.completedAt else None,
                        task.dueDate.isoformat() if task.dueDate else None,
                        task.id,
                    ),
                )
                if cursor.rowcount == 0:
                    raise StorageError(f"task {task.id} not found in {self.db_path}")
                conn.execute("DELETE FROM tags WHERE task_id = ?", (task.id,))
                for tag in task.tags:
                    conn.execute(
                        "INSERT OR IGNORE INTO tags (task_id, tag) VALUES (?, ?)",
                        (task.id, tag.name),
                    )
        except sqlite3.Error as exc:
            raise StorageError(
                f"database write failed at {self.db_path}: {exc}"
            ) from exc

    def deleteById(self, task_id: int) -> None:
        try:
            with self._connection() as conn:
                cursor = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
                if cursor.rowcount == 0:
                    raise StorageError(f"task {task_id} not found in {self.db_path}")
        except sqlite3.Error as exc:
            raise StorageError(
                f"database write failed at {self.db_path}: {exc}"
            ) from exc

    def findById(self, task_id: int) -> Optional[Task]:
        try:
            with self._connection() as conn:
                row = conn.execute(
                    "SELECT id, title, state, priority, created_at, completed_at, due_date "
                    "FROM tasks WHERE id = ?",
                    (task_id,),
                ).fetchone()
                if row is None:
                    return None
                return self._row_to_task(conn, row)
        except sqlite3.Error as exc:
            raise StorageError(
                f"database read failed at {self.db_path}: {exc}"
            ) from exc

    def findAll(self, criteria: Optional[SearchCriteria] = None) -> list[Task]:
        return self.search(criteria or SearchCriteria())

    def search(self, criteria: SearchCriteria) -> list[Task]:
        clauses: list[str] = []
        params: list[object] = []
        if criteria.query:
            clauses.append("LOWER(t.title) LIKE ?")
            params.append(f"%{criteria.query.strip().lower()}%")
        if criteria.priority is not None:
            clauses.append("t.priority = ?")
            params.append(criteria.priority.value)
        if criteria.status is not None:
            clauses.append("t.state = ?")
            params.append(criteria.status.value)
        if criteria.overdueOnly:
            clauses.append(
                "t.due_date IS NOT NULL AND t.state = 'open' AND t.due_date < ?"
            )
            params.append(date.today().isoformat())
        for tag in criteria.tags:
            clauses.append(
                "EXISTS (SELECT 1 FROM tags x WHERE x.task_id = t.id AND x.tag = ?)"
            )
            params.append(str(tag).strip().lower())
        sql = (
            "SELECT t.id, t.title, t.state, t.priority, t.created_at, "
            "t.completed_at, t.due_date FROM tasks t"
        )
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY t.created_at ASC, t.id ASC"
        try:
            with self._connection() as conn:
                rows = conn.execute(sql, params).fetchall()
                return [self._row_to_task(conn, row) for row in rows]
        except sqlite3.Error as exc:
            raise StorageError(
                f"database read failed at {self.db_path}: {exc}"
            ) from exc

    def findOverdue(self, today: date | datetime) -> list[Task]:
        reference = today.date() if isinstance(today, datetime) else today
        try:
            with self._connection() as conn:
                rows = conn.execute(
                    "SELECT id, title, state, priority, created_at, completed_at, due_date "
                    "FROM tasks WHERE due_date IS NOT NULL AND state = 'open' "
                    "AND due_date < ? ORDER BY created_at ASC, id ASC",
                    (reference.isoformat(),),
                ).fetchall()
                return [self._row_to_task(conn, row) for row in rows]
        except sqlite3.Error as exc:
            raise StorageError(
                f"database read failed at {self.db_path}: {exc}"
            ) from exc
