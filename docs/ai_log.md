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

### 2026-12-04 | Showcase 2, P1 bis P3 | System | DeepSeek V4.1 Flash
Situation: Showcase 2 (Raumbuchung) lag nur mit P1 und P2 vor, erzeugt im Auto-Modus: Alle fünf
Rückfragen hatten denselben Pauschaltext als Antwort ("FastAPI REST API, SQLite …"). Fragen zu
Aufbewahrung, Last, Login und Rollen blieben damit unbeantwortet, Details wie Uvicorn auf Port 8000
oder ein Docker-Volume hat DeepSeek selbst ergänzt. Richtungswechsel: FastAPI ersetzt durch die
Standardbibliothek, weil P5-Sandbox und P6-Verifikation ohne Netzwerk laufen und keine Pakete
installieren. Neu über den Orchestrator: P1 Refine mit echten Antworten pro Frage, dann P2 und P3.
Beobachtungen:
- P1 Refine: Antworten und Technik-Feedback korrekt übernommen, FastAPI nur noch als Verbot
  erwähnt. Dabei aber den Endpunkt zum Auflisten aller Buchungen (`GET /bookings`, früher REQ-3.4)
  stillschweigend gestrichen, obwohl das Feedback ihn nicht betraf. Zweite Refine-Runde mit
  "Keep everything else unchanged" hat ihn sauber ergänzt (UR-14, REQ-4.3 mit Filtern).
- P2 (38 s): 7/7 Diagramme, Audit "consistent". Echter Designfehler übersehen: `Booking` hatte ein
  Status-Enum mit `Cancelled`, die Requirements verlangen aber 404 nach dem Storno und erneute
  Buchbarkeit. Bleibt die stornierte Zeile stehen, blockiert UNIQUE(room_id, slot_start) den Slot
  für immer.
- P3 Self-Review: fand drei andere echte Fehler (fehlende 303-Weiterleitung, Actor "Operator" ohne
  Ablauf, zwei Lifelines ohne Klasse), prüfte das Enum ausdrücklich ("names match exactly") und
  übersah den Konflikt trotzdem. Gefunden hat ihn erst der menschliche Review (Claude Code als
  Werkzeug der Entwicklerin).
- P3 Refine mit Feedback: Konflikt behoben (Zustände Requested, Stored, Deleted; Klassen für
  Service, Repository und SQLite-Adapter ergänzt). Das neue Audit meldete sechs Punkte: vier sind
  Fehlalarme einer festen Regel im Audit-Code, die immer ein Status-Enum verlangt
  (`src/agents/p2_p3_design/agent.py`, Regel 4). Zwei betreffen die Abdeckung der Ablaufdiagramme,
  die das erste Audit bei gleichem Umfang nicht bemängelt hatte.
Entscheidung: P3 freigegeben, die Punkte dokumentiert statt weiterer Runden.
Lehre: Der Self-Review findet lokale Widersprüche zwischen Diagrammen, aber keine Widersprüche
zwischen Datenmodell und Datenbank-Constraint. Das LLM-Audit ist zwischen Läufen nicht konsistent,
die feste Regel ist zu starr. Der Auto-Modus mit einer Pauschalantwort umgeht den Zweck der
Rückfragen.

### 2026-12-04 | Showcase 2, P4 bis P6 | System | DeepSeek V4.1 Flash
Situation: Code, Tests und Deployment für die Raumbuchung (Standardbibliothek) mit Docker.
Beobachtungen:
- Erster Testlauf: 6 Fehler. Drei echte Codefehler (Buchung in der Vergangenheit angenommen,
  HTML-Fehlerseiten ohne Fehlermeldung) und drei falsche Tests: Anführungszeichen-Stil im HTML
  erzwungen, README-Endpunkte wörtlich statt als Tabelle gesucht, und ein Test verlangte ein
  `Dockerfile`, das erst in P6 entsteht. Das Self-Healing wollte deshalb das Dockerfile schreiben
  und wurde von der Pfadsperre gestoppt.
- Reaktion: Tests per Review-Feedback neu erzeugt (die drei falschen Tests ersetzt, die echten
  Fehler weiter geprüft), dann Bugfix mit gezieltem Hinweis.
- Bugfix in P4: DeepSeek verbrauchte dreimal alle 32'000 Token nur für Reasoning und lieferte
  leeren Inhalt (finish_reason=length), obwohl `reasoning_effort` auf "low" steht.
- Ein Bugfix erzeugt in P4 den ganzen Code neu und sieht den alten Code nicht. Dabei verschwand
  die Klasse `BookingRequestHandler`, die nicht im Klassendiagramm steht, die freigegebenen Tests
  aber importieren. pytest brach beim Laden ab. Die Strukturprüfung bemerkt so etwas nicht.
  Abhilfe: Name ausdrücklich im Bugfix-Hinweis nennen.
- Danach: Self-Healing behob eine Schnittstellen-Abweichung zum Test-Harness, alle 71 Tests grün,
  92 % Coverage, Container-Verifikation beim ersten Versuch bestanden.
