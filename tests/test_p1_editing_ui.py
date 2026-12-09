"""P1 tab: every requirement field is editable, an edit withdraws approval, and a
design made from older requirements is flagged as outdated. Offline: no LLM."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

SHOWCASE = "01_small_task_tracker"
APP = str(Path(__file__).resolve().parents[1] / "src" / "ui" / "app.py")


def _loaded_app() -> AppTest:
    """The app with showcase 1 loaded through the normal sidebar path."""
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["pending_load"] = SHOWCASE
    # The original Requirements tool is a sub-tab of "Standalone tools".
    at.session_state["main_tabs"] = "Standalone tools"
    at.session_state["tool_tabs"] = "Requirements"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _approve(at: AppTest) -> None:
    doc = at.session_state["req_doc"]
    doc.is_approved = True
    at.session_state["req_doc"] = doc


def _key(at: AppTest, kind: str, rid: str = "") -> str:
    rev = at.session_state["req_rev"]
    return f"req_{rev}_{kind}_{rid}" if rid else f"req_{rev}_{kind}"


def _save(at: AppTest) -> None:
    next(b for b in at.button if b.label == "Save edits").click().run()
    assert not at.exception, [e.value for e in at.exception]


def test_all_fields_are_editable_and_saved():
    at = _loaded_app()
    doc = at.session_state["req_doc"]
    sr, nfr = doc.system_requirements[0], doc.non_functional_requirements[0]
    at.text_area(key=_key(at, "urs")).input("UR-1: Only this goal")
    at.text_input(key=_key(at, "t", sr.id)).input("Renamed title")
    at.text_area(key=_key(at, "s", sr.id)).input("New specification.")
    at.text_area(key=_key(at, "a", sr.id)).input("First check\n\n Second check ")
    at.text_input(key=_key(at, "n", nfr.id)).input("p95 below 100 ms")
    _save(at)

    new = at.session_state["req_doc"]
    assert new.user_requirements == ["UR-1: Only this goal"]
    first = new.system_requirements[0]
    assert (first.title, first.specification) == ("Renamed title", "New specification.")
    assert first.acceptance_criteria == ["First check", "Second check"]
    assert new.non_functional_requirements[0].constraint == "p95 below 100 ms"
    # Ids and the untouched requirements are kept.
    assert [r.id for r in new.system_requirements] == [r.id for r in doc.system_requirements]
    assert new.system_requirements[1] == doc.system_requirements[1]


def test_edit_after_approval_withdraws_it_and_flags_the_design():
    at = _loaded_app()
    _approve(at)
    at.run()
    assert not any("requirements changed" in w.value for w in at.warning)

    sr = at.session_state["req_doc"].system_requirements[0]
    at.text_area(key=_key(at, "s", sr.id)).input("A changed specification.")
    _save(at)
    assert at.session_state["req_doc"].is_approved is False
    assert any("approval was withdrawn" in i.value for i in at.info)

    _approve(at)  # approve the edited requirements again
    at.session_state["tool_tabs"] = "Design"  # the warning is in the Design tool
    at.run()
    assert any("requirements changed after this design" in w.value for w in at.warning)
    assert any(b.label.startswith("Regenerate design") for b in at.button)


def test_saving_without_changes_keeps_approval():
    at = _loaded_app()
    _approve(at)
    at.run()
    _save(at)
    assert at.session_state["req_doc"].is_approved is True
    assert any(i.value == "Nothing changed." for i in at.info)


def test_empty_specification_is_rejected():
    at = _loaded_app()
    before = at.session_state["req_doc"]
    sr = before.system_requirements[0]
    at.text_area(key=_key(at, "s", sr.id)).input("   ")
    _save(at)
    assert any(sr.id in e.value for e in at.error)
    assert at.session_state["req_doc"].system_requirements[0].specification == sr.specification


def test_a_replaced_document_gets_fresh_edit_boxes():
    at = _loaded_app()
    sr = at.session_state["req_doc"].system_requirements[0]
    old_key = _key(at, "s", sr.id)
    at.text_area(key=old_key).input("typed but never saved")
    at.run()
    # Loading again replaces the document, as an LLM answer would.
    at.session_state["pending_load"] = SHOWCASE
    at.run()
    box = at.text_area(key=_key(at, "s", sr.id))
    assert box.key != old_key
    assert box.value == sr.specification
