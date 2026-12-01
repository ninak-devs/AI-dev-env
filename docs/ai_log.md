# AI Log (Person 3)

Hier notiere ich Stellen, an denen KI-Werkzeuge scheitern, halluzinieren oder Vorgaben ignorieren.
Grundlage für den individuellen Bericht (Abgabe 30. Dezember 2026).

Zwei Arten von Einträgen:
- **System:** DeepSeek (`deepseek/deepseek-v4.1-flash-1017` über OpenRouter) als Modell im System.
- **Entwicklung:** KI-Werkzeuge beim Programmieren (z. B. Claude Code, Continue mit DeepSeek).

## Vorlage

```
### YYYY-MM-DD | Phase | System oder Entwicklung | Werkzeug/Modell
Situation: Was sollte passieren?
Beobachtung: Was ist tatsächlich passiert (Halluzination, ignorierte Vorgabe, Fehler)?
Beleg: Datei, Prompt, Cache-Eintrag oder Testausgabe
Reaktion: Wie wurde es erkannt und behoben?
Lehre: Was bedeutet das für den Einsatz von KI in dieser Phase?
```

## Einträge

### 2026-12-01 | Integration | Entwicklung | Claude Code
Situation: Branch `feature/orchestration-ui` angelegt und den Branch von Person 2
(`feature/p4-p5-codegen-testing`) per Fast-Forward übernommen.
Beobachtung: Kein Fehler der KI. Bei der Analyse fiel auf, dass das in der Planung vereinbarte
`PhaseResult`-Modell und die LangGraph-Orchestrierung im Code noch nicht existieren und die
Artefakte unter `showcases/` statt `workspace/` liegen.
Beleg: `src/core/state.py`, leerer Ordner `src/orchestration/`
Reaktion: Ordnerstruktur und 7 Diagramme bleiben wie sie sind (Teamentscheid).
`PhaseResult` wird über Adapter ergänzt, ohne die Agenten umzubauen.
Lehre: Pläne und Code driften auseinander, auch ohne KI. Erst den Code lesen, dann planen.

### 2026-12-01 | P5 Testgenerierung | System | DeepSeek V4.1 Flash
Situation: Erster echter Durchlauf von Showcase 1 über die LangGraph-Pipeline (ab P4).
P5 sollte die Tests als JSON-Objekt zurückgeben.
Beobachtung: Die erste Antwort war kein gültiges JSON. Analyse der Rohantwort:
- Phase P5, Schema `_TestPayload` (Feld `test_files`: Pfad -> Dateiinhalt).
- 16 845 Zeichen. Die Antwort bricht mitten in einem String ab, im Inhalt von
  `tests/test_service.py` mitten im Code (`service.deleteTask`). Python meldet
  "Unterminated string" (Zeile 6, Spalte 30). Es fehlen das Ende dieser Datei und die schliessenden
  Klammern des JSON-Objekts.
- Davor waren `tests/__init__.py`, `tests/test_models.py` und `tests/test_repository.py` vollständig.
- Inhaltlich war der Teil bis zum Abbruch brauchbar. Das Problem ist nur der abgeschnittene Text,
  keine Halluzination.
- Den genauen Grund (`finish_reason`) speichert der Wrapper nur in der Fehlermeldung, die nach dem
  erfolgreichen zweiten Versuch verworfen wird. Rund 17 KB Text liegen deutlich unter
  `max_tokens = 32000`. Plausibel ist ein Abbruch beim Anbieter oder Reasoning-Tokens, die das Budget
  mitverbrauchen (das hat Person 1 schon beobachtet), aber das ist nicht belegt.

Der automatische zweite Versuch im LLM-Wrapper war gültig (13 Testdateien, alle Tests grün,
87 % Coverage). Die Phase dauerte dadurch rund 250 s statt rund 70 s.
Beleg: `debug/bad_json__TestPayload_attempt1.txt` (lokal, nicht im Repo),
`showcases/01_small_task_tracker/pipeline_run_log.json`
Reaktion: Keine, der Retry in `LLMClient.call_structured` (Person 1) hat es abgefangen.
Lehre: Bei langen strukturierten Ausgaben ist ein Retry Pflicht. Für die Live-Demo Cache nutzen,
sonst kann ein Schritt mehrere Minuten dauern.

