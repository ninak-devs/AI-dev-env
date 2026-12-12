'''Tests for the command line interface (REQ-1.2, REQ-2.3, REQ-4.1, REQ-4.2).'''
from __future__ import annotations

import pytest

from app.cli import TaskCli
from app.models import TaskStatus
from app.repository import SqliteTaskRepository
from app.service import SearchService, TaskService


def _run(cli, monkeypatch, inputs):
    iterator = iter(inputs)
    monkeypatch.setattr('builtins.input', lambda prompt='': next(iterator))
    cli.run()


@pytest.fixture
def cli(repo):
    return TaskCli(TaskService(repo), SearchService(repo))


def test_create_task_through_cli(cli, repo, monkeypatch, capsys):
    _run(cli, monkeypatch, ['2', 'Buy milk', 'from the shop', '0'])
    out = capsys.readouterr().out
    assert 'Created task #1: Buy milk [Open]' in out
    tasks = repo.findAll()
    assert len(tasks) == 1
    assert tasks[0].description == 'from the shop'


def test_create_task_with_invalid_title_through_cli(cli, repo, monkeypatch, capsys):
    _run(cli, monkeypatch, ['2', '   ', 'desc', '0'])
    out = capsys.readouterr().out
    assert 'Cannot create task' in out
    assert repo.findAll() == []


def test_list_shows_title_description_and_status(cli, service, monkeypatch, capsys):
    service.createTask('Report', 'quarterly numbers')
    _run(cli, monkeypatch, ['1', '0'])
    out = capsys.readouterr().out
    assert 'Report' in out
    assert 'quarterly numbers' in out
    assert '[ ]' in out


def test_list_shows_completed_marker(cli, service, monkeypatch, capsys):
    task = service.createTask('Done thing')
    service.toggleCompletion(task.id)
    _run(cli, monkeypatch, ['1', '0'])
    assert '[x]' in capsys.readouterr().out


def test_list_empty_message(cli, monkeypatch, capsys):
    _run(cli, monkeypatch, ['1', '0'])
    assert 'No tasks yet.' in capsys.readouterr().out


def test_edit_through_cli(cli, service, monkeypatch, capsys):
    task = service.createTask('Old title', 'old desc')
    _run(cli, monkeypatch, ['3', str(task.id), 'New title', 'new desc', '0'])
    out = capsys.readouterr().out
    assert 'Updated task #1: New title' in out
    stored = service.listTasks()[0]
    assert stored.title == 'New title'
    assert stored.description == 'new desc'


def test_edit_invalid_title_through_cli(cli, service, monkeypatch, capsys):
    task = service.createTask('Keep me')
    _run(cli, monkeypatch, ['3', str(task.id), '', '', '0'])
    out = capsys.readouterr().out
    assert 'Cannot edit task' in out
    assert service.listTasks()[0].title == 'Keep me'


def test_toggle_through_cli(cli, service, monkeypatch, capsys):
    task = service.createTask('Toggle me')
    _run(cli, monkeypatch, ['4', str(task.id), '0'])
    out = capsys.readouterr().out
    assert 'Task #1 is now Completed.' in out
    assert service.listTasks()[0].status is TaskStatus.Completed


def test_delete_through_cli(cli, service, monkeypatch, capsys):
    task = service.createTask('Delete me')
    _run(cli, monkeypatch, ['5', str(task.id), '0'])
    out = capsys.readouterr().out
    assert 'Deleted task #1.' in out
    assert service.listTasks() == []


def test_non_numeric_task_id(cli, monkeypatch, capsys):
    _run(cli, monkeypatch, ['4', 'abc', '0'])
    assert 'Please enter a numeric task id.' in capsys.readouterr().out


def test_unknown_option(cli, monkeypatch, capsys):
    _run(cli, monkeypatch, ['9', '0'])
    assert 'Unknown option' in capsys.readouterr().out


def test_quit(cli, monkeypatch, capsys):
    _run(cli, monkeypatch, ['0'])
    assert 'Goodbye.' in capsys.readouterr().out


def test_eof_exits_cleanly(cli, monkeypatch, capsys):
    def raise_eof(prompt=''):
        raise EOFError

    monkeypatch.setattr('builtins.input', raise_eof)
    cli.run()
    assert 'Goodbye.' in capsys.readouterr().out


def test_search_no_results_message(cli, service, monkeypatch, capsys):
    service.createTask('Report')
    _run(cli, monkeypatch, ['6', 'zzz', '1', '0'])
    out = capsys.readouterr().out
    assert 'No tasks found' in out
    assert 'Traceback' not in out


def test_filtered_search_no_results_message(cli, service, monkeypatch, capsys):
    service.createTask('Report')
    _run(cli, monkeypatch, ['6', 'report', '3', '0'])
    assert 'No tasks found' in capsys.readouterr().out


def test_app_usable_after_no_results(cli, service, monkeypatch, capsys):
    service.createTask('Report')
    _run(cli, monkeypatch, ['6', 'zzz', '1', '1', '0'])
    out = capsys.readouterr().out
    assert 'No tasks found' in out
    assert 'Report' in out


def test_search_returns_matches(cli, service, monkeypatch, capsys):
    service.createTask('Report')
    _run(cli, monkeypatch, ['6', 'rep', '1', '0'])
    assert 'Report' in capsys.readouterr().out


def test_blank_search_returns_all(cli, service, monkeypatch, capsys):
    service.createTask('Alpha')
    service.createTask('Beta')
    _run(cli, monkeypatch, ['6', '', '1', '0'])
    out = capsys.readouterr().out
    assert 'Alpha' in out
    assert 'Beta' in out


def test_invalid_filter_choice_defaults_to_all(cli, service, monkeypatch, capsys):
    service.createTask('Alpha')
    task = service.createTask('Beta')
    service.toggleCompletion(task.id)
    _run(cli, monkeypatch, ['6', '', '9', '0'])
    out = capsys.readouterr().out
    assert 'Invalid filter choice' in out
    assert 'Alpha' in out
    assert 'Beta' in out


def test_storage_error_stops_app(tmp_path, monkeypatch, capsys):
    directory = tmp_path / 'not_a_file'
    directory.mkdir()
    repo = SqliteTaskRepository(str(directory))
    cli = TaskCli(TaskService(repo), SearchService(repo))

    def fail(prompt=''):
        raise AssertionError('CLI must not prompt after a storage failure')

    monkeypatch.setattr('builtins.input', fail)
    cli.run()
    out = capsys.readouterr().out
    assert 'Storage error' in out
    assert 'stop' in out.lower()
    assert list(directory.iterdir()) == []