- Stichprobe mit 19 Grenzfällen (Zeitzonen, ungültiges JSON, HTML-Escaping, 303 nach Formular)
  von Hand: keine Fehler gefunden. Darum gab es keinen echten Fehler für einen corrective
  Wartungsfall.
Entwicklungsfehler (Claude Code): Ein Wiederholungslauf aus dem Cache sollte den Zustand nur
neu aufbauen. Das Self-Healing schickt aber Testausgaben mit zufälligen Ports und Zeitstempeln
an das LLM, daher greift der Cache dort nicht, und der Lauf reparierte anders. Der Export beim
Freigeben überschrieb dabei den geheilten Code in `p4_code`. Wiederhergestellt aus dem LLM-Cache
(genau die Ausgabe des Systems, lokal mit allen 71 Tests geprüft). P7 startete danach aus den
exportierten Artefakten statt aus einer Wiederholung.
Lehre: Bugfix als Neugenerierung ist riskant für eingefrorene Tests. Wiederholungen mit
Self-Healing sind nicht deterministisch. Für die Demo ab exportierten Artefakten starten.

### 2026-12-04 | Showcase 2, P7 Wartung (Stornofrist) | System | DeepSeek V4.1 Flash
Change Request: Stornierung nur bis 2 Stunden vor Beginn, sonst 409.
- Drift-Check: 7 Methoden in `BookingRepository` nur im Code. "Update diagram from code" behob
  das ohne LLM.
- Reproduce, Failing Test (1 neuer Test, rot in Docker), Fix (nur `app/service.py`, alle 15
  Testdateien grün) liefen ohne Eingriff.
- Classify: additive, aber major (1.0.0 -> 2.0.0). Die feste API-Regel sah keine Änderung,
  DeepSeek wertete die strengere Vorbedingung von DELETE als Breaking Change. Das System nimmt
  die höhere Stufe. Fachlich vertretbar, aber diskutierbar.
- Align: Der P3-Refine führte das in P3 bewusst entfernte `BookingStatus` wieder ins
  Klassendiagramm ein. Die deterministische Nachkorrektur von P7 (Python `ast`) entfernte es,
  weil es im Code nicht existiert.
- Container-Verifikation bestanden, kein Drift, Version 2.0.0.
Lehre: Das LLM vergisst frühere Designentscheidungen, wenn sie nicht im aktuellen Prompt stehen.
Die Prüfung gegen den Code fängt das auf.

### 2026-12-04 | Showcase 3, P1 bis P6 | System | DeepSeek V4.1 Flash
Situation: Grosser Showcase aus dem Projektplan, verteilter Alarm-Dienst für Wetter- und
Kursdaten (Collector, Evaluator, Web-Server, Event-Queue in SQLite, HTML-Frontend), nur
Standardbibliothek, simulierte Datenquellen, Compose mit drei Services plus Ein-Container-Modus.
Beobachtungen:
- P1: Fünf sinnvolle Rückfragen (Regeltypen, Ausfälle, Aufbewahrung, Datenschutz, Latenz).
  Nach den Antworten 8 UR, 20 REQ, 9 NFR. DeepSeek erfand dabei eine Frist ("stale innerhalb von
  5 Sekunden sichtbar"), die der eigenen Vorgabe "Seite lädt alle 10 Sekunden neu" widersprach.
  Korrigiert per Refine, dazu Intervalle über Umgebungsvariablen einstellbar gemacht (Testbarkeit).
- P2: 7/7 Diagramme, aber die drei Hauptkomponenten (Collector, Evaluator, Web-Server) sowie
  Queue und Datenbankzugriff fehlten im Klassendiagramm, sie kamen nur als Lifelines vor. Das
  Audit bemerkte das nicht.
- P3: Der Self-Review fand echte Lücken (Re-Arm-Pfad fehlte, falsche Lifeline). Nach dem Refine
  waren die Klassen da, aber die Anweisung, Zustände exakt wie die Enum-Werte zu benennen, wurde
  ignoriert. Die feste Audit-Regel 4 (ein Status-Enum, gleiche Namen) erzeugt bei vier Entitäten
  mit eigenem Lebenszyklus nur Fehlalarme. Jede Refine-Runde behob Punkte und fand neue
  (13, dann 11 Meldungen). Freigegeben mit dokumentierten Restpunkten.
- P4: Erster Versuch scheiterte, weil die Antwort bei 32'000 Token abgeschnitten wurde (Reasoning
  plus Code für ein grosses Projekt). Das Modell erlaubt 384'000 Token, der gemeinsame Wrapper
  begrenzt auf 32'000. Für den Lauf per Parameter auf 96'000 gesetzt (ohne Codeänderung): 6 Dateien,
  rund 2'000 Zeilen.
- P5: 55 Tests, alle grün beim ersten Lauf, 83 % Coverage. Es sind aber nur Unit-Tests je Klasse,
  kein Test startet die drei Prozesse zusammen.
