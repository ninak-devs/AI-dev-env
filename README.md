# AI-Assisted Software Engineering Environment

An LLM-powered, multi-agent environment that walks a developer through the
**whole** software engineering lifecycle, not just code generation. The
developer describes what they want, and the system turns that into
requirements, a multi-view UML design, code, tests, a verified deployment and
disciplined maintenance, with a human review gate after every phase.

> Course project for **Coding with AI (WS 2026)**, University of St. Gallen,
> Prof. Dr. Guido Salvaneschi. Graded on the "wings" around code generation:
> requirements, design, design refinement, testing, deployment and maintenance
> (criteria C1-C7 in [`docs/project_requirements.md`](docs/project_requirements.md)).

---

## Status

| Phase | Status | Module | Owner |
| :--- | :--- | :--- | :--- |
| **P1 - Requirements** | implemented | `src/agents/p1_requirements/` | Person 1 |
| **P2 - Design (7 views)** | implemented | `src/agents/p2_p3_design/` | Person 1 |
| **P3 - Design refinement and audit** | implemented | `src/agents/p2_p3_design/` | Person 1 |
| **P4 - Code generation** | implemented | `src/agents/p4_codegen/` | Person 2 |
| **P5 - Testing and self-healing** | implemented (Docker sandbox) | `src/agents/p5_testing/` | Person 2 |
| **P6 - Deployment** | implemented: isolated single-container verification, opt-in docker compose start of the generated files | `src/agents/p6_deployment/` | Person 2 |
| **P7 - Drift detection and maintenance** | implemented | `src/agents/p7_maintenance/` | Person 3 |
| **Orchestration (LangGraph)** | implemented | `src/orchestration/` | Person 3 |
| **Streamlit UI** | one tab per phase for the pipeline run, traceability, the original standalone tools | `src/ui/` | all |

All showcases have been run end to end (P1 to P7) with DeepSeek and Docker,
each from the first description to a tested, verified container plus at least
one maintenance change. The first three are the required small, medium and
larger projects; the fourth is an extra, made with the final version of the
environment and play-tested in the browser:

| Showcase | Scope | Tests | Maintenance change | Limit found |
| :--- | :--- | :--- | :--- | :--- |
| `01_small_task_tracker` | CLI + SQLite | 66 tests, 90 % coverage | overdue warning, additive, 1.0.0 to 1.1.0 | first P6 repair weakened the smoke checks |
| `02_medium_booking` | web API + HTML page + SQLite, standard library only | 73 tests, 92 % coverage | 2 h cancellation notice, additive, 1.0.0 to 2.0.0 (breaking) | a bugfix regenerates all code; a class the tests import vanished |
| `03_large_alerting` | collector, evaluator, web server, SQLite event queue, frontend | 56 tests, 83 % coverage | startup race "database is locked", corrective, 1.0.0 to 1.0.1 | 32k token cap; the race was reproduced only with a developer hint |
| `04_sea_battle` (extra) | two-player browser game: JSON API, polling HTML page, per-player tokens, SQLite transactions | 34 tests, 92 % coverage | CR-1 shot feedback, additive, 1.0.0 to 1.1.0; CR-2 sunk ship on own grid, corrective, 1.1.0 to 1.1.1 | P5 answer cut off once (too long); M2 checks the page's JavaScript only as text, so the CR-1 tests missed a display bug that browser play-testing found |

Showcase 4 (Sea Battle) started from one paragraph (`review_log/prompt.txt`).
`review_log/` holds every review decision (`cmd_NNN.json`) and the agent's
report after it (`out_NNN.txt`): P1 questions answered plus one refinement,
one P3 refinement (12 audit issues down to 2), a P5 retry after the answer was
cut off, and the drift repair. The deployed game was then played over the API
and in two Chrome windows (`scripts/showcase_runs/s4_play_*.py`). Play-testing
led to CR-1; the browser test then showed that the loser's own grid marked only
the last cell of a sunk ship, which CR-2 fixed as a patch. The change request
test files are named `test_cr1_cr1_*` and `test_cr2_cr2_*` because of a naming
bug that was fixed afterwards.

Showcase 2 uses only the standard library instead of FastAPI because the P5
sandbox and the P6 verifier run without network and install no packages. The
decisions and failures of every run are in [`docs/ai_log.md`](docs/ai_log.md);
the demo steps are in [`docs/demo_p7.md`](docs/demo_p7.md).

