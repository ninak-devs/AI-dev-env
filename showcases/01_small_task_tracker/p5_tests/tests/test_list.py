"""Tests for REQ-1.2: listing tasks."""

from datetime import datetime, timedelta, timezone


def test_list_open_only(run_cli, insert_task):
    insert_task("Alpha")
    insert_task("Beta")
    insert_task("Gamma", done=True)
    code, out, err = run_cli(["list", "--open"])
    assert code == 0
    assert "Alpha" in out
    assert "Beta" in out
    assert "Gamma" not in out


def test_list_empty_database(run_cli):
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "No tasks found." in out


def test_list_ordered_by_created_at(run_cli, insert_task):
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    insert_task("Third", created_at=base + timedelta(seconds=2))
    insert_task("First", created_at=base)
    insert_task("Second", created_at=base + timedelta(seconds=1))
    code, out, err = run_cli(["list"])
    assert code == 0
    assert out.index("First") < out.index("Second") < out.index("Third")


def test_list_line_contains_id_state_title_tags(run_cli, insert_task):
    task = insert_task("Buy milk", tags=["shopping", "home"])
    code, out, err = run_cli(["list"])
    assert code == 0
    line = out.strip().splitlines()[0]
    assert str(task.id) in line
    assert "open" in line
    assert "Buy milk" in line
    assert "shopping" in line
    assert "home" in line


def test_list_done_filter(run_cli, insert_task):
    insert_task("OpenTask")
    insert_task("DoneTask", done=True)
    code, out, err = run_cli(["list", "--done"])
    assert code == 0
    assert "DoneTask" in out
    assert "OpenTask" not in out
