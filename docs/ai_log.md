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
