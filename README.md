# AI-Assisted Software Engineering Environment

An LLM-powered, multi-agent environment that walks a developer through the
**whole** software engineering lifecycle - not just code generation. The
developer describes what they want, and the system helps turn that into
requirements, a multi-view UML design, code, tests and deployment - with a human review gate at every phase.

> Course project for **Coding with AI (WS 2026)**, University of St. Gallen,
> Prof. Dr. Guido Salvaneschi. Graded on the "wings" around code generation:
> requirements, design, design refinement, testing, deployment and maintenance
> (criteria C1-C7 in [`docs/project_requirements.md`](docs/project_requirements.md)).

---

## What this repository contains today

The pipeline covers requirements, design, code generation, testing and local
Docker verification. Streamlit connects P1?P6 with developer review gates.

| Phase | Status | Module |
| :--- | :--- | :--- |
| **P1 - Requirements** | implemented | `src/agents/p1_requirements/` |
| **P2 - Design** | implemented | `src/agents/p2_p3_design/agent.py` |
| **P3 - Design refinement** | implemented | `src/agents/p2_p3_design/agent.py` |
| P4 - Code generation | implemented | `src/agents/p4_codegen/` |
| P5 - Testing and self-healing | implemented | `src/agents/p5_testing/` |
| P6 - Deployment | implemented for isolated, single-container verification | `src/agents/p6_deployment/` |
| P7 - Maintenance / drift | not started (Person 3) | - |
| Streamlit UI | implemented (P1?P6) | `src/ui/app.py` |

The shared state model (`src/core/state.py`) already defines the contracts for
P4-P7 (`GeneratedCode`, `TestResult`, `DeploymentArtefacts`, `ProjectState`),
so those phases can be added without changing P1-P3.

---

## Capabilities

### P1 - Requirements engineering (`RequirementsAgent`)

Turns a vague one-liner into a reviewable requirements document.

- **Asks instead of guessing.** If scope, persistence, error handling, user
  roles, AI/external boundaries or NFRs are missing, it sets
  `is_ambiguous = true` and produces 3-5 targeted clarification questions.
- **Structured, traceable output.** User requirements (`UR-n`), system
  requirements (`REQ-x.y`) with testable acceptance criteria, and measurable
  non-functional requirements (`NFR-n`: performance, security, privacy/GDPR,
  availability, usability).
- **Folds answers back in** and clears the ambiguity flag.
- **Refines on developer feedback** without losing requirement IDs.
- **Self-repairing normalisation** - fills missing/duplicate IDs and empty
  acceptance criteria so downstream phases can rely on the invariants.

### P2 - Design (`DesignAgent.generate_initial_design`)

Derives **seven mutually consistent Mermaid views** from the approved
requirements, plus architectural decisions (`AD-1 ... AD-n`):

1. Use case diagram (explicit system boundary, goal-named use cases)
2. Activity diagram (swimlanes, labelled decision branches, unhappy paths)
3. Conceptual class diagram (multiplicities, `<<enumeration>>` for status)
4. State machine diagram (`stateDiagram-v2`, matches the status enum)
5. Sequence diagram (solid requests / dashed responses, `alt` guards)
6. Component diagram (`<<component>>`, interfaces, `<<use>>` dependencies)
7. Deployment diagram (`<<device>>` / `<<artifact>>`, labelled data paths)

The diagram rules from the lecture case studies (*VeloCity*, *Lakeside*,
*Piz Alva*) are encoded directly in the system prompts
(`src/agents/p2_p3_design/prompts.py`).

### P3 - Design refinement and audit (`DesignAgent`)

- **`refine_design`** applies a developer change request across *all* diagrams
  and the architectural decisions at once, so the views cannot drift apart.
  Diagrams the model fails to return are restored from the previous version
  rather than silently dropped.
- **`self_review_design`** audits the design against the requirements and the
  five consistency rules.
- **Deterministic checks in plain Python**
  (`run_programmatic_consistency_checks`) run on top of the LLM's own
  self-report: missing diagrams, wrong Mermaid headers, missing system
  boundary, unlabelled activity branches, missing swimlanes, missing status
  enumeration or multiplicities, missing `[*]` pseudo-states, missing dashed
  response arrows, unlabelled deployment paths, missing architectural
  decisions, and state names that do not appear in the class diagram (Rule 4).

