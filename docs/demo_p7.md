# Demo-Ablauf P7 (Person 3)

Beide Abläufe wurden am 2026-12-01 auf einer Kopie von Showcase 1 mit DeepSeek und Docker
geprüft. Die LLM-Antworten liegen danach in `.llm_cache/` (lokal, nicht im Repo). Mit **exakt**
denselben Eingaben laufen sie in der Demo sofort und ohne Kosten.

Vorbereitung: Docker Desktop starten, `.venv/bin/python -m streamlit run src/ui/app.py`,
Sidebar "Use LLM Cache" an, Showcase `01_small_task_tracker` laden, Tab **Pipeline**.

## Teil 1: Drift-Erkennung (ca. 2 Min.)

1. **Start drift check (P7)**: 1 Drift (`TaskService` nur im Code), Exceptions nur als Info.
2. In der IDE in `showcases/01_small_task_tracker/p4_code/app/models.py` die Methode
   `def markDone(` in `def complete(` umbenennen und speichern.
3. **Reload code from disk**: 3 Abweichungen mit Datei und Zeile.
4. **Update code from diagram**: DeepSeek benennt zurück, `TaskService` bleibt.
5. **Update diagram from code**: `TaskService` kommt ins Klassendiagramm, kein Drift mehr.
6. Achtung: Danach `git checkout showcases/01_small_task_tracker` ausführen, damit der Showcase
   für Teil 2 wieder im Ausgangszustand ist.

## Teil 2: Wartungsablauf, additive (ca. 3 Min.)

1. **Start drift check (P7)**, dann **Update diagram from code** (TaskService).
2. In das Feld "Maintenance" exakt diesen Text einfügen und **Start maintenance**:

```text
Overdue warning: tasks already have a due date. When the user runs `list` or `search`, the CLI must automatically print a warning to stderr if there are open tasks whose due date has passed, stating how many and their titles, without the user passing --overdue. Completed tasks and tasks without a due date never trigger the warning, and no warning is printed when nothing is overdue.
```

3. Fünfmal **Approve & continue** und jeweils kurz zeigen:
   Reproduce (Analyse) → Failing test (**8 rote Tests**) → Fix (**grün**, nur `app/cli.py`) →
   Classify (**additive, minor, 1.0.0 → 1.1.0**) → Align (neues `REQ-6.1`, Diagramme).
4. Im Viewer "Maintenance" die fertige **Commit-Nachricht** zeigen. Danach Container-Verifikation
   und Drift-Check freigeben.
5. Nach der Demo die erzeugten Dateien im Showcase prüfen und selbst committen
   (oder mit `git checkout` / `git clean` verwerfen).

## Fall a (corrective) als automatischer Test

`tests/test_p7_maintenance.py::test_corrective_bug_full_cycle`: Suche findet nichts →
roter Test → Fix → corrective, patch (1.0.0 → 1.0.1) → Commit-Nachricht `fix: ...`.
