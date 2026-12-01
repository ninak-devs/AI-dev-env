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
Beleg: `showcases/01_small_task_tracker/p6_deployment/run.sh` und `healthcheck.sh` (nach dem Refine),
`pipeline_run_log.json`
Lehre: Das Modell erfüllt den inhaltlichen Teil (sinnvolle Prüfungen), verfehlt aber eine
technische Randbedingung der Laufzeitumgebung. Die echte Ausführung in Docker deckt das auf,
eine statische Prüfung hätte es nicht erkannt. Ein grünes Ergebnis nach einem Refine ist kein
Beweis: Der Mensch muss prüfen, ob die Reparatur die Prüfung selbst aufgeweicht hat (vergleichbar mit
einem Self-Healing, das Tests abschwächt). Das spricht für die Review-Gates nach jeder Phase.
