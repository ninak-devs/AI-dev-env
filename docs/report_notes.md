# Notizen für den Bericht (Person 3)

Sammlung von Punkten für den individuellen Bericht (Abgabe 30. Dezember 2026).
Fehler und Halluzinationen der KI stehen in [ai_log.md](ai_log.md). Hier stehen Entscheidungen,
Grenzen und offene Punkte des eigenen Systems.

## Bekannte Grenzen von P7 (Stand 2026-12-01, Etappe A)

### 1. "Update diagram from code" passt nur das Klassendiagramm an
- Die Drift-Erkennung vergleicht nur das Klassendiagramm mit dem Code (Python `ast`).
- Die Reparatur "Diagramm an Code" schreibt deterministisch nur `class_diagram` um.
  Use-Case-, Aktivitäts-, Zustands-, Sequenz-, Komponenten- und Deployment-Diagramm bleiben
  unverändert. Beispiel: Wird `markDone` zu `complete` umbenannt, steht im Sequenzdiagramm
  weiterhin `markDone`.
- Die UI sagt das ausdrücklich ("Other diagrams are not updated automatically").
- Begründung: Die deterministische Anpassung ist prüfbar, schnell und kostenlos. Alle sieben
  Diagramme konsistent nachzuziehen braucht das LLM (P3-Refine von Person 1). Das ist für
  Etappe B im Schritt "Align Design" geplant.

### 2. Tests werden bei einer Umbenennung nicht nachgezogen
- Die freigegebenen Tests aus P5 sind eingefroren. Weder Self-Healing noch P7 ändern sie.
- Wählt man nach einer Umbenennung im Code "Update diagram from code", passt das Diagramm zum
  Code, aber die Tests rufen noch den alten Namen auf und werden im nächsten Testlauf rot.
- Das ist gewolltes Verhalten (die Tests bemerken die Änderung), aber noch keine vollständige
  Propagation Requirement → Diagramme → Code → Tests. Die ist für Etappe B geplant.
- Für die Demo daher "Update code from diagram" verwenden. Dann bleibt der Code beim
  freigegebenen Design und die Tests bleiben grün.

## Stand nach Etappe B (Wartungsablauf)
- Grenze 1 ist im Wartungsablauf gelöst: Schritt 5 (Align Design) zieht Requirements und alle
  sieben Diagramme über den P3-Refine von Person 1 nach und korrigiert das Klassendiagramm danach
  deterministisch auf die Namen im Code. Die Reparatur "Update diagram from code" im reinen
  Drift-Check bleibt bewusst auf das Klassendiagramm beschränkt.
- Grenze 2 ist im Wartungsablauf gelöst: Eine Änderung beginnt mit neuen, roten Tests (Schritt 2).
  Die alte Suite bleibt eingefroren. Für eine reine Umbenennung über "Update diagram from code"
  gilt Grenze 2 weiterhin.
- Rot und grün werden nur mit Docker belegt. Ohne Docker sperrt der Graph die Freigabe (nur mit
  ausdrücklichem Override möglich).
- Das System committet nie selbst. Es schreibt eine Commit-Nachricht; Design, Code und Tests
  committet der Entwickler gemeinsam (Vorlesung: "same commit").

## Offene Punkte
- Checkpointer: `InMemorySaver` oder `SqliteSaver` für die Demo (siehe `src/orchestration/graph.py`).
- Synchronisierung der Pipeline-Ansicht mit den alten Tabs von Person 1 und 2 (vorerst getrennt).