### The invariant: a self-report is not evidence

A model that lists issues but still claims `is_consistent: true` is
self-contradictory. **Any** recorded issue - from the LLM or from the
deterministic checks - forces `is_consistent = false`. This is guarded by
`tests/test_consistency_invariant.py`.

### Infrastructure

- **`src/core/llm.py` - `LLMClient`.** Every agent call is *structured*: the
  caller passes a Pydantic model, its JSON schema is injected into the prompt,
  and the response is validated against the same model. Agents never parse free
  text.
  - **Disk cache** in `.llm_cache/` keyed by model + prompts + schema. Saves the
    API budget and makes demo runs reproducible. Bypass with `--no-cache`.
  - **Retries** on truncated/unparseable JSON; the offending payload is dumped
    to `debug/` with `finish_reason` and length for diagnosis.
  - **Fail fast** on a missing/placeholder API key (retrying cannot fix config).
  - Markdown fences are stripped even though the model is told not to add them.
  - `max_tokens` defaults to **32k** because reasoning tokens are billed against
    it; 8k truncated a seven-diagram design mid-object.
- **`src/core/state.py`.** Pydantic models are the contract between phases and
  serialise to JSON, so a project can be saved, diffed and reloaded.
- **`src/agents/p2_p3_design/exporter.py`.** Writes the artefacts per showcase:
  ```
  <project>/p1_requirements/requirements.json   # machine readable
  <project>/p1_requirements/requirements.md     # reviewable
  <project>/p2_design/01_use_case.mmd ... 07_deployment.mmd
  <project>/p2_design/design.json
  <project>/docs/design.md                      # all seven views, Piz Alva style
  ```
- **`src/cli_left_wing.py`.** Interactive driver with review gates after P1 and
  during P3. Nothing advances without explicit approval.

---

## Repository layout

```
src/
  cli_left_wing.py              # interactive P1 -> review -> P2 -> P3 -> export
  core/
    llm.py                      # structured LLM client (cache, retries, schema)
    state.py                    # Pydantic contracts for P1-P7
  agents/
    p1_requirements/            # P1: agent.py, prompts.py
    p2_p3_design/               # P2/P3: agent.py, prompts.py, exporter.py
    p4_codegen/                 # UML-driven generation and export
    p5_testing/                 # pytest generation and Docker sandbox
    p6_deployment/              # deployment generation and verification
  ui/                           # Streamlit wizard (P1-P6)
tests/                          # offline suite and opt-in Docker smoke test
scripts/
  run_showcase.py               # non-interactive run, prompt as CLI args
  run_showcase_from_file.py     # non-interactive run, prompt from a text file
  inspect_design.py             # quick sanity report on a generated design
  showcase2.txt                 # example prompt file
showcases/
  01_small_task_tracker/        # generated artefacts (p1, p2, p3_refined, docs)
  02_medium_booking/            # generated artefacts (p1, p2, docs)
check_budget.py                 # prints OpenRouter key usage/remaining budget
docs/                           # course requirements, plan, per-person notes
config/                         # placeholder package
```

---

## Setup

Requires **Python 3.13** (developed on 3.13.14) and a virtualenv.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Dependencies: `langgraph`, `langchain-core`, `openai`, `pydantic`, `streamlit`,
`streamlit-mermaid`, `pytest`, `python-dotenv`. (Only `openai`, `pydantic`,
`python-dotenv` and `pytest` are exercised by the current P1-P3 code;
`langgraph`/`streamlit` are reserved for P7 and the UI.)

### API key

The LLM is reached through **OpenRouter** (OpenAI-compatible). Copy the example
env file and add a real key:

```powershell
Copy-Item .env.example .env
```

```dotenv
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=deepseek/deepseek-v4.1-flash-1017
```

Optional: `OPENROUTER_REASONING_EFFORT` (default `low` - faster and cheaper for
structured extraction).

Check what you have left:

```powershell
.\.venv\Scripts\python.exe check_budget.py
```

> The key is validated lazily, at call time, so the package imports and the test
> suite runs **without** credentials.

---

## How to run the UI

A Streamlit wizard drives P1?P6 with developer review gates. Start it with:

```powershell
.\.venv\Scripts\python.exe -m streamlit run src/ui/app.py
```

