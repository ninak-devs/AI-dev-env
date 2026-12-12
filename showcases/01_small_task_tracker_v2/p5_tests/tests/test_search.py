'''Tests for search behaviour (REQ-2.1 - REQ-2.4).'''
from __future__ import annotations

import pytest

from app.models import SearchQuery, StatusFilter


def _titles(tasks):
    return [task.title for task in tasks]


def test_partial_word_lowercase(service, search_service):
    service.createTask('Report')
    assert _titles(search_service.search(SearchQuery(text='rep'))) == ['Report']


def test_partial_word_uppercase_query(service, search_service):
    service.createTask('Report')
    assert _titles(search_service.search(SearchQuery(text='REP'))) == ['Report']


def test_partial_word_suffix(service, search_service):
    service.createTask('Report')
    assert _titles(search_service.search(SearchQuery(text='port'))) == ['Report']


def test_match_in_description_only(service, search_service):
    service.createTask('Groceries', 'buy oat milk')
    assert _titles(search_service.search(SearchQuery(text='oat'))) == ['Groceries']


def test_no_match(service, search_service):
    service.createTask('Report')
    assert search_service.search(SearchQuery(text='zzz')) == []


def test_case_insensitive_against_mixed_case_stored(service, search_service):
    service.createTask('MiXeD CaSe')
    assert _titles(search_service.search(SearchQuery(text='mixed case'))) == ['MiXeD CaSe']


def test_filter_all_returns_open_and_completed(service, search_service):
    service.createTask('Alpha')
    second = service.createTask('Alphabet')
    service.toggleCompletion(second.id)
    results = search_service.search(SearchQuery(text='alpha', filter=StatusFilter.All))
    assert _titles(results) == ['Alpha', 'Alphabet']


def test_open_only_filter_excludes_completed(service, search_service):
    service.createTask('Alpha')
    second = service.createTask('Alphabet')
    service.toggleCompletion(second.id)
    results = search_service.search(SearchQuery(text='alpha', filter=StatusFilter.OpenOnly))
    assert _titles(results) == ['Alpha']


def test_completed_only_filter_excludes_open(service, search_service):
    service.createTask('Alpha')
    second = service.createTask('Alphabet')
    service.toggleCompletion(second.id)
    results = search_service.search(
        SearchQuery(text='alpha', filter=StatusFilter.CompletedOnly)
    )
    assert _titles(results) == ['Alphabet']


def test_text_and_filter_combined(service, search_service):
    service.createTask('Report')
    service.createTask('Report draft')
    done = service.createTask('Report final')
    service.toggleCompletion(done.id)
    results = search_service.search(
        SearchQuery(text='report', filter=StatusFilter.CompletedOnly)
    )
    assert _titles(results) == ['Report final']


def test_blank_query_all(service, search_service):
    service.createTask('One')
    service.createTask('Two')
    assert _titles(search_service.search(SearchQuery(text=''))) == ['One', 'Two']


def test_blank_query_open_only(service, search_service):
    service.createTask('One')
    second = service.createTask('Two')
    service.toggleCompletion(second.id)
    results = search_service.search(SearchQuery(text='', filter=StatusFilter.OpenOnly))
    assert _titles(results) == ['One']


def test_blank_query_completed_only(service, search_service):
    service.createTask('One')
    second = service.createTask('Two')
    service.toggleCompletion(second.id)
    results = search_service.search(
        SearchQuery(text='', filter=StatusFilter.CompletedOnly)
    )
    assert _titles(results) == ['Two']


def test_whitespace_query_treated_as_blank(service, search_service):
    service.createTask('One')
    second = service.createTask('Two')
    service.toggleCompletion(second.id)
    results = search_service.search(
        SearchQuery(text='   ', filter=StatusFilter.CompletedOnly)
    )
    assert _titles(results) == ['Two']


def test_filtered_search_with_no_matches_returns_empty(service, search_service):
    service.createTask('Alpha')
    results = search_service.search(
        SearchQuery(text='alpha', filter=StatusFilter.CompletedOnly)
    )
    assert results == []


def test_percent_is_literal_not_wildcard(service, search_service):
    service.createTask('50% off')
    service.createTask('Plain')
    assert _titles(search_service.search(SearchQuery(text='%'))) == ['50% off']


def test_underscore_is_literal_not_wildcard(service, search_service):
    service.createTask('snake_case')
    service.createTask('plain')
    assert _titles(search_service.search(SearchQuery(text='_'))) == ['snake_case']


def test_results_ordered_by_id(service, search_service):
    for title in ['Task A', 'Task B', 'Task C']:
        service.createTask(title)
    assert _titles(search_service.search(SearchQuery(text='task'))) == [
        'Task A',
        'Task B',
        'Task C',
    ]


def test_search_service_rejects_non_query(search_service):
    with pytest.raises(TypeError):
        search_service.search('nope')


def test_deleted_task_not_in_search(service, search_service):
    task = service.createTask('Report')
    service.deleteTask(task.id)
    assert search_service.search(SearchQuery(text='rep')) == []