---

## Architecture

### Agents

| Agent | Phase | Input | Output (`src/core/state.py`) | LLM |
| :--- | :--- | :--- | :--- | :--- |
| `RequirementsAgent` | P1 | one-line idea, answers, feedback | `RequirementsDocument` (UR, REQ, NFR, questions) | yes |
| `DesignAgent.generate_initial_design` | P2 | approved requirements | `UMLDiagrams` (7 Mermaid views, ADs) | yes |
| `DesignAgent.refine_design` / `self_review_design` | P3 | design, feedback | refined `UMLDiagrams`, `ConsistencyCheckResult` | yes, plus deterministic checks |
| `CodeGenerationAgent` | P4 | approved requirements and design (parsed `ClassModel`) | `GeneratedCode` | yes, plus AST validation |
| `TestingAgent` + `SandboxRunner` | P5 | code, acceptance criteria, diagrams | `TestResult` (coverage, healing log) | yes, tests run in Docker |
| `DeploymentAgent` | P6 | code, deployment diagram | `DeploymentArtefacts` (Dockerfile, compose, scripts, build status) | yes, verification in Docker |
| `detect_drift` / `align_uml` | P7 | class diagram, code | `DriftReport`, aligned class diagram | no (Python `ast`) |
| `MaintenanceAgent` | P7 | drift report | code that follows the diagram | yes |
| `MaintenanceWorkflow` | P7 | change request | `MaintenanceRecord` (red test, fix, SemVer, commit message) | yes, red/green in Docker |

All agents are stateless and talk to the LLM only through `LLMClient.call_structured`
(Pydantic schema, disk cache, retries). The orchestration wraps each agent in a
node adapter, so the agents themselves do not depend on LangGraph.

### Artefact flow

```mermaid
flowchart TD
    dev(["Developer: one-line idea"]) --> P1

    subgraph LEFT["Left wing: requirements and design"]
        P1["P1 RequirementsAgent"] --> A1[/"requirements.json / .md"/]
        A1 --> P2["P2 DesignAgent"]
        P2 --> A2[/"7 Mermaid diagrams + architectural decisions"/]
        A2 --> P3["P3 refine + consistency audit"]
        P3 --> A3[/"refined design + audit"/]
    end

    subgraph RIGHT["Right wing: code, tests, deployment"]
        P4["P4 CodeGenerationAgent"] --> A4[/"p4_code/ (from the class diagram)"/]
        A4 --> P5["P5 TestingAgent"]
        P5 --> A5[/"p5_tests/ + coverage (Docker sandbox)"/]
        A5 --> P6["P6 DeploymentAgent"]
        P6 --> A6[/"Dockerfile, compose, run.sh, health check"/]
    end

    subgraph MAINT["P7: drift and maintenance"]
        P7["P7 drift check (ast)"] --> A7[/"drift_report.json"/]
        P7 -- "change request" --> M["Reproduce, failing test, fix, classify and SemVer, align"]
        M --> A8[/"CHANGELOG.md, CR-n.md, commit message"/]
    end

    A3 --> P4
    A6 --> P7
    M -.->|updates| A1
    M -.->|updates| A3
    M -.->|changes code and tests| A4
```

### Orchestration and review gates

`src/orchestration/graph.py` builds a LangGraph `StateGraph` over the shared
`ProjectState`. Every phase node ends in the same review node, which pauses the
graph with `interrupt()` until the developer decides:

```mermaid
flowchart LR
    phase["Phase node"] --> review{"Review gate<br/>interrupt()"}
    review -- "approve" --> next["Next phase<br/>(artefact exported)"]
    review -- "refine + feedback" --> phase
    review -- "edit manually" --> review
    review -- "bugfix (after P5 test run)" --> p4["P4"]
    review -- "align_uml / align_code (P7)" --> p7["P7 drift check"]
    review -- "maintain (P7)" --> m1["Maintenance cycle"]
```

- **Approval is blocked** while a check fails: open clarification questions,
  red tests, a failed container verification, remaining drift, a change request
  whose new test is not red, or a fix that is not green. An explicit override
  (`force`) is possible and visible.
- **Cycles:** refinement in every phase, bugfix from P5 back to P4, and the
  maintenance cycle that re-verifies the container after a change.
- **Without Docker** the execution steps are skipped and recorded as `SKIPPED`.
- The compiled graph and its checkpointer are kept with `st.cache_resource`;
  the run is selected by a `thread_id` in `st.session_state`.

