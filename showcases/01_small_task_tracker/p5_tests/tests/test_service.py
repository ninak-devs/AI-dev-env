'''Tests for TaskService and TitleValidator (REQ-1.1 - REQ-1.5, REQ-4.1).'''
from __future__ import annotations

import pytest

from app.models import (
    StorageError,
    Task,
    TaskNotFoundError,
    TaskStatus,
    ValidationError,
)
from app.repository import TaskRepository
from app.service import TaskService, TitleValidator


class _UnopenableRepository(TaskRepository):
    '''Repository whose open() reports failure.'''

    def open(self):
        return False

    def findAll(self):
        return []

    def findById(self, taskId):
        raise TaskNotFoundError(taskId)

    def save(self, task):
        raise StorageError('not available')

    def delete(self, taskId):
        raise StorageError('not available')

    def search(self, query):
        return []


def test_validator_accepts_boundary_titles():
    validator = TitleValidator()
    assert validator.validate('a').is_valid is True
    assert validator.validate('x' * 100).is_valid is True


@pytest.mark.parametrize('title', ['', '   ', '\t', 'x' * 101])
def test_validator_rejects_bad_titles(title):
    result = TitleValidator().validate(title)
    assert result.is_valid is False
    assert result.message
    assert len(result.message) <= 200


def test_validator_rejects_non_string():
    assert TitleValidator().validate(None).is_valid is False


def test_start_raises_storage_error_when_open_fails():
    with pytest.raises(StorageError):
        TaskService(_UnopenableRepository()).start()


def test_start_succeeds(repo):
    TaskService(repo).start()


def test_create_task_happy_path(service):
    task = service.createTask('Buy milk', 'from the shop')
    assert task.id is not None
    assert task.title == 'Buy milk'
    assert task.description == 'from the shop'
    assert task.status is TaskStatus.Open
    stored = service.listTasks()
    assert len(stored) == 1
    assert stored[0].id == task.id


def test_create_task_without_description(service):
    task = service.createTask('Only title')
    assert task.description == ''


def test_create_task_with_none_description(service):
    task = service.createTask('Only title', None)
    assert task.description == ''


def test_create_task_accepts_100_char_title(service):
    title = 'x' * 100
    task = service.createTask(title)
    assert task.title == title


@pytest.mark.parametrize('title', ['', '   ', '\t\n ', 'x' * 101])
def test_create_task_rejects_invalid_title(service, title):
    with pytest.raises(ValidationError) as excinfo:
        service.createTask(title, 'desc')
    assert str(excinfo.value)
    assert service.listTasks() == []


def test_create_task_rejects_none_title(service):
    with pytest.raises(ValidationError):
        service.createTask(None)
    assert service.listTasks() == []


def test_edit_task_persists_new_values(service):
    task = service.createTask('Old', 'old desc')
    updated = service.editTask(task.id, 'New', 'new desc')
    assert updated.title == 'New'
    assert updated.description == 'new desc'
    stored = service.listTasks()[0]
    assert stored.title == 'New'
    assert stored.description == 'new desc'


@pytest.mark.parametrize('bad', ['', '   ', 'x' * 101])
def test_edit_task_rejects_invalid_title(service, bad):
    task = service.createTask('Original', 'keep')
    with pytest.raises(ValidationError):
        service.editTask(task.id, bad, 'changed')
    stored = service.listTasks()[0]
    assert stored.title == 'Original'
    assert stored.description == 'keep'


def test_edit_unknown_task_raises(service):
    with pytest.raises(TaskNotFoundError):
        service.editTask(999, 'Title')


def test_toggle_open_to_completed(service):
    task = service.createTask('Toggle me')
    toggled = service.toggleCompletion(task.id)
    assert toggled.status is TaskStatus.Completed
    assert service.listTasks()[0].status is TaskStatus.Completed


def test_toggle_completed_to_open(service):
    task = service.createTask('Toggle me')
    service.toggleCompletion(task.id)
    back = service.toggleCompletion(task.id)
    assert back.status is TaskStatus.Open
    assert service.listTasks()[0].status is TaskStatus.Open


def test_toggle_unknown_task_raises(service):
    with pytest.raises(TaskNotFoundError):
        service.toggleCompletion(42)


def test_delete_task_removes_it(service):
    task = service.createTask('Delete me')
    service.deleteTask(task.id)
    assert service.listTasks() == []


def test_delete_unknown_task_raises(service):
    with pytest.raises(TaskNotFoundError):
        service.deleteTask(7)


def test_list_tasks_empty(service):
    assert service.listTasks() == []
