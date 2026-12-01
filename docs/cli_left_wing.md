# Left-wing CLI (P1-P3): step-by-step guide

Command line driver for Person 1's scope: P1 Requirements -> review -> P2 Design
-> P3 Refinement -> export (`src/cli_left_wing.py`). Every phase ends at a
review gate; nothing advances without approval.

This guide was moved here from the README (version `7764777`) unchanged, except
that the missing example file `scripts/showcase2.txt` is replaced by your own
prompt file and the confirmation for open clarification questions is described.
For scope and design decisions see [PERSON1.md](PERSON1.md). For the full
P1-P7 pipeline with the Streamlit UI see the [README](../README.md).

Commands are shown for Windows PowerShell. On macOS/Linux use
`.venv/bin/python` instead of `.\.venv\Scripts\python.exe` and `\` instead of the
backtick for line continuation.

## Options

| Option | Meaning |
| :--- | :--- |
| `--project <dir>` | output folder (default `showcases/01_small_task_tracker`) |
| `--prompt "<text>"` | initial software description (otherwise asked interactively) |
| `--auto` | non-interactive demo mode: approves every gate automatically |
| `--answer-text "<text>"` | answer used for all clarification questions in `--auto` mode |
| `--no-cache` | bypass the LLM cache in `.llm_cache/` (real API calls) |

## 1. Non-interactive end-to-end run (uses the API, but the cache makes it cheap)

Approves every phase automatically - useful as a smoke test.

```powershell
.\.venv\Scripts\python.exe -m src.cli_left_wing `
  --project showcases/01_small_task_tracker `
  --prompt "A small to-do app to manage and search tasks." `
  --auto --answer-text "CLI, SQLite storage, search by title and tags."
```

Or via the helpers, which keep long prompts out of shell quoting:

```powershell
.\.venv\Scripts\python.exe -m scripts.run_showcase showcases/02_medium_booking "A room booking system..." "FastAPI, SQLite, hourly slots."
.\.venv\Scripts\python.exe -m scripts.run_showcase_from_file showcases/02_medium_booking my_prompt.txt
```

(`run_showcase_from_file` expects a text file with line 1 = description,
line 2 = answers. Create it yourself; there is no example file in the repository.)

Add `--no-cache` to force fresh LLM calls. Expect a run to take a few minutes
and to consume real tokens.

## 2. Interactive run - exercise the review gates (the actual workflow)

```powershell
.\.venv\Scripts\python.exe -m src.cli_left_wing --project showcases/my_project
```

Walkthrough:

1. Enter a vague description, e.g. `I need a small to-do app`.
2. P1 prints the requirements, then asks the clarification questions. Answer
   each at the `Q1>` prompt.
3. At `[Review] Feedback or change request (empty = approve)` press **Enter** to
   approve, or type feedback (e.g. `tasks also need priorities and due dates`)
   to force a refinement round.
   If clarification questions are still unanswered, the CLI shows a warning and
   approves only after you type `approve`.
4. P2 prints a per-diagram status table (`ok` / `MISSING`) and the audit result.
5. At `[P3] Design change request` you can:
   - press **Enter** to approve and export,
   - type `review` to run the self-audit and see issues and suggestions,
   - type a change request (e.g. `add a due_date attribute and handle overdue
     tasks`) to refine all diagrams consistently.
6. Artefacts are written to `showcases/my_project/`.

## 3. Inspect the generated artefacts

```powershell
.\.venv\Scripts\python.exe scripts\inspect_design.py showcases/01_small_task_tracker
```

Reports the size of `design.md`, the number of Mermaid blocks, any
`_(diagram missing)_` markers, the section headings, and the per-diagram sizes
from `design.json`.

Then open **`showcases/01_small_task_tracker/docs/design.md`** in VS Code and
use the Markdown preview - the Mermaid blocks render graphically. The individual
`.mmd` files can be pasted into <https://mermaid.live> if you prefer.

## 4. Offline demo without spending anything

Re-run any showcase command. Because `.llm_cache/` is keyed on model + prompts +
schema, identical runs are served from disk and cost nothing. This is the
recommended way to rehearse a live demo - **warm the cache first**.

> Changing a prompt invalidates the cache for the calls that use it, so freeze
> the prompts before warming.