### P7: drift detection and maintenance

- **Drift detection** compares the Mermaid class diagram with the code via
  Python `ast`, in both directions: classes, public methods, attributes and enum
  values. Each item has a location (`app/models.py:141`). Exception classes and
  internal attributes are reported as *info*, not as drift.
- **Sequence and state machine diagrams** are checked too, by name: every call
  `A->>B: name(...)` must be a method of B's class (`createGame` matches
  `create_game`), and every state must appear in the code as an enum value, a
  string or a name. Findings are *warnings* in their own table: they do not
  count as drift, because *Update diagram from code* repairs only the class
  diagram. In the showcases this flags showcase 2's states Requested, Stored and
  Deleted (see Known limitations); a method renamed in the code shows up as a
  stale call in the sequence diagram.
- **Bidirectional repair:** *Update diagram from code* rewrites the class
  diagram deterministically; *Update code from diagram* asks the LLM for the
  smallest change and checks the result again. Code changed in P7 is tested and
  deployed again.
- **Design changes after deployment:** in P7 the developer can edit the class
  diagram (*Change the class diagram*). The drift check lists what the code is
  missing, and *Update code from diagram* carries the change into the code,
  which is then tested and deployed again. Only the class diagram is edited;
  the other six views follow through the maintenance cycle, not here.
- **Maintenance cycle (lecture):** a change request goes through
  *Reproduce* (analysis), *Failing test* (new tests must be red in Docker),
  *Fix* (old tests frozen, everything green), *Classify and version*
  (corrective, preventive, adaptive, additive, perfective, emergency; the SemVer
  bump is at least what the public API diff demands) and *Align design*
  (requirements and all seven diagrams refined, class diagram aligned to the code).
  After *Align design* the pipeline returns to P6: the deployment is generated
  again for the changed code, reviewed, verified in the container, and the
  drift check runs once more.
- The system **never commits**. It writes `CHANGELOG.md`, a protocol
  `p7_maintenance/changes/CR-n.md` and a commit message; the developer commits
  design, code and tests together.

---

## LLMs and tools

**LLM used by the system:** `deepseek/deepseek-v4.1-flash-1017` via
**OpenRouter** (OpenAI-compatible API, shared daily budget). Every call uses
JSON output validated against a Pydantic schema; `reasoning_effort` defaults to
`low`.

**Frameworks and tools in the system:**

| Tool | Used for |
| :--- | :--- |
| LangGraph | state graph, `interrupt()` review gates, checkpointer |
| Pydantic | shared contracts between all phases, structured LLM output |
| Streamlit + `streamlit-mermaid` | two-column UI, Mermaid rendering |
| Mermaid.js | all seven UML views |
| Python `ast` | P4 validation, P7 drift detection, SemVer API rule |
| pytest + pytest-cov | generated test suites (inside Docker) and our own offline suite |
| Docker | P5 test sandbox, P6 container verification, P7 red/green runs |

**AI tools used during development:** by team agreement the default was
Continue with DeepSeek, and members could also use other assistants such as
Claude Code or Codex. Person 3 built the orchestration, the pipeline view and P7
with Claude Code; where an AI tool failed or hallucinated is recorded in
[`docs/ai_log.md`](docs/ai_log.md). Each individual report documents the tools
its author used.

---

## Setup

Python 3.11 or newer (the full test suite passes on 3.11, 3.12 and 3.13).

