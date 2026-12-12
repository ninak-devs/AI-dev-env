'''Tests for CR-1: task priority (low/normal/high) and ordering.'''
from __future__ import annotations

import sqlite3

import pytest

from app.cli import TaskCli
from app.models import Task, TaskPriority
from app.repository import SqliteTaskRepository
from app.service import SearchService, TaskService


@pytest.fixture
def cli(repo):
    return TaskCli(TaskService(repo), SearchService(repo))


def _run_cli(cli, monkeypatch, menu_choices, *, title='', description='', priority='', task_id=None):
    menu_iter = iter(menu_choices)
    prompts = []

    def fake_input(prompt=''):
        prompts.append(prompt)
        p = prompt.lower()
        if 'choose an option' in p:
            return next(menu_iter)
        if 'task id' in p:
            return str(task_id)
        if 'title' in p:
            return title
        if 'description' in p:
            return description
        if 'priority' in p:
            return priority
        return ''

    monkeypatch.setattr('builtins.input', fake_input)
    cli.run()
    return prompts


def test_new_task_defaults_to_normal_priority():
    task = Task(title='Something')
    assert task.priority is TaskPriority.Normal


def test_create_task_defaults_to_normal_priority(service):
    task = service.createTask('Normal task')
    assert task.priority is TaskPriority.Normal
    assert service.listTasks()[0].priority is TaskPriority.Normal


def test_create_task_with_high_priority(service):
    task = service.createTask('High task', 'desc', priority=TaskPriority.High)
    assert task.priority is TaskPriority.High
    stored = service.listTasks()[0]
    assert stored.priority is TaskPriority.High


def test_create_task_with_low_priority(service):
    task = service.createTask('Low task', priority=TaskPriority.Low)
    assert task.priority is TaskPriority.Low
    assert service.listTasks()[0].priority is TaskPriority.Low


def test_edit_task_changes_priority(service):
    task = service.createTask('Task', 'desc')
    updated = service.editTask(task.id, 'Task', 'desc', priority=TaskPriority.High)
    assert updated.priority is TaskPriority.High
    assert service.listTasks()[0].priority is TaskPriority.High


def test_edit_task_can_set_low_priority(service):
    task = service.createTask('Task', priority=TaskPriority.High)
    updated = service.editTask(task.id, 'Task', priority=TaskPriority.Low)
    assert updated.priority is TaskPriority.Low
    assert service.listTasks()[0].priority is TaskPriority.Low


def test_list_tasks_orders_high_priority_first(service):
    service.createTask('Normal task')
    service.createTask('High task', priority=TaskPriority.High)
    service.createTask('Low task', priority=TaskPriority.Low)
    titles = [t.title for t in service.listTasks()]
    assert titles == ['High task', 'Normal task', 'Low task']


def test_list_tasks_orders_same_priority_by_id(service):
    service.createTask('High A', priority=TaskPriority.High)
    service.createTask('High B', priority=TaskPriority.High)
    service.createTask('Normal', priority=TaskPriority.Normal)
    titles = [t.title for t in service.listTasks()]
    assert titles == ['High A', 'High B', 'Normal']


def test_repository_find_all_orders_high_priority_first(repo):
    repo.save(Task(title='Normal'))
    repo.save(Task(title='High', priority=TaskPriority.High))
    repo.save(Task(title='Low', priority=TaskPriority.Low))
    assert [t.title for t in repo.findAll()] == ['High', 'Normal', 'Low']


def test_priority_survives_restart(tmp_path):
    path = str(tmp_path / 'todo.db')
    repo = SqliteTaskRepository(path)
    repo.open()
    service = TaskService(repo)
    service.createTask('High task', priority=TaskPriority.High)

    repo2 = SqliteTaskRepository(path)
    repo2.open()
    service2 = TaskService(repo2)
    stored = service2.listTasks()[0]
    assert stored.priority is TaskPriority.High


def test_schema_has_priority_column(repo, db_path):
    conn = sqlite3.connect(db_path)
    try:
        columns = [row[1] for row in conn.execute('PRAGMA table_info(tasks)')]
    finally:
        conn.close()
    assert 'priority' in columns


def test_cli_prompts_for_priority_on_create(cli, repo, monkeypatch, capsys):
    prompts = _run_cli(
        cli,
        monkeypatch,
        ['2', '0'],
        title='Task',
        description='',
        priority='normal',
    )
    assert any('priority' in p.lower() for p in prompts)


def test_cli_create_task_with_high_priority(cli, repo, monkeypatch, capsys):
    _run_cli(
        cli,
        monkeypatch,
        ['2', '0'],
        title='High task',
        description='desc',
        priority='high',
    )
    tasks = repo.findAll()
    assert len(tasks) == 1
    assert tasks[0].priority is TaskPriority.High


def test_cli_create_task_defaults_to_normal_priority(cli, repo, monkeypatch, capsys):
    _run_cli(
        cli,
        monkeypatch,
        ['2', '0'],
        title='Normal task',
        description='',
        priority='',
    )
    tasks = repo.findAll()
    assert len(tasks) == 1
    assert tasks[0].priority is TaskPriority.Normal


def test_cli_prompts_for_priority_on_edit(cli, service, monkeypatch, capsys):
    task = service.createTask('Task', 'desc')
    prompts = _run_cli(
        cli,
        monkeypatch,
        ['3', '0'],
        title='Task',
        description='desc',
        priority='normal',
        task_id=task.id,
    )
    assert any('priority' in p.lower() for p in prompts)


def test_cli_edit_task_changes_priority(cli, service, repo, monkeypatch, capsys):
    task = service.createTask('Task', 'desc')
    _run_cli(
        cli,
        monkeypatch,
        ['3', '0'],
        title='Task',
        description='desc',
        priority='high',
        task_id=task.id,
    )
    stored = repo.findAll()[0]
    assert stored.priority is TaskPriority.High
