'''Persistence across app restarts (REQ-3.1, REQ-1.5).'''
from __future__ import annotations

from app.models import SearchQuery, TaskStatus
from app.repository import SqliteTaskRepository
from app.service import SearchService, TaskService


def _restart(path):
    repo = SqliteTaskRepository(path)
    repo.open()
    return repo, TaskService(repo), SearchService(repo)


def test_created_task_survives_restart(tmp_path):
    path = str(tmp_path / 'todo.db')
    repo = SqliteTaskRepository(path)
    repo.open()
    service = TaskService(repo)
    task = service.createTask('Persisted task', 'with description')

    _, service2, _ = _restart(path)
    tasks = service2.listTasks()
    assert len(tasks) == 1
    assert tasks[0].id == task.id
    assert tasks[0].title == 'Persisted task'
    assert tasks[0].description == 'with description'
    assert tasks[0].status is TaskStatus.Open


def test_edit_survives_restart(tmp_path):
    path = str(tmp_path / 'todo.db')
    repo = SqliteTaskRepository(path)
    repo.open()
    service = TaskService(repo)
    task = service.createTask('Before')
    service.editTask(task.id, 'After', 'new desc')

    _, service2, _ = _restart(path)
    stored = service2.listTasks()[0]
    assert stored.title == 'After'
    assert stored.description == 'new desc'


def test_completion_survives_restart(tmp_path):
    path = str(tmp_path / 'todo.db')
    repo = SqliteTaskRepository(path)
    repo.open()
    service = TaskService(repo)
    task = service.createTask('Toggle')
    service.toggleCompletion(task.id)

    _, service2, _ = _restart(path)
    assert service2.listTasks()[0].status is TaskStatus.Completed


def test_delete_survives_restart(tmp_path):
    path = str(tmp_path / 'todo.db')
    repo = SqliteTaskRepository(path)
    repo.open()
    service = TaskService(repo)
    service.createTask('Keep')
    gone = service.createTask('Gone')
    service.deleteTask(gone.id)

    _, service2, search2 = _restart(path)
    assert [t.title for t in service2.listTasks()] == ['Keep']
    assert search2.search(SearchQuery(text='gone')) == []