```bash
python3 -m venv .venv
source .venv/bin/activate            # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### API key

```bash
cp .env.example .env                 # Windows: Copy-Item .env.example .env
```

```dotenv
OPENROUTER_API_KEY=sk-or-v1-...
OPENROUTER_BASE_URL=https://openrouter.ai/api/v1
OPENROUTER_MODEL=deepseek/deepseek-v4.1-flash-1017
```

`.env` is gitignored; never commit it. Optional: `OPENROUTER_REASONING_EFFORT`
(default `low`). Remaining budget: `python check_budget.py`.

> The key is validated lazily, at call time, so the package imports and the
> test suite runs **without** credentials.

### Docker (for P5, P6 and P7)

Start Docker Desktop (Linux containers), then build the test sandbox image once:

```bash
docker build --tag ai-dev-env-sandbox:1.0 docker/sandbox
```

Without Docker the pipeline still runs; test runs and container verification
are skipped and marked as such.

**Antivirus HTTPS scanning (e.g. AVG Web Shield) or a corporate proxy.** These
re-sign TLS traffic with a root that only Windows trusts. The LLM client uses
`truststore` to verify against the OS store, so LLM calls work. Inside Docker
builds, however, `pip install` fails with `CERTIFICATE_VERIFY_FAILED`. Either
exclude `pypi.org` and `files.pythonhosted.org` from HTTPS scanning, or build
the sandbox from wheels downloaded on the host:

```powershell
.\.venv\Scripts\python.exe -m pip download --only-binary=:all: --platform manylinux2014_x86_64 --platform any --python-version 3.12 -d docker/sandbox/wheels pytest==8.3.3 pytest-cov==5.0.0
# then in docker/sandbox/Dockerfile: COPY wheels /tmp/wheels and
# pip install --no-index --find-links /tmp/wheels pytest==8.3.3 pytest-cov==5.0.0
```

Between demo runs, `scripts\demo_reset.ps1 [showcase]` restores a showcase to
its committed state and checks that Docker and the sandbox image are ready.
With `-Before` it rewinds the showcase to just before its committed maintenance
change, so the live demo can replay that change from red to green (see
`docs/demo_p7.md`); run it again without `-Before` afterwards.

---

## How to run the app

```bash
.venv/bin/python -m streamlit run src/ui/app.py
```

Open <http://localhost:8501>.

**Sidebar:** *Use LLM Cache* (default ON: reuses `.llm_cache/`, costs nothing)
and *Load a showcase* (pulls a project from `showcases/`).

**Tab "Start":** a new project from a one-line description (P1), a loaded
showcase at P4, or a drift check at P7. Docker execution can be switched off
here; a second box adds the [compose check](#p6-the-compose-check) to P6.
Once a run is going, the tab shows the progress (P1 to P7, with approved /
failed / skipped) and the whole chat with the agents.

**One tab per phase:** *P1 Requirements*, *P2-P3 Design*, *P4 Code*,
*P5 Tests*, *P6 Deployment*, *P7 Maintenance*. After every decision the tab of
the next phase opens by itself. Each phase tab has two columns:

- *Left:* while the phase waits for your review, the chat, the feedback field
  and the buttons **Approve & continue**, **Request change**, **Edit manually**
  (plus *Send failures to P4* after a test run, the P7 repair buttons and the
  *Maintenance* form). Otherwise the agents' reports for this phase.
- *Right:* the phase's artefacts (requirements; diagrams with the audit and
  *Ask about the design*; code; tests; deployment with container status; drift
  and maintenance with the commit message), and **Changes**: pick an earlier
  version and see a line diff against the current one (per requirement block,
  diagram or file). Earlier versions come from the pipeline's checkpoints.

**Tab "Standalone tools":** the original per-phase tools of Person 1 and
Person 2 (Requirements, Design, Refinement, Code, Testing & Deployment) as
sub-tabs. They keep their own data and do not share it with the pipeline run.
See [P4-P6 walkthrough and Docker verification](docs/PERSON2_P4_P6.md).

**Tab "Traceability":** pick a requirement and follow it to the architectural
decisions and class diagram elements that cite or name it, then to the classes
and methods in the code and the tests that exercise them. The second view goes
backwards, from a class or method to its requirements. Sources are the
pipeline run, the session or a loaded showcase. Ids are matched where an
artefact cites them. The generated code does not cite ids, so the step to the
code matches class and method names: a heuristic, not a guarantee.

**Diagrams** are shown one at a time with a picker, in every view. The class
diagram also has a *Simplified view (Graphviz)*: easier to read, but all
relations look alike and stereotypes are hidden, so Mermaid stays the default.

### Run a showcase without the UI

```bash
# P4 -> P5 -> P6 for a showcase, every gate approved automatically,
# never approving a failure. Writes pipeline_run_log.json.
.venv/bin/python scripts/run_pipeline_showcase.py 01_small_task_tracker
.venv/bin/python scripts/run_pipeline_showcase.py 01_small_task_tracker --strict-p6-review
```

The runs of showcases 1 (P7), 2 and 3, with every review decision and feedback text
given at the gates, are in [`scripts/showcase_runs/`](scripts/showcase_runs/README.md).

### Run a generated deployment

The generated Dockerfile needs the code (`p4_code/`) and the deployment files
(`p6_deployment/`) in one build context. `scripts/package_deployment.py`
puts them together in `showcases/<name>/dist/` (gitignored):

```bash
.venv/bin/python scripts/package_deployment.py 02_medium_booking
cd showcases/02_medium_booking/dist && docker compose up -d --build
```

`--check` builds and starts every showcase's generated compose file, waits
until each service is up (and healthy, where a health check is defined) and
removes everything again:

```bash
.venv/bin/python scripts/package_deployment.py --check
```

### P6: the compose check

The P6 verification checks `run.sh` and `healthcheck.sh` in a locked-down
image (no network, read-only, nothing from the generated Dockerfile runs). The
generated Dockerfile and compose file are untrusted model output, so that
stays the default. The start screen has a second, opt-in box: *P6: also start
the generated Dockerfile and compose file*. With it, after the locked-down
check passes, P6 writes the code and the generated files into one build
context and runs `docker compose up --build --wait`: every service must start
and pass its health check. Host ports, container names and image names are
reset for the check, so it runs next to a deployment that is already up and
never replaces its image; containers, volumes and images are removed
afterwards. A failure blocks the approval. The check needs network for the
base image and `pip install`, and takes about 20 seconds per showcase
with a cached base image.

All four showcases pass it. A Sea Battle Dockerfile whose `CMD` starts a
module that does not exist passes the locked-down check (which uses `run.sh`)
and fails the compose check (`container ... is unhealthy`). After a change
request (P7) the pipeline returns to P6, which generates the deployment again
for the changed code; with the box on, that new deployment is then started.

The left-wing CLI is still available:
`python -m src.cli_left_wing --project showcases/my_project`
(full guide: [`docs/cli_left_wing.md`](docs/cli_left_wing.md)).

---

## How to run the demo

The step-by-step script is [`docs/demo_p7.md`](docs/demo_p7.md). In short:

1. Start Docker, start the app, keep *Use LLM Cache* ON, load
   `01_small_task_tracker`, open the **Start** tab.
2. **Drift:** *Start drift check (P7)*, rename `markDone` to `complete` in
   `showcases/01_small_task_tracker/p4_code/app/models.py`, *Reload code from
   disk*, then repair with *Update code from diagram* and *Update diagram from
   code*.
3. **Maintenance:** paste the exact change request from the demo script into
   *Maintenance* and approve the five steps: red tests, green fix,
   additive / minor (1.0.0 to 1.1.0), aligned requirements and diagrams,
   commit message.

All LLM answers for these exact inputs were cached in a dry run, so the demo
runs fast and costs nothing on that machine. **Warm the cache on the demo
machine first** (`.llm_cache/` is gitignored). Approvals write into
`showcases/01_small_task_tracker/`; reset with `git checkout` afterwards.

---

## How to test it

Offline, no API key, no network, no Docker:

```bash
.venv/bin/python -m pytest -q          # 250 tests, 1 opt-in Docker test skipped
```

Live Docker fixture of Person 2 (no LLM):

```bash
P4_P6_APPROVE_DOCKER=1 .venv/bin/python -m pytest -q -rP tests/test_p4_p6_integration.py -k live-docker
```

`pytest.ini` limits collection to `tests/`; generated suites under
`showcases/` only run inside the Docker sandbox.

| File | Proves |
| :--- | :--- |
| `test_llm_retry.py` | truncated JSON is retried and dumped; empty content reports `finish_reason`; fences are stripped; a missing key fails fast; the cache avoids a second call |
| `test_consistency_checks.py`, `test_consistency_invariant.py` | deterministic design checks; recorded issues **always** force `is_consistent = false` |
| `test_exporter.py`, `test_agents_with_stub.py`, `test_regressions.py` | P1-P3 artefacts, normalisation of model slips, ambiguity handling |
| `test_p4_codegen.py`, `test_p5_*.py`, `test_p6_deployment.py`, `test_p4_p6_integration.py`, `test_right_wing_ui.py` | P4-P6 generation, sandbox isolation, deployment verification and approval gates |
| `test_orchestration.py` | the LangGraph flow: review gates, refine/edit/bugfix cycles, failed phases, blocked approvals, skipped Docker steps, start at any phase |
| `test_p6_compose_check.py` | the opt-in compose check: bundle, reset of ports and image names, cleanup after a failed start, off by default, blocks approval, start-screen box |
| `test_pipeline_ui.py` | the phase tabs drive the graph (AppTest); each approval opens the next phase's tab |
| `test_diff_view.py` | *Changes*: versions from the checkpoints, line diffs, the diff after a requested change |
| `test_p7_drift.py` | drift in both directions, exceptions as info, `align_uml` round trip, the UI demo scenario |
| `test_p7_other_diagrams.py` | sequence calls and states against the code, warnings not counted as drift, a stale sequence diagram after a rename |
| `test_trace.py` | requirement to design, code and tests and back, id and name matching, the Traceability tab on a showcase |
| `test_p7_maintenance.py` | the full corrective cycle (1.0.0 to 1.0.1), "not reproduced" and "no Docker" gates, API rule overriding the model, commit message |
| `test_design_qa.py` | P2 design discussion: answers never change the design, invented ids are dropped, follow-up history is capped |
| `test_inject_bug_check.py` | the injected-bug mutations still apply to the committed showcase code |
| `test_p1_editing_ui.py` | every requirement field is editable in P1; an edit withdraws approval; a design made from older requirements is flagged; edit boxes reset when the document is replaced |

### Do the generated tests catch bugs? (C7)

`scripts/inject_bug_check.py` injects one bug per showcase, each violating a
specific requirement, into an in-memory copy of the committed code (no file in
`p4_code/` is modified). It then runs the showcase's own generated suite in the
P5 sandbox, first against the buggy copy and then against the original code.
No LLM is involved, so the run is free and reproducible (needs Docker):

```bash
.venv/bin/python scripts/inject_bug_check.py            # all showcases, ~3 minutes
.venv/bin/python scripts/inject_bug_check.py 01_small_task_tracker   # ~5 seconds, good for the demo
```

| Showcase | Injected bug | Requirement | With bug | After fix |
| :--- | :--- | :--- | :--- | :--- |
| `01_small_task_tracker` | `markDone()` leaves the task open | REQ-1.4 | 6 failed, 60 passed | 66 passed |
| `02_medium_booking` | `UNIQUE (room_id, slot_start)` dropped | REQ-3.2 | 5 failed, 68 passed | 73 passed |
| `03_large_alerting` | `Armed` guard removed, rule re-fires | REQ-2.3 | 3 failed, 53 passed | 56 passed |
| `04_sea_battle` | turn check removed, a player fires twice in a row | REQ-4.2 | 3 failed, 31 passed | 34 passed |

The evidence, including the diff and the names of the failing tests, is in
`showcases/<name>/p5_tests/injected_bug.md` (and `.json`).

A finding from choosing the bugs: making the task-tracker search case-sensitive
is *not* a useful mutation, because SQLite's `LIKE` is already case-insensitive
for ASCII, so the bug cannot change behaviour. A mutation is only evidence if
it breaks a requirement.

---

## Repository layout

```
src/
  core/
    llm.py                      # structured LLM client (cache, retries, schema)
    state.py                    # Pydantic contracts for P1-P7 and the orchestration
    trace.py                    # requirement -> design -> code -> tests links
  agents/
    p1_requirements/            # P1 (Person 1)
    p2_p3_design/               # P2/P3 and the left-wing exporter (Person 1)
    p4_codegen/                 # UML-driven code generation, UML parser (Person 2)
    p5_testing/                 # test generation, self-healing, Docker sandbox (Person 2)
    p6_deployment/              # deployment generation and verification (Person 2)
    p7_maintenance/             # drift.py, agent.py, maintenance.py (Person 3)
  orchestration/
    nodes.py                    # one adapter per phase around the agents
    graph.py                    # LangGraph state graph, review gates, Orchestrator API
  ui/
    app.py                      # Streamlit app with all tabs
    pipeline_view.py            # main view: pipeline, chat, buttons, artefact viewer
    trace_view.py               # Traceability tab
  cli_left_wing.py              # interactive P1 -> P3 CLI
