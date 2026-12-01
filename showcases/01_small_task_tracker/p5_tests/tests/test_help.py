"""Tests for REQ-5.2: built-in help and usage."""


def test_main_help_lists_commands(run_cli):
    code, out, err = run_cli(["--help"])
    assert code == 0
    for cmd in ["add", "list", "update", "done", "reopen", "delete", "search"]:
        assert cmd in out


def test_search_help_documents_options(run_cli):
    code, out, err = run_cli(["search", "--help"])
    assert code == 0
    assert "query" in out.lower()
    assert "--tag" in out
    assert "--state" in out


def test_help_documents_exit_codes(run_cli):
    code, out, err = run_cli(["--help"])
    assert code == 0
    assert "Exit codes" in out
    assert "0" in out
    assert "2" in out
    assert "3" in out


def test_add_help_succeeds(run_cli):
    code, out, err = run_cli(["add", "--help"])
    assert code == 0
    assert "--title" in out
    assert "--tags" in out
