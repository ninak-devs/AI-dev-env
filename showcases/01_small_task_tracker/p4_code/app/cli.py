"""Command-line interface for the offline to-do list application."""

from __future__ import annotations

import argparse
import sys

from .models import Priority, SearchCriteria, TaskStatus
from .repository import StorageError, TaskRepository
from .service import NotFoundError, TaskService, ValidationError

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_STORAGE = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="todo",
        description="Offline single-user to-do list backed by SQLite.",
        epilog=(
            "Exit codes: 0 success, 2 invalid input or unknown task, "
            "3 storage failure."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Create a task")
    p_add.add_argument("--title", required=True, help="Task title (1-200 characters)")
    p_add.add_argument("--tags", default=None, help="Comma-separated tags")
    p_add.add_argument(
        "--priority", default="medium", choices=[p.value for p in Priority]
    )
    p_add.add_argument("--due", default=None, help="ISO-8601 due date")

    p_list = sub.add_parser("list", help="List tasks")
    group = p_list.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true", help="Show all tasks (default)")
    group.add_argument("--open", dest="state", action="store_const", const="open")
    group.add_argument("--done", dest="state", action="store_const", const="done")
    p_list.add_argument("--overdue", action="store_true")

    p_update = sub.add_parser("update", help="Update a task")
    p_update.add_argument("id", type=int)
    p_update.add_argument("--title", default=None)
    p_update.add_argument("--tags", default=None)
    p_update.add_argument(
        "--priority", default=None, choices=[p.value for p in Priority]
    )
    p_update.add_argument("--due", default=None)

    p_done = sub.add_parser("done", help="Mark a task as done")
    p_done.add_argument("id", type=int)

    p_reopen = sub.add_parser("reopen", help="Reopen a completed task")
    p_reopen.add_argument("id", type=int)

    p_delete = sub.add_parser("delete", help="Delete a task permanently")
    p_delete.add_argument("id", type=int)

    p_search = sub.add_parser("search", help="Search tasks by title and/or tags")
    p_search.add_argument(
        "query", nargs="?", default=None, help="Case-insensitive title substring"
    )
    p_search.add_argument(
        "--tag",
        dest="tags",
        action="append",
        default=[],
        help="Tag filter (repeatable, AND semantics)",
    )
    p_search.add_argument("--state", choices=["open", "done"], default=None)
    p_search.add_argument(
        "--priority", choices=[p.value for p in Priority], default=None
    )
    p_search.add_argument("--overdue", action="store_true")

    return parser


def _print_tasks(tasks, empty_message: str) -> None:
    if not tasks:
        print(empty_message)
        return
    for task in tasks:
        tags = ",".join(tag.name for tag in task.tags) if task.tags else "-"
        print(f"{task.id}\t{task.status.value}\t{task.title}\t[{tags}]")


def _warn_overdue(service: TaskService) -> None:
    overdue = service.listOverdue()
    if not overdue:
        return
    count = len(overdue)
    noun = "task" if count == 1 else "tasks"
    titles = ", ".join(task.title for task in overdue)
    print(f"Warning: {count} overdue {noun}: {titles}", file=sys.stderr)


def dispatch(args: argparse.Namespace, service: TaskService) -> int:
    if args.command == "add":
        task = service.createTask(
            args.title, priority=args.priority, tags=args.tags, dueDate=args.due
        )
        print(task.id)
        return EXIT_OK

    if args.command == "list":
        criteria = SearchCriteria()
        state = getattr(args, "state", None)
        if state == "open":
            criteria.status = TaskStatus.Open
        elif state == "done":
            criteria.status = TaskStatus.Completed
        if args.overdue:
            criteria.overdueOnly = True
        _print_tasks(service.listTasks(criteria), "No tasks found.")
        _warn_overdue(service)
        return EXIT_OK

    if args.command == "update":
        task = service.updateTask(
            args.id,
            title=args.title,
            priority=args.priority,
            tags=args.tags,
            dueDate=args.due,
        )
        print(task.id)
        return EXIT_OK

    if args.command == "done":
        task = service.markDone(args.id)
        print(task.id)
        return EXIT_OK

    if args.command == "reopen":
        task = service.reopen(args.id)
        print(task.id)
        return EXIT_OK

    if args.command == "delete":
        service.deleteTask(args.id)
        print(f"deleted {args.id}")
        return EXIT_OK

    if args.command == "search":
        criteria = SearchCriteria(
            query=args.query,
            priority=Priority(args.priority) if args.priority else None,
            status=TaskStatus.parse(args.state) if args.state else None,
            overdueOnly=args.overdue,
            tags=list(args.tags),
        )
        _print_tasks(service.search(criteria), "No matching tasks found.")
        _warn_overdue(service)
        return EXIT_OK

    raise ValidationError(f"unknown command {args.command!r}")


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        repository = TaskRepository()
        service = TaskService(repository)
        return dispatch(args, service)
    except ValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except NotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except StorageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_STORAGE


if __name__ == "__main__":
    sys.exit(main())
