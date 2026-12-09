"""Loading a showcase picks the newest artefacts. Offline."""

from __future__ import annotations

from src.core.state import RequirementsDocument, UMLDiagrams
from src.ui import app


def _write(path, model):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(model.model_dump_json(), encoding="utf-8")


def test_maintained_artefacts_win_over_the_originals(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "SHOWCASE_DIR", tmp_path)
    base = tmp_path / "demo"
    _write(base / "p1_requirements" / "requirements.json", RequirementsDocument(raw_prompt="v1"))
    _write(base / "p3_refined" / "design.json", UMLDiagrams(class_diagram="classDiagram %% v1"))

    req, design = app.load_showcase("demo")
    assert (req.raw_prompt, design.class_diagram) == ("v1", "classDiagram %% v1")

    # After a closed change request the code on disk matches p7_maintenance/.
    _write(base / "p7_maintenance" / "p1_requirements" / "requirements.json",
           RequirementsDocument(raw_prompt="v2"))
    _write(base / "p7_maintenance" / "design.json", UMLDiagrams(class_diagram="classDiagram %% v2"))
    req, design = app.load_showcase("demo")
    assert (req.raw_prompt, design.class_diagram) == ("v2", "classDiagram %% v2")