Then open <http://localhost:8501>. Add `--server.port 8502` to run a second
instance.

The sidebar has two controls:

- **Use LLM Cache** (default ON) - reuses responses from `.llm_cache/` and costs
  nothing. Turn it OFF for live calls during a demo.
- **Load a showcase** - pulls an existing project from `showcases/` into the
  session. The refined design is preferred over the initial one when both exist.

Tabs follow the phases: **P1** (analyse, answer clarifications, edit and approve
requirements), **P2** (generate the seven diagrams, rendered with Mermaid),
**P3** (refine by feedback, run the consistency checks, export to `showcases/`).
The P4?P6 tab runs the code, tests and deployment workflow. The P7 tab is
a placeholder. See [P4?P6 walkthrough and Docker verification](docs/PERSON2_P4_P6.md).

Approval is enforced: P2 refuses to generate until the requirements are
approved, and approving with open clarification questions requires an explicit
"accept these gaps" checkbox.

---

## How to test it

### 1. Unit tests - offline, no API key, no network (fastest check)

The default suite covers the shared infrastructure, phase handoffs, Streamlit
approvals and Docker lifecycle with test doubles. The live Docker smoke test is
skipped unless explicitly enabled.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Useful subsets:

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_llm_retry.py -v
.\.venv\Scripts\python.exe -m pytest tests\test_consistency_checks.py -v
.\.venv\Scripts\python.exe -m pytest -q -k invariant
```

What the suites prove:

| File | Proves |
| :--- | :--- |
| `test_llm_retry.py` | truncated JSON is retried and the raw payload is saved; empty content reports `finish_reason`; fences are stripped; a missing key fails fast; the cache avoids a second call |
| `test_consistency_checks.py` | a well-formed design scores zero issues; each individual violation is caught; merging a clean LLM audit with local issues marks the design inconsistent |
| `test_consistency_invariant.py` | recorded issues **always** force `is_consistent = false` |
| `test_exporter.py` | the expected files are created; requirements JSON round-trips; `design.md` contains every section; only existing diagrams become `.mmd`; missing diagrams are visibly marked |
| `test_agents_with_stub.py` | agents normalise model slips, skip pointless LLM round-trips, reject empty input, and restore diagrams the model dropped |
| `test_regressions.py` | a partly answered questionnaire stays ambiguous (blank answers included); a lifecycle entity missing from the state machine is reported, a declared scope silences it, and an entity without a lifecycle is not demanded |

### 2. Non-interactive end-to-end run (uses the API, but the cache makes it cheap)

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
.\.venv\Scripts\python.exe -m scripts.run_showcase_from_file showcases/02_medium_booking scripts/showcase2.txt
```

(`run_showcase_from_file` expects line 1 = description, line 2 = answers.)

Add `--no-cache` to force fresh LLM calls. Expect a run to take a few minutes
and to consume real tokens.

### 3. Interactive run - exercise the review gates (the actual workflow)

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
4. P2 prints a per-diagram status table (`ok` / `MISSING`) and the audit result.
5. At `[P3] Design change request` you can:
   - press **Enter** to approve and export,
   - type `review` to run the self-audit and see issues and suggestions,
   - type a change request (e.g. `add a due_date attribute and handle overdue
     tasks`) to refine all diagrams consistently.
6. Artefacts are written to `showcases/my_project/`.

### 4. Inspect the generated artefacts

```powershell
.\.venv\Scripts\python.exe scripts\inspect_design.py showcases/01_small_task_tracker
```

Reports the size of `design.md`, the number of Mermaid blocks, any
`_(diagram missing)_` markers, the section headings, and the per-diagram sizes
from `design.json`.

Then open **`showcases/01_small_task_tracker/docs/design.md`** in VS Code and
use the Markdown preview - the Mermaid blocks render graphically. The individual
`.mmd` files can be pasted into <https://mermaid.live> if you prefer.

### 5. Offline demo without spending anything

Re-run any showcase command. Because `.llm_cache/` is keyed on model + prompts +
schema, identical runs are served from disk and cost nothing. This is the
recommended way to rehearse a live demo - **warm the cache first**.

> Changing a prompt invalidates the cache for the calls that use it, so freeze
> the prompts before warming.

---

## Design decisions worth knowing