docker/sandbox/                 # image for P5 test runs
scripts/
  run_pipeline_showcase.py      # run a showcase through the graph from P4
  run_showcase.py, run_showcase_from_file.py, inspect_design.py   # left-wing helpers
  showcase_runs/                # drivers and review decisions for showcases 1 (P7), 2 and 3
showcases/
  01_small_task_tracker/        # P1-P7
  02_medium_booking/            # P1-P7, maintenance CR-1 (2.0.0)
  03_large_alerting/            # P1-P7, maintenance CR-1 (1.0.1)
  04_sea_battle/                # extra: P1-P7, CR-1 (1.1.0) and CR-2 (1.1.1), review_log/
tests/                          # offline suite and opt-in Docker smoke test
docs/                           # course brief, plan, per-person notes, AI log, demo
```

---

## P1-P3 in detail (Person 1)

> **Full CLI guide for P1-P3:** the complete step-by-step guide to the left-wing
> CLI (options, non-interactive and interactive runs, answering clarification
> questions, approving, refining and auditing in P3, inspecting the artefacts)
> is in [`docs/cli_left_wing.md`](docs/cli_left_wing.md). Scope and design
> decisions of P1-P3 are in [`docs/PERSON1.md`](docs/PERSON1.md).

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
- **Self-repairing normalisation** fills missing/duplicate IDs and empty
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

**Discussing the design (`DesignAgent.explain_design`).** Under the diagrams
(Design tab and the pipeline's Design view) the developer can ask *why* a choice
was made or ask for an alternative. Asking never changes the design. Each
answer cites the diagram elements, requirement ids and `AD-n` decisions behind
it, and says so when a choice is only a modelling assumption. Cited ids that do
not exist are removed deterministically. A proposed alternative comes with its
trade-offs; **Use as change request** sends it through P3 refinement (Design tab)
or puts it in the feedback field at a P2/P3 review gate (pipeline), so the
developer still approves every change.

### P3 - Design refinement and audit (`DesignAgent`)

- **`refine_design`** applies a developer change request across *all* diagrams
  and the architectural decisions at once. Diagrams the model fails to return
  are restored from the previous version rather than silently dropped.
- **`self_review_design`** audits the design against the requirements and the
  five consistency rules.
- **Deterministic checks in plain Python** (`run_programmatic_consistency_checks`)
  run on top of the LLM's self-report: missing diagrams, wrong Mermaid headers,
  missing system boundary, unlabelled activity branches, missing swimlanes,
  missing status enumeration or multiplicities, missing `[*]` pseudo-states,
  missing dashed response arrows, unlabelled deployment paths, missing
  architectural decisions, and state names missing from the class diagram.

**The invariant: a self-report is not evidence.** Any recorded issue, from the
LLM or from the deterministic checks, forces `is_consistent = false`
(`tests/test_consistency_invariant.py`).

### Infrastructure

- **`LLMClient`** (`src/core/llm.py`): structured calls only; disk cache in
  `.llm_cache/` keyed by model + prompts + schema; retries on truncated JSON
  with the payload dumped to `debug/` (gitignored); fail fast on a missing key;
  `max_tokens` 32k because reasoning tokens count against it.
- **Artefact layout per project** (`showcases/<name>/`):
  ```
  p1_requirements/   requirements.json, requirements.md
  p2_design/         01_use_case.mmd ... 07_deployment.mmd, design.json
  p3_refined/        refined design (showcase 1)
  docs/design.md     all seven views, Piz Alva style
  p4_code/           generated source + code.json
  p5_tests/          generated pytest suite + tests.json
  p6_deployment/     Dockerfile, docker-compose.yml, run.sh, healthcheck.sh
  p7_maintenance/    aligned design, drift_report.json, changes/, maintenance.json
  CHANGELOG.md       written by the maintenance cycle
  project_state.json snapshot of the ProjectState
  ```

---

## Failure handling

The pipeline assumes the model is wrong some of the time and is built to fail
visibly rather than quietly.

| Failure | What happens | Guard |
| :--- | :--- | :--- |
| Vague or incomplete request | `is_ambiguous = true` plus clarification questions | P1 prompts; approval blocked while questions are open |
| A diagram is missing, malformed or inconsistent | The design is marked inconsistent and the gap is named | `run_programmatic_consistency_checks`, the invariant |
| Truncated or unparseable JSON | Retried, then the raw payload is dumped to `debug/` | `LLMClient` |
| An agent raises during a phase | The phase is reported as `FAILED`, the graph keeps running, *Retry* is offered | node guard in `src/orchestration/nodes.py` |
| Generated tests fail | Self-healing changes code only, tests stay frozen; approval blocked while red | P5, `approval_blocker` |
| Container exits or is unhealthy | `build_status = failed`; approval blocked; refine P6 with feedback | P6 verification |
| The generated Dockerfile or compose file does not start | `compose_status = failed`; approval blocked; refine P6 with feedback | opt-in compose check in P6 |
| Code and class diagram diverge | Drift with location; approval blocked until repaired | P7 `detect_drift` |
| A change request is not reproduced, or the fix is not green | Approval blocked | P7 maintenance gates (real pytest runs) |
| The model proposes a too small SemVer bump | Raised to what the public API diff demands | `api_rule` |

### Limits of the guarantees

- The deterministic design checks are **structural**; they cannot catch a
  semantically wrong guard or a contradictory requirement. `is_consistent: true`
  is a floor, not a guarantee.
- A green verification is only as strong as the generated checks. In showcase 1
  the first P6 repair weakened the smoke checks; a mutation check showed that
  only the strict version catches a broken `search` (see `docs/ai_log.md`).
- P7 compares the class diagram with the code, and checks the sequence and
  state machine diagrams by name only (warnings). The activity diagram is
  prose and is not checked. *Update diagram from code* changes only the class
  diagram; the maintenance cycle refines all seven.
- The cache is keyed on prompts and schema: changing a prompt or an input
  invalidates the cached answers. Self-healing prompts contain test output with
  random ports, so a replay of P5 is not deterministic. Start a demo of P7 from
  the exported artefacts instead of replaying P4 to P6.
- Unit tests, the design audit and the health probe do not see failures between
  processes. In showcase 3 all of them passed while a startup race crashed about
  one start in ten.

## Known limitations

- P6 verifies a single isolated service. See the [P4-P6 scope](docs/PERSON2_P4_P6.md).
- By default the P6 verification runs the generated `run.sh` and
  `healthcheck.sh` in an image built from a fixed, locked-down Dockerfile; it
  does not build the generated Dockerfile or start the generated compose file.
  Showcase 3's compose file passed that check, but its services could not
  write to the `/data` volume and its workers inherited a web health check
  (both fixed by hand, see its `CHANGELOG.md`; the first is now a P6
  validation rule). The opt-in *compose check* closes the gap (see
  [P6: the compose check](#p6-the-compose-check)); it runs the generated build
  with network access, so it is off by default.
- The compose check runs only after the locked-down check passed, and that
  check installs no packages: an app with third-party requirements fails it
  first, even when its compose file would start.
- The LangGraph checkpointer is in memory; a Streamlit restart loses running
  pipelines (SQLite checkpointer is an open point).
- The pipeline's phase tabs and the standalone tools do not share state.
- *Edit manually* edits the artefact as JSON (the P7 class diagram editor is
  plain Mermaid).
- The *Traceability* tab links requirements to code by class and method
  names, because generated code carries no requirement ids. Only showcase 1's
  tests name ids (for example `REQ-1.4` in a module docstring); for the others
  the link to the tests also runs by name.
- Showcase 2's final design is marked inconsistent (4 issues). Its state
  machine models the booking lifecycle (Requested, Stored, Deleted), but the
  code has no status field: a booking is a row that exists or is deleted.
  Maintenance CR-1 removed the `BookingStatus` enumeration the model had
  added, because the code has none, and the check now reports the states as
  missing from the class diagram. Until 2026-12-09 the stored audit still
  said "consistent": it was written before that alignment step.
- Large projects exceed the default `max_tokens` of 32k in P4; showcase 3 ran
  with `LLMClient(max_tokens=96000)`.
- A P4 bugfix regenerates the whole code without seeing the current version, so
  names outside the class diagram can change and break the frozen tests.

## Further reading

- [`docs/HANDOVER.md`](docs/HANDOVER.md) - state, setup and pitfalls (P1-P6)
- [`docs/project_requirements.md`](docs/project_requirements.md) - course brief and criteria C1-C7
- [`docs/PERSON1.md`](docs/PERSON1.md) - P1-P3 scope, decisions and failure handling
- [`docs/cli_left_wing.md`](docs/cli_left_wing.md) - step-by-step guide to the left-wing CLI (P1-P3)
- [`docs/PERSON2_P4_P6.md`](docs/PERSON2_P4_P6.md) - P4-P6 review and Docker verification
- [`docs/demo_p7.md`](docs/demo_p7.md) - demo script for drift detection and maintenance
- [`docs/ai_log.md`](docs/ai_log.md) - where DeepSeek and the development tools failed or hallucinated
- [`docs/report_notes.md`](docs/report_notes.md) - design limits and open points (Person 3)
- [`docs/project_plan_and_roles.md`](docs/project_plan_and_roles.md), [`docs/first_steps.md`](docs/first_steps.md) - historical
