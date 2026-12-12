'''Tests for the domain model (REQ-1.1, REQ-2.1, REQ-2.2, REQ-2.4).'''
from __future__ import annotations

import pytest

from app.models import (
    MAX_TITLE_LENGTH,
    SearchQuery,
    StatusFilter,
    Task,
    TaskStatus,
    ValidationResult,
)


def test_max_title_length_is_100():
    assert MAX_TITLE_LENGTH == 100


@pytest.mark.parametrize('title', ['a', 'A' * 100, '  padded  ', 'x' * 100])
def test_valid_titles(title):
    assert Task.isValidTitle(title) is True


@pytest.mark.parametrize('title', ['', '   ', '\t\n', 'A' * 101, 'A' * 200])
def test_invalid_titles(title):
    assert Task.isValidTitle(title) is False


def test_non_string_title_is_invalid():
    assert Task.isValidTitle(None) is False
    assert Task.isValidTitle(123) is False


def test_new_task_defaults_to_open():
    task = Task(title='Something')
    assert task.status is TaskStatus.Open
    assert task.id is None
    assert task.description == ''


def test_toggle_status_round_trip():
    task = Task(title='Something')
    task.toggleStatus()
    assert task.status is TaskStatus.Completed
    task.toggleStatus()
    assert task.status is TaskStatus.Open


def test_search_query_blank_detection():
    assert SearchQuery(text='').isBlank() is True
    assert SearchQuery(text='   ').isBlank() is True
    assert SearchQuery(text='\t\n').isBlank() is True
    assert SearchQuery(text='a').isBlank() is False


def test_search_query_matches_title_partial_case_insensitive():
    task = Task(title='Report', description='')
    assert SearchQuery(text='rep').matches(task) is True
    assert SearchQuery(text='REP').matches(task) is True
    assert SearchQuery(text='port').matches(task) is True
    assert SearchQuery(text='zzz').matches(task) is False


def test_search_query_matches_description():
    task = Task(title='Report', description='Quarterly numbers')
    assert SearchQuery(text='quarter').matches(task) is True


def test_search_query_filter_only():
    open_task = Task(title='A')
    done = Task(title='B', status=TaskStatus.Completed)
    assert SearchQuery(text='', filter=StatusFilter.All).matches(open_task) is True
    assert SearchQuery(text='', filter=StatusFilter.All).matches(done) is True
    assert SearchQuery(text='', filter=StatusFilter.OpenOnly).matches(done) is False
    assert SearchQuery(text='', filter=StatusFilter.CompletedOnly).matches(open_task) is False


def test_search_query_combines_text_and_filter():
    done = Task(title='Report', status=TaskStatus.Completed)
    query = SearchQuery(text='rep', filter=StatusFilter.OpenOnly)
    assert query.matches(done) is False


def test_validation_result_defaults():
    result = ValidationResult(True)
    assert result.is_valid is True
    assert result.message == ''