### 2026-12-01 | P6 Deployment | System | DeepSeek V4.1 Flash
Situation: P6 sollte `run.sh` und `healthcheck.sh` für die isolierte Docker-Verifikation erzeugen.
Der Prompt verlangt ausdrücklich: "Keep the service in the foreground" und für eine interaktive CLI
"a non-interactive verification mode with a meaningful process health probe".
Beobachtung: DeepSeek hat einen sinnvollen Smoke-Test geschrieben (add, list, search, done, delete),
aber `run.sh` beendet sich danach. Der Container stoppt, bevor der Health-Check laufen kann.
Die Verifikation meldet "Container stopped or reported an unhealthy state". Die Vorgabe zum
Vordergrundprozess wurde also ignoriert, obwohl sie im Prompt steht.
Beleg: `showcases/01_small_task_tracker/p6_deployment/run.sh`, `deployment.json` (build_status failed)
Reaktion: Refine von P6 über den LangGraph-Zyklus mit konkretem Feedback ("run.sh muss im
Vordergrund weiterlaufen, Smoke-Checks behalten, danach Idle-Loop"). Ein zusätzlicher Aufruf
(28 s). Danach: Image gebaut, Container gestartet, Health-Probe bestanden, aufgeräumt
(`build_status: built`).
Neue Beobachtung nach dem Refine: Der Vordergrund-Fehler ist behoben, aber die Smoke-Checks sind
**abgeschwächt**. Jeder Befehl endet jetzt mit `|| true` oder gibt nur eine Warnung aus, und
`healthcheck.sh` prüft nur noch die Ready-Datei, den Import von `app.cli` und ob `/tmp` beschreibbar
ist. Die Verifikation würde also auch bestehen, wenn `add` oder `list` fehlschlagen. Das Modell hat
das Feedback wörtlich erfüllt und dabei eine Prüfung geschwächt, die vorher streng war.
Beleg: abgeschwächte Fassung von `showcases/01_small_task_tracker/p6_deployment/run.sh` und
`healthcheck.sh` im Commit `8340d0b` (abrufbar mit
`git show 8340d0b:showcases/01_small_task_tracker/p6_deployment/run.sh`), `pipeline_run_log.json`
Lehre: Das Modell erfüllt den inhaltlichen Teil (sinnvolle Prüfungen), verfehlt aber eine
technische Randbedingung der Laufzeitumgebung. Die echte Ausführung in Docker deckt das auf,
eine statische Prüfung hätte es nicht erkannt. Ein grünes Ergebnis nach einem Refine ist kein
Beweis: Der Mensch muss prüfen, ob die Reparatur die Prüfung selbst aufgeweicht hat (vergleichbar mit
einem Self-Healing, das Tests abschwächt). Das spricht für die Review-Gates nach jeder Phase.

### 2026-12-01 | P6 Deployment (zweiter Refine) | System | DeepSeek V4.1 Flash
Situation: Review der abgeschwächten Fassung (Eintrag oben). Zweiter Refine von P6 mit strengem
Reviewer-Feedback: Smoke-Checks ohne `|| true`, bei Fehler sofort abbrechen, Ready-Marker erst
nach allen Checks, Health-Check führt `app.cli list` aus. Die Vordergrund-Regel wird im Feedback
wiederholt, weil P6 seine Artefakte jedes Mal neu erzeugt.
Beobachtung: DeepSeek hat alle Punkte umgesetzt (67 s, ein Aufruf). `run.sh` nutzt `set -eu`,
prüft die Ausgaben von `list`, `search` und `list --done` mit `grep`, prüft, ob `add` eine numerische
ID liefert, und schreibt den Ready-Marker erst am Schluss. Die Verifikation bestand.
Gegenprobe ohne LLM (Mutationstest): In `app/cli.py` gibt `search` absichtlich immer eine leere
Liste zurück. Beide P6-Fassungen wurden in Docker gegen den Originalcode und gegen diese Mutante
geprüft:

| P6-Fassung | Originalcode | Mutante (search leer) |
|---|---|---|
| abgeschwächt (`8340d0b`) | built | **built** (Fehler nicht erkannt) |
| streng (aktuell) | built | **failed** (Fehler erkannt) |

Beleg: `showcases/01_small_task_tracker/p6_deployment/run.sh`, `healthcheck.sh`, `pipeline_run_log.json`
Reaktion: Strenge Fassung übernommen. Das Skript `scripts/run_pipeline_showcase.py` hat dafür die
Option `--strict-p6-review`.
Lehre: Mit präzisem Feedback liefert DeepSeek eine gute Prüfung. Ohne menschliches Review wäre
aber die abgeschwächte Fassung als "grün" durchgegangen. Erst der Mutationstest zeigt den
Unterschied, das Ergebnis "built" allein sagt nichts über die Stärke der Prüfung.

### 2026-12-01 | P7 Drift (Code an Diagramm) | System | DeepSeek V4.1 Flash
Situation: Probelauf des Demo-Szenarios auf einer Kopie von Showcase 1 (nicht im Repo).
Von Hand wurde `Task.markDone()` in `app/models.py` zu `complete()` umbenannt, die Aufrufer
blieben unverändert. P7 erkennt drei Abweichungen: `Task.complete` nur im Code,
`Task.markDone` nur im Diagramm, `TaskService` nur im Code (schon vorher vorhanden).
Beobachtung: "Code an Diagramm" mit DeepSeek (1 Aufruf, 11 s): Die Methode wurde korrekt
zurück zu `markDone` umbenannt. `TaskService` wurde, wie im Prompt verlangt, **nicht** gelöscht.
Das Modell hat das in seiner Notiz auch so begründet. Kein Halluzinieren, keine weiteren Änderungen.
Danach blieb nur `TaskService` als Drift. Diesen hat "Diagramm an Code" (deterministisch, ohne LLM)
ins Klassendiagramm übernommen. Die freigegebenen 13 Testdateien liefen danach in Docker grün (87 %).
Beleg: Probelauf-Skript im Scratchpad, Ausgabe in dieser Sitzung. Tests: `tests/test_p7_drift.py`.
Lehre: Für eine eng umrissene Reparatur mit klarer Liste der Abweichungen ist DeepSeek zuverlässig.
Die Erkennung selbst bleibt bewusst deterministisch (`ast`), damit sie prüfbar und kostenlos ist.
Grenze: "Diagramm an Code" passt nur das Klassendiagramm an, die anderen sechs Diagramme nicht.
Die bekannten Grenzen von P7 (nur Klassendiagramm, Tests werden nicht nachgezogen) stehen in
[report_notes.md](report_notes.md), weil sie Designentscheidungen und keine KI-Fehler sind.

### 2026-12-01 | P7 Wartung (Failing Test) | Entwicklung | Claude Code
Situation: Claude Code hat den Wartungsablauf (Etappe B) gebaut. Schritt 2 muss belegen, dass die
**neuen** Tests gegen den alten Code rot sind.
Beobachtung: Claude Code hat angenommen, dass pytest Fehlschläge mit Dateipfad meldet
(`FAILED tests/test_cr1_x.py::test_a`), und nur danach gesucht. Die Unit-Tests mit Stub-Sandbox
waren grün, weil der Stub genau dieses angenommene Format geliefert hat. Im ersten echten
Probelauf meldete pytest in der Docker-Sandbox aber `FAILED ../dev::test_list_warns_about_overdue_tasks`.
Die neuen Tests waren also rot, das System meldete trotzdem "nicht reproduziert" und hielt an.
Beleg: Probelauf von Demo-Fall b (Kopie im Scratchpad), `new_test_failures` in
`src/agents/p7_maintenance/maintenance.py`
Reaktion: Neue Tests werden zusätzlich über ihre Funktionsnamen erkannt (per `ast`, Namen aus der
alten Suite ausgenommen). Ein Test mit genau dem Live-Format wurde ergänzt.
Lehre: Tests mit Stubs prüfen nur die eigenen Annahmen. Erst der echte Lauf in Docker zeigt das
tatsächliche Format. Das gilt für KI-generierten Code genauso wie für eigenen. Die Sperre
("nicht reproduziert" blockiert die Freigabe) hat dabei richtig reagiert: lieber anhalten als
falsch weitermachen.

### 2026-12-01 | P7 Wartung (Demo-Fall b, additive) | System | DeepSeek V4.1 Flash
Situation: Probelauf des Wartungsablaufs auf einer Kopie von Showcase 1 (nicht im Repo). Change
Request: automatische Warnung auf stderr bei `list` und `search`, wenn offene Aufgaben überfällig
sind (ohne `--overdue`).
Beobachtung, Schritt für Schritt:
- Reproduce (18 s): Treffende Analyse, erkennt dass `--overdue` existiert, die automatische Warnung
  aber fehlt. 8 konkrete Reproduktionsschritte, vorläufig "additive".
- Failing Test (62 s): 8 neue Tests in `tests/test_cr1_overdue_warning.py`, alle rot gegen den alten
  Code (Docker). Abgedeckt: erledigte Aufgaben und Aufgaben ohne Fälligkeit warnen nicht.
- Fix (24 s): Minimal, nur `app/cli.py` (+10 Zeilen): `_warn_overdue()` nutzt das vorhandene
  `TaskService.listOverdue()`. Alle 14 Testdateien grün, 90 % Coverage, kein Self-Healing nötig.
- Classify (1 s): additive, minor, 1.0.0 -> 1.1.0. Die feste API-Regel stimmt zu (keine
  öffentliche API entfernt; `_warn_overdue` ist privat).
- Align (125 s): neues `REQ-6.1` mit drei messbaren Akzeptanzkriterien. Sechs von sieben
  Diagrammen erwähnen die Warnung, das Audit ist konsistent. Das Klassendiagramm musste nach
  dem Refine deterministisch nachkorrigiert werden (welche Abweichung, wird ab jetzt im
  Protokoll festgehalten).
- Container-Verifikation mit der strengen P6-Fassung: bestanden. Danach kein Drift.
Schwäche: Der erste Commit-Titel wurde aus der Problembeschreibung gebildet ("the CLI does not
automatically warn ..."). Das war ein Fehler im eigenen Code (Claude Code), nicht von DeepSeek.
Behoben: Der Titel nimmt jetzt die Zusammenfassung des Fixes.
Lehre: Mit einer klaren Kette aus Analyse, rotem Test und eingefrorener Suite liefert DeepSeek
kleine, saubere Änderungen. Der Align-Schritt ist der teuerste (zwei grosse Aufrufe).
