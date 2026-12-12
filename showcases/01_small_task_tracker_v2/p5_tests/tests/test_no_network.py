'''Tests for REQ-5.1 / NFR-2: no network calls and no AI features.'''
from __future__ import annotations

import pathlib
import socket

import pytest

from app.models import SearchQuery
from app.service import SearchService, TaskService

APP_DIR = pathlib.Path(__file__).resolve().parents[1] / 'app'


@pytest.fixture
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError('network access attempted')

    monkeypatch.setattr(socket, 'socket', blocked)
    monkeypatch.setattr(socket, 'create_connection', blocked)
    monkeypatch.setattr(socket, 'getaddrinfo', blocked)
    return blocked


def test_core_operations_make_no_network_calls(repo, no_network):
    service = TaskService(repo)
    search = SearchService(repo)
    task = service.createTask('Offline', 'no network please')
    service.listTasks()
    service.editTask(task.id, 'Offline edited', 'still offline')
    service.toggleCompletion(task.id)
    search.search(SearchQuery(text='offline'))
    service.deleteTask(task.id)
    assert service.listTasks() == []


def test_no_network_or_ai_imports_in_source():
    forbidden = (
        'import socket',
        'import requests',
        'import urllib',
        'import http',
        'http://',
        'https://',
        'openai',
        'anthropic',
    )
    sources = sorted(APP_DIR.glob('*.py'))
    assert sources, 'expected application source files'
    for path in sources:
        text = path.read_text(encoding='utf-8').lower()
        for token in forbidden:
            assert token not in text, f'{path.name} contains {token!r}'
