"""Tests for REQ-3.1, REQ-3.2, REQ-3.3, REQ-3.4: searching tasks."""

from datetime import datetime, timedelta, timezone


def test_search_title_substring(run_cli):
    run_cli(["add", "--title", "Buy milk"])
    run_cli(["add", "--title", "Call dentist"])
    code, out, err = run_cli(["search", "milk"])
    assert code == 0
    assert "Buy milk" in out
    assert "Call dentist" not in out


def test_search_case_insensitive(run_cli):
    run_cli(["add", "--title", "Buy milk"])
    _, out_lower, _ = run_cli(["search", "milk"])
    _, out_upper, _ = run_cli(["search", "MILK"])
    assert out_lower == out_upper
    assert "Buy milk" in out_upper


def test_search_partial_word(run_cli):
    run_cli(["add", "--title", "Buy milk"])
    code, out, err = run_cli(["search", "il"])
    assert code == 0
    assert "Buy milk" in out


def test_search_ordered_by_created_at(run_cli, insert_task):
    base = datetime(2024, 1, 1, tzinfo=timezone.utc)
    insert_task("buy third", created_at=base + timedelta(seconds=2))
    insert_task("buy first", created_at=base)
    insert_task("call other", created_at=base + timedelta(seconds=1))
    code, out, err = run_cli(["search", "buy"])
    assert code == 0
    assert out.index("buy first") < out.index("buy third")


def test_search_by_tag(run_cli):
    run_cli(["add", "--title", "ShopTask", "--tags", "shopping"])
    run_cli(["add", "--title", "WorkTask", "--tags", "work"])
    code, out, err = run_cli(["search", "--tag", "shopping"])
    assert code == 0
    assert "ShopTask" in out
    assert "WorkTask" not in out


def test_search_by_tag_case_insensitive(run_cli):
    run_cli(["add", "--title", "ShopTask", "--tags", "shopping"])
    _, out_upper, _ = run_cli(["search", "--tag", "SHOPPING"])
    _, out_lower, _ = run_cli(["search", "--tag", "shopping"])
    assert out_upper == out_lower
    assert "ShopTask" in out_upper


def test_search_multiple_tags_and_semantics(run_cli):
    run_cli(["add", "--title", "BothTask", "--tags", "shopping,home"])
    run_cli(["add", "--title", "ShopOnly", "--tags", "shopping"])
    code, out, err = run_cli(["search", "--tag", "shopping", "--tag", "home"])
    assert code == 0
    assert "BothTask" in out
    assert "ShopOnly" not in out


def test_combined_search_title_and_tag(run_cli):
    run_cli(["add", "--title", "Buy milk", "--tags", "shopping"])
    run_cli(["add", "--title", "Buy paint", "--tags", "home"])
    code, out, err = run_cli(["search", "buy", "--tag", "shopping"])
    assert code == 0
    assert "Buy milk" in out
    assert "Buy paint" not in out


def test_combined_search_with_state_filters_out(run_cli):
    run_cli(["add", "--title", "Buy milk", "--tags", "shopping"])
    code, out, err = run_cli(
        ["search", "buy", "--tag", "shopping", "--state", "done"]
    )
    assert code == 0
    assert "No matching tasks found." in out


def test_search_no_results(run_cli):
    run_cli(["add", "--title", "Buy milk"])
    code, out, err = run_cli(["search", "zzzznomatch"])
    assert code == 0
    assert "No matching tasks found." in out
    assert err == ""


def test_search_no_results_by_tag(run_cli):
    run_cli(["add", "--title", "Any"])
    code, out, err = run_cli(["search", "--tag", "nonexistent"])
    assert code == 0
    assert "No matching tasks found." in out
    assert err == ""
