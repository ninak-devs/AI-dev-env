'''Shared pytest fixtures for the to-do application test suite.'''
from __future__ import annotations

import pytest

from app.repository import SqliteTaskRepository
from app.service import SearchService, TaskService


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / 'todo.db')


@pytest.fixture
def repo(db_path):
    repository = SqliteTaskRepository(db_path)
    repository.open()
    return repository


@pytest.fixture
def service(repo):
    return TaskService(repo)


@pytest.fixture
def search_service(repo):
    return SearchService(repo)
