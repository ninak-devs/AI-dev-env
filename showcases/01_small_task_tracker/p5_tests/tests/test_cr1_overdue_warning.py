"""Tests for CR-1: automatic overdue warning on list and search."""

import re


def _add(run_cli, title, due=None):
    argv = ["add", "--title", title]
    if due is not None:
        argv += ["--due", due]
    code, out, err = run_cli(argv)
    assert code == 0
    return int(out.strip())


def test_list_warns_about_overdue_open_task(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "Overdue Alpha" in err
    assert re.search(r"\b(1|one)\b", err, re.IGNORECASE)


def test_list_warning_excludes_completed_and_no_due(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    tid = _add(run_cli, "Overdue Beta", due="2020-01-01")
    run_cli(["done", str(tid)])
    _add(run_cli, "Future Gamma", due="2999-01-01")
    _add(run_cli, "NoDue Delta")
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "Overdue Alpha" in err
    assert "Overdue Beta" not in err
    assert "Future Gamma" not in err
    assert "NoDue Delta" not in err
    assert re.search(r"\b(1|one)\b", err, re.IGNORECASE)


def test_list_warning_count_multiple(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    _add(run_cli, "Overdue Beta", due="2020-01-01")
    code, out, err = run_cli(["list"])
    assert code == 0
    assert "Overdue Alpha" in err
    assert "Overdue Beta" in err
    assert re.search(r"\b(2|two)\b", err, re.IGNORECASE)


def test_list_warns_even_with_done_filter(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    code, out, err = run_cli(["list", "--done"])
    assert code == 0
    assert "Overdue Alpha" in err
    assert "Overdue Alpha" not in out


def test_search_warns_about_overdue_open_task(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    code, out, err = run_cli(["search", "Overdue"])
    assert code == 0
    assert "Overdue Alpha" in err
    assert re.search(r"\b(1|one)\b", err, re.IGNORECASE)


def test_search_warning_excludes_completed_and_no_due(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    tid = _add(run_cli, "Overdue Beta", due="2020-01-01")
    run_cli(["done", str(tid)])
    _add(run_cli, "Future Gamma", due="2999-01-01")
    _add(run_cli, "NoDue Delta")
    code, out, err = run_cli(["search", "Overdue"])
    assert code == 0
    assert "Overdue Alpha" in err
    assert "Overdue Beta" not in err
    assert "Future Gamma" not in err
    assert "NoDue Delta" not in err
    assert re.search(r"\b(1|one)\b", err, re.IGNORECASE)


def test_search_warns_even_when_query_matches_nothing(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    code, out, err = run_cli(["search", "zzz"])
    assert code == 0
    assert "Overdue Alpha" in err


def test_search_warns_even_with_state_filter(run_cli):
    _add(run_cli, "Overdue Alpha", due="2020-01-01")
    code, out, err = run_cli(["search", "--state", "done"])
    assert code == 0
    assert "Overdue Alpha" in err
