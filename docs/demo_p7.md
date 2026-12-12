# Demo-Ablauf P7 (Person 3)

> **Hinweis (2026-12-12):** Dieser Ablauf gehört zur Präsentation mit den **ersten** Läufen der
> Showcases (Git-Historie vor Commit `1f433d5`). Die Showcases wurden danach mit der aktuellen
> Version neu erzeugt; Namen wie `markDone` oder der Änderungswunsch "Overdue warning" passen nicht
> mehr zum aktuellen Showcase 1, und `demo_reset.ps1 -Before` ist für die neuen Läufe nicht verfügbar.

Beide Abläufe wurden am 2026-12-01 auf einer Kopie von Showcase 1 mit DeepSeek und Docker
geprüft. Die LLM-Antworten liegen danach in `.llm_cache/` (lokal, nicht im Repo). Mit **exakt**
denselben Eingaben laufen sie in der Demo sofort und ohne Kosten.

**Stand seit 2026-12-05:** Die Wartungsänderung CR-1 (Overdue warning) ist im Repo committet
(Showcase 1 = Version 1.1.0). Für die Demo wird Showcase 1 deshalb **vor** jedem Teil auf den
Stand davor (1.0.0) zurückgesetzt und danach wiederhergestellt (Option A, siehe
`scripts/demo_reset.ps1`). Teil 2 wurde am 2026-12-05 auf diesem Laptop aus dem Cache
nachgespielt: alle Schritte in ca. 18 s, ohne LLM-Kosten.

Vorbereitung:

1. Docker Desktop starten.
2. `powershell -ExecutionPolicy Bypass -File scripts\demo_reset.ps1 -Before`
   (Showcase 1 auf 1.0.0 zurücksetzen; **vor** dem Laden in der UI).
3. `.venv\Scripts\python.exe -m streamlit run src/ui/app.py`, Sidebar "Use LLM Cache" an,
   Showcase `01_small_task_tracker` laden, Tab **Start** (P7 öffnet sich danach von selbst).

## Teil 1: Drift-Erkennung (ca. 2 Min.)

1. **Start drift check (P7)**: 1 Drift (`TaskService` nur im Code), Exceptions nur als Info.
2. In der IDE in `showcases/01_small_task_tracker/p4_code/app/models.py` die Methode
   `def markDone(` in `def complete(` umbenennen und speichern.
3. **Reload code from disk**: 3 Abweichungen mit Datei und Zeile.
4. **Update code from diagram**: DeepSeek benennt zurück, `TaskService` bleibt.
5. **Update diagram from code**: `TaskService` kommt ins Klassendiagramm, kein Drift mehr.
6. Achtung: Danach `scripts\demo_reset.ps1 -Before` ausführen (**nicht** `git checkout`, das
   stellt inzwischen 1.1.0 her und Teil 2 hätte keine roten Tests), dann **Start a new pipeline
   run** und Showcase 1 neu laden.

## Teil 2: Wartungsablauf, additive (ca. 3 Min.)

1. **Start drift check (P7)**, dann **Update diagram from code** (TaskService).
2. In das Feld "Maintenance" exakt diesen Text einfügen und **Start maintenance**:

```text
Overdue warning: tasks already have a due date. When the user runs `list` or `search`, the CLI must automatically print a warning to stderr if there are open tasks whose due date has passed, stating how many and their titles, without the user passing --overdue. Completed tasks and tasks without a due date never trigger the warning, and no warning is printed when nothing is overdue.
```

3. Fünfmal **Approve & continue** und jeweils kurz zeigen:
   Reproduce (Analyse) → Failing test (**8 rote Tests**) → Fix (**grün**, nur `app/cli.py`) →
   Classify (**additive, minor, 1.0.0 → 1.1.0**) → Align (neue `REQ-1.6` und `REQ-3.5`, Diagramme).
4. Im Viewer "Maintenance" die fertige **Commit-Nachricht** zeigen. Danach Container-Verifikation
   und Drift-Check freigeben.
5. Nach der Demo: `scripts\demo_reset.ps1` (ohne `-Before`) stellt den committeten Stand 1.1.0
   wieder her. **Nichts committen**, solange Showcase 1 zurückgesetzt ist: CR-1 ist bereits im
   Repo (`showcases/01_small_task_tracker/p7_maintenance/`).

## Fall a (corrective) als automatischer Test

`tests/test_p7_maintenance.py::test_corrective_bug_full_cycle`: Suche findet nichts →
roter Test → Fix → corrective, patch (1.0.0 → 1.0.1) → Commit-Nachricht `fix: ...`.