- **Structured output over text parsing.** A prompt change cannot silently break
  downstream code, because every response is validated against a Pydantic model.
- **Deterministic checks over trust.** The LLM's `consistency_check` is a
  self-report; `run_programmatic_consistency_checks` is the evidence. This is the
  "immediately verifiable output" requirement.
- **Human-in-the-loop by construction.** `is_approved` stays `false` until the
  developer explicitly approves; the CLI cannot skip a gate.
- **Cache for budget and reproducibility.** DeepSeek calls are billed; the disk
  cache protects the daily budget and makes showcases re-runnable.
- **Missing artefacts are visible, never silent.** Dropped diagrams are restored
  or reported as `_(diagram missing)_` / `MISSING`.

## Failure handling

The pipeline assumes the model is wrong some of the time and is built to fail
visibly rather than quietly. Each failure mode below has a deterministic check
or a hard stop behind it, and each is covered by a regression test.

| Failure | What happens | Guard |
| :--- | :--- | :--- |
| Vague or incomplete request | `is_ambiguous = true` plus 3-5 clarification questions | P1 prompts; the review gate |
| Only some questions answered | The document **stays** ambiguous | `unanswered_questions()` recomputes the flag (`tests/test_regressions.py`) |
| A lifecycle entity is missing from the state machine | The design is marked inconsistent and the entity is named | the coverage check (Rule 4 extension) |
| A diagram is missing or has the wrong header | The design is marked inconsistent and the gap is named | `run_programmatic_consistency_checks` |
| The model claims consistency while listing issues | The claim is overridden to `is_consistent = false` | the invariant (`tests/test_consistency_invariant.py`) |
| The model drops diagrams during a refinement | The previous version is restored, not lost | `refine_design` merge |
| Truncated or unparseable JSON | Retried, then the raw payload is dumped to `debug/` | `LLMClient` retry + `finish_reason` logging |
| Missing or placeholder API key | Fails immediately instead of retrying | `LLMClient` fail-fast |

### Limits of the guarantees

- The deterministic checks are **structural**. They catch a missing state
  machine or an unlabelled branch; they cannot catch a semantically wrong guard
  or a contradictory requirement.
- Multi-entity lifecycle coverage is heuristic. An entity is treated as owning a
  lifecycle when it has a `Status`/`State` enumeration or a `startDate`/`endDate`
  pair; other lifecycle models are not detected.
- Coverage is decided by the `%% entities:` declaration when present and
  otherwise inferred from the enumeration literals that appear in the diagram. A
  model can avoid a warning by declaring a narrow scope - the declaration is part
  of the artefact, so this is auditable rather than silent.
- The cache is keyed on prompts and schema. Editing a prompt silently invalidates
  the cached responses that used it, so a cheap re-run may cost real tokens.

## Known limitations

- P7 is a placeholder. P6 verifies a single isolated service. See the [P4?P6 scope](docs/PERSON2_P4_P6.md).
- `is_consistent: true` is not proof. It is a floor, not a guarantee: the
  deterministic checks catch structural problems, not semantic contradictions
  between views. The committed P3 artefact for showcase 1 reports 0 issues and
  8 *suggestions* (design justifications, not defects); earlier development runs
  did surface real contradictions, which is why the flag alone should not be
  trusted.
- P4 parses the Mermaid class diagram into a `ClassModel`. Sequence and state
  behaviour is supplied to generation as diagram source.
- `langgraph` is listed in `requirements.txt` but no state graph exists yet.
- Showcase 3 (the "larger" project) is not present.

## Further reading

- [`docs/project_requirements.md`](docs/project_requirements.md) - the course brief and grading criteria C1-C7
- [`docs/PERSON1.md`](docs/PERSON1.md) - P1-P3 scope, decisions and failure handling
- [`docs/HANDOVER.md`](docs/HANDOVER.md) - **start here**: current state, setup from a fresh clone, how to run it, and the pitfalls
- [`docs/PLAN_P2_P3.md`](docs/PLAN_P2_P3.md) - contracts for P4-P7 and the order of work
- [`docs/project_plan_and_roles.md`](docs/project_plan_and_roles.md) - team split and milestones
- [`docs/first_steps.md`](docs/first_steps.md) - historical bootstrap transcript (the source tree is authoritative where they differ)
