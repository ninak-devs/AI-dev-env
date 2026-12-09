# Handover: current state of the project

> **Historical working note** (status as of its last edit, before the final
> showcase runs). For the current state see the README and `src/`.

> Read this first. It states what runs today, what does not, and where to start.
> For task assignments see `PLAN_P2_P3.md` (Person 2 and 3) and `PERSON1.md`
> (left wing). Where any document disagrees with `src/`, the code is authoritative.

## 1. What is done

| Phase | State | Where |
| :--- | :--- | :--- |
| P1 Requirements | done, verified | `src/agents/p1_requirements/` |
| P2 Design (7 Mermaid views) | done, verified | `src/agents/p2_p3_design/agent.py` |
| P3 Refinement + consistency audit | done, verified on showcase 1 | `src/agents/p2_p3_design/agent.py` |
| Streamlit UI (P1?P6) | done, runnable | `src/ui/app.py` |
| P4 Code generation | implemented with design and code review | `src/agents/p4_codegen/` |
| P5 Testing / self-healing | implemented with a Docker approval gate | `src/agents/p5_testing/` |
| P6 Deployment | implemented for isolated single-container verification | `src/agents/p6_deployment/` |
| P7 Drift / maintenance | **not started** | contract only: `ProjectState.drift_detected` |

The default test suite runs offline. The live Docker smoke test is opt-in.
See [P4?P6 review and verification](PERSON2_P4_P6.md).

## 2. Setup from a fresh clone

```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

Create `.env` from the template and add a real key:

```powershell
Copy-Item .env.example .env
# edit .env and set OPENROUTER_API_KEY
```

`.env` is gitignored and is deliberately **not** in the repository. Without a key
the package still imports and all tests still pass; only an actual LLM call
fails, with a clear `LLMError`.

## 3. How to run it

### Streamlit UI (recommended - shows everything)

```powershell
.\.venv\Scripts\python.exe -m streamlit run src/ui/app.py
```

Open <http://localhost:8501>.

- Sidebar **Use LLM Cache** is ON by default: stored responses in `.llm_cache/`
  are reused and cost nothing. Turn it OFF for live calls.
- Sidebar **Load a showcase** pulls an existing project into the session, which
  is the fastest way to see a finished result without spending tokens. Pick
  `01_small_task_tracker`.
- Tabs: P1 (analyse, answer questions, edit, approve), P2 (7 rendered diagrams),
  P3 (refine, run the audit, export) and P4?P6 (review code, approve testing,
  approve deployment verification). The P7 tab is a placeholder.

Approval gates are enforced: P2 will not generate until requirements are
approved, and approving with open questions requires an explicit checkbox.

### CLI (non-interactive, for scripts and demos)

```powershell
.\.venv\Scripts\python.exe -m src.cli_left_wing --project showcases/01_small_task_tracker --auto
.\.venv\Scripts\python.exe scripts\run_showcase.py "a small to-do app"
```

### Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

## 4. Showcase state

| Showcase | P1 | P2 | P3 |
| :--- | :--- | :--- | :--- |
| `01_small_task_tracker` | done | done | done |
| `02_medium_booking` | done | done | **missing** |
| `03_large_service` | **missing** (no directory) | - | - |

Open tasks for Person 1: run showcase 3, and P3 refinement for showcase 2.

## 5. Contracts you will build against

`src/core/state.py` is the shared model. The important fields:

```python
RequirementsDocument: raw_prompt, is_ambiguous, clarification_questions,
                      user_requirements, system_requirements,
                      non_functional_requirements, is_approved
                      .unanswered_questions()

UMLDiagrams:          seven *_diagram fields, architectural_decisions,
                      consistency_check, is_approved
                      .DIAGRAM_FIELDS  .diagrams()  .missing_diagrams()

GeneratedCode:        files: dict[str, str], is_approved
TestResult:           test_files, passed, coverage_percent, stdout, stderr, retry_count
DeploymentArtefacts:  dockerfile, docker_compose, run_script
ProjectState:         project_name, current_phase, ..., drift_detected,
                      maintenance_log, ai_log   # use .log(msg), keeps both in sync
```

Always call the LLM through `LLMClient.call_structured(...)`, never the OpenAI
SDK directly. You get schema validation, the disk cache and retry handling for
free.

## 6. Things that will bite you

1. **`is_consistent: true` is not proof.** The deterministic checks catch
   structural violations, not semantic contradictions. Treat it as a floor.
2. **`.llm_cache/` is gitignored.** A fresh clone starts cold, so the first run
   makes real API calls. Warm the cache before a demo.
3. **Mermaid renders inside a collapsed expander does not draw.** If you add
   diagrams, render them directly and keep the source in an expander.
4. **The status-animation CSS is a workaround.** `src/ui/app.py` hides
   `[data-testid="stStatusWidget"]`. If a Streamlit upgrade renames that test id,
   the animation returns silently. Nothing breaks.
5. **`docs/first_steps.md` and `project_plan_and_roles.md` are historical.**
   They describe the original design (4 diagrams, different field names, LangGraph
   state graph as the plan). The current contracts are in `src/core/state.py`.

## 7. Where each document fits

| Document | Purpose | Current? |
| :--- | :--- | :--- |
| `README.md` | project overview, how to run the UI and tests | yes |
| `docs/HANDOVER.md` | this file - state, setup, pitfalls | yes |
| `docs/PLAN_P2_P3.md` | tasks for Person 2 and Person 3 | yes |
| `docs/PERSON1.md` | what the left wing does and why | yes |
| `docs/project_requirements.md` | the course brief, criteria C1-C7 | yes |
| `docs/project_plan_and_roles.md` | original plan and role split | historical |
| `docs/first_steps.md` | build transcript for P1-P3 | historical |