- P6: Container mit allen drei Prozessen gebaut, Health-Check bestanden.
- Eigene Stichprobe (Claude Code): End-to-End funktioniert (Alarm nach 1 s, Duplikatschutz hält,
  Löschen kaskadiert). Beim gleichzeitigen Start auf einer neuen Datenbank stürzen aber manchmal
  Web-Server oder Collector ab ("database is locked" beim Anlegen des Schemas und beim Umschalten
  auf WAL), etwa 1 von 10 Starts. P5 und P6 haben das nicht erkannt, der Container-Check hatte Glück.
Lehre: Beim grossen Projekt reicht das Token-Budget nicht mehr, und die Qualitätsprüfungen der
Pipeline (Audit, Unit-Tests, Health-Check) sehen Fehler im Zusammenspiel der Prozesse nicht.
Die Race Condition wurde als corrective Wartungsfall für P7 verwendet.

### 2026-12-04 | Showcase 3, P7 Wartung (Race Condition, corrective) | System | DeepSeek V4.1 Flash
Bug-Report: Beim gleichzeitigen Start der drei Prozesse auf einer neuen Datenbank stürzt manchmal
einer mit "database is locked" ab (Schema anlegen, WAL-Modus setzen).
- Drift-Check: 24 Methoden nur im Code, per "Update diagram from code" behoben.
- Reproduce: korrekte Analyse, betroffene Klassen und Requirements richtig benannt.
- Failing Test, Versuch 1 (ohne Hilfe): Test grün gegen den alten Code, Fehler nicht reproduziert.
  Die Sperre im Graph hat die Freigabe richtig verweigert.
- Versuch 2 mit Entwickler-Feedback (6 Prozesse, 10 Runden, gemeinsame Startzeit): Test korrekt
  umgesetzt, aber wieder grün. Ursache, durch eigene Experimente gefunden (Claude Code als
  Werkzeug der Entwicklerin): Der Test importierte das Modul erst nach der Wartezeit. Die
  unterschiedlich langen Importe zerstörten die Gleichzeitigkeit. Mit denselben Sandbox-Flags
  (1 CPU, read-only, tmpfs) stürzte ein Stresstest mit Import vor dem Warten in 15 von 15 Runden ab.
- Versuch 3 mit präzisiertem Feedback (Import vor dem Warten): rot, Fehler reproduziert.
- Fix: nur `app/repository.py`, Busy-Timeout vor dem WAL-Wechsel und Wiederholung bei
  Lock-Fehlern. Alle 6 Testdateien grün. Der Schritt dauerte 37 Minuten (lange Reasoning-Phase).
- Classify: corrective, patch (1.0.0 -> 1.0.1), keine API-Änderung. Feste Regel und LLM einig.
- Align: +2 System-Requirements, Diagramme nachgezogen, kein Drift. Container-Check bestanden.
- Unabhängige Prüfung mit dem Stresstest unter Sandbox-Flags: 0 von 15 Runden mit Absturz
  (vorher 15 von 15).
Lehre: DeepSeek versteht und behebt die Race Condition, kann sie aber nicht allein zuverlässig
reproduzieren. Ein Test für Nebenläufigkeit braucht Wissen über Timing, das erst Experimente
liefern. Der Ablauf "erst rot, dann Fix" hat zweimal einen wertlosen Test aufgehalten.

### 2026-12-11 | UI-Test Showcase 1, P5 Self-Healing | System | DeepSeek V4.1 Flash
Manueller UI-Test auf main ("Generate code from design" für Showcase 1, Docker an).
- P5 Testgenerierung, Versuch 1: leere Antwort, `finish_reason=length`. Das Reasoning hat alle
  32k Tokens verbraucht. Retry ohne Änderung erzeugte 12 Testdateien.
- Testlauf: 1 Test rot (`test_migration_adds_due_date`). Self-Healing sollte laut Prompt den
  vollständigen Satz Quelldateien zurückgeben. DeepSeek lieferte nur die geänderte Datei.
- Folge: Der Agent ersetzte alle Dateien durch diese eine, die UML-Prüfung meldete 6 von 7
  Klassen als fehlend ("repair rejected"), und die Reparatur wurde verworfen. Im UI wirkte das,
  als sei der Code kaputt.
- Korrektur (Claude Code, mit Zustimmung der Entwicklerin): `_heal` führt die zurückgegebenen
  Dateien mit den bestehenden zusammen. Neuer Regressionstest
  `test_partial_healing_keeps_untouched_files_and_passes_uml_check`, ohne den Fix rot.
- Showcase 3 über "Generate code from design": P4 zweimal abgeschnittenes JSON bei 32k Tokens
  (63 000 Zeichen). Bekannte Grenze, im Skript lief es mit `max_tokens=96000`.
Lehre: DeepSeek hält Formatvorgaben wie "gib alle Dateien zurück" nicht zuverlässig ein. Der
Code muss Teilantworten abfangen, statt dem Prompt zu vertrauen.
