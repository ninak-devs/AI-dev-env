# Project Plan: AI-Assisted Software Engineering Environment

**Course:** Coding with AI (WS 2026) - Institute of Computer Science, University of St. Gallen (Prof. Dr. Guido Salvaneschi / Dr. Luca Di Grazia)  
**Team size:** 3 people (special approval)  
**Model & tooling:** OpenRouter (`deepseek/deepseek-v4.1-flash-1017`) / LangGraph / Streamlit / Mermaid.js / MCP

---

## 1. Milestones and deadlines

- **Group registration by email:** October 14, 23:59  
- **Project presentations & live demo (in person, strictly 12 min):** December 7 - December 14  
- **Code submission (GitHub repository with all artefacts):** December 16, 23:59  
- **Individual final report (6 pages per person, A4, 12pt Times):** December 30, 23:59

---

## 2. Core architecture and lecture principles

Based on the lectures and case studies (*VeloCity*, *Lakeside*, *Piz Alva*), the system must satisfy the following guidelines:

1. **The wings matter (criteria C1 & C5):** Pure code generation is baseline technology; the grade is decided by the phases before it (P1-P3) and after it (P5-P7).  
2. **Human-in-the-loop (criterion C3):** The developer remains the director. After each phase the system waits in a review state (approve, correct the prompt, or edit manually).  
3. **Auditability & boundaries:** External vs. internal services (boundary decisions) must be argued. AI results in the model must be stored as first-class entities with `confidence` and `modelVersion`.  
4. **Disciplined maintenance:** Changes follow the lecture cycle (reproduce -> failing test -> fix -> classify/version -> align design).  
5. **AI log:** Record where DeepSeek fails, hallucinates artefacts, or ignores constraints (important for the individual report).

---

## 3. Roles and task split

```
+------------------------------------------------------------------------+
|                        ORCHESTRATION & UI (Person 3)                   |
|               [LangGraph state machine | Streamlit 2-pane UI]          |
+---------------------------------+--------------------------------------+
                                  |
         +------------------------+------------------------+
         v                                                 v
+-------------------------------+         +-------------------------------+
|     LEFT WING (Person 1)      |         |     RIGHT WING (Person 2)     |
|   P1: Requirements spec       |         |   P4: Code generation         |
|   P2: Multi-view UML design   |         |   P5: Testing & self-healing  |
|   P3: Design refinement       |         |   P6: Deployment & sandbox    |
+-------------------------------+         +-------------------------------+
                                  |
         +------------------------+------------------------+
         v                                                 v
+-------------------------------+         +-------------------------------+
|     P7 & CONSISTENCY (P3)     |         |   SHARED RESPONSIBILITY       |
|   Drift detection (code vs UML)|        |   3 showcase projects         |
|   Bidirectional propagation    |        |   Live demo & presentation    |
|   MCP sandboxing & security    |        |   Individual 6-page report    |
+-------------------------------+         +-------------------------------+
```

---

### Person 1: Requirements engineering & multi-view UML design ("left wing")

*Focus: P1, P2, P3; criteria C1, C5, C7*

#### Phase P1: Requirements agent

- [x] **Prompt pipeline for requirements analysis:**
  - Analyse the user description and identify ambiguities and gaps (*requirements imprecision*).
  - Dialogue loop: ask clarifying questions instead of guessing (storage location, user roles, constraints).
- [x] **Structuring the requirements document:**
  - Split into **user requirements** (business goals) and **system requirements** (precisely numbered `REQ-1.1`, `REQ-1.2` with measurable acceptance criteria).
  - A dedicated category for **non-functional requirements (NFRs)**: performance, security, privacy.
- [x] **Review gate:** export as machine-readable JSON (`requirements.json`) and Markdown (`requirements.md`) for developer feedback.

#### Phases P2 & P3: Multi-view UML design & refinement

- [x] **Mermaid generators for all seven diagrams:**
  - **1. Use case diagram:** roles as actors, goals as *verb + object*, `<<include>>`/`<<extend>>`, system boundary with an explicit justification of whether AI services sit inside or outside (*boundary decision*).
  - **2. Activity diagram ("the workhorse"):** swimlanes (user, system/AI, human agent), **confidence guard**, **human review lane** on uncertainty or error, all unhappy paths modelled to an end node.
  - **3. Conceptual class diagram:** domain vocabulary without SQL or implementation detail, cardinalities (`1`, `0..1`, `1..*`), an **auditable AI object** where AI is used (`AIAssessment` with `confidence`, `modelVersion`, `timestamp`).
  - **4. State machine diagram:** lifecycle of the primary entity with transition guards matching the status enumeration.
  - **5. Sequence diagram:** chronological flow, context built before the LLM call, synchronous requests vs. asynchronous events.
  - **6. Component diagram:** `<<component>>` with provided/required interfaces.
  - **7. Deployment diagram:** `<<device>>`/`<<artifact>>` with labelled communication paths.
- [x] **P3 design refinement loop:**
  - Interactive changes to diagrams on developer feedback.
  - Multi-diagram consistency: changing an entity in the class diagram propagates to the other views.
  - **Agent self-review:** automatic check for missing classes, unclear responsibilities, or uncovered requirements before the developer review.

---

### Person 2: Code generation, testing & deployment ("right wing")

*Focus: P4, P5, P6; criteria C1, C5, C6, C7*

#### Phase P4: UML-driven code generation

- [ ] **Structured code generation:**
  - Code must not come from the vague initial prompt but strictly from the approved UML diagrams (class names, methods, attributes, call hierarchy).
  - Best practices and security checks (no hard-coded secrets, input validation, OWASP risks).
  - Create the project workspace layout (`src/`, modules, models, services).

#### Phase P5: Testing & self-healing loop

- [ ] **Test generation from the specification:**
  - Derive tests from (1) acceptance criteria of the system requirements, (2) decision paths of the activity diagram, (3) boundaries and edge cases.
  - Generate unit and integration tests with `pytest`.
- [ ] **Test execution and reporting tool:**
  - Attach a tool/subprocess to run tests in isolation in the workspace.
  - Measure **test coverage** (line and branch coverage via `pytest-cov`).
- [ ] **Mutation testing / fault injection (criterion C7):**
  - Demonstrate that tests catch real bugs (mutation testing, e.g. mutmut, or deliberate bug injection for the demo).
- [ ] **Self-healing loop (automatic debugging):**
  - On failure, return the error message, stack trace and affected code to the agent.
  - The agent repairs the source code (never weakens the test) until all tests are green.

#### Phase P6: Deployment & sandbox

- [ ] **Generate deployment artefacts:**
  - Runnable `Dockerfile`, `docker-compose.yml` and start scripts (`run.sh` / `start.bat`).
  - Configuration and environment variables matching the chosen architecture.
- [ ] **Runnability validation:**
  - Tool call to build and start the containers locally.
  - Check that the services are reachable from outside (health check).

---

### Person 3: Orchestration, drift detection, security & UI

*Focus: P7, architecture, C2, C3, C4*

#### Multi-agent architecture & state management (criterion C4)

- [ ] **Set up the LangGraph state graph:**
  - Central state management (`ProjectState`) with Pydantic for all artefacts (requirements, UML, code, tests, Docker).
  - Cyclic graph edges for refinement, bug-fix loops and maintenance.
- [ ] **Human-in-the-loop interrupts:**
  - Interrupt points after each phase so the system waits for developer approval.
- [ ] **LLM wrapper & resilience:**
  - OpenRouter connection (`deepseek/deepseek-v4.1-flash-1017`).
  - Prompt caching and structured output (Pydantic/JSON mode) to protect token cost and daily limits.

#### P7: Maintenance, consistency & drift detection (criterion C2)

- [ ] **Five-step maintenance pipeline per the lecture:**
  1. *Reproduce:* reproduce the fault with a test scenario.
  2. *Failing test:* write a red test that isolates the misbehaviour.
  3. *Fix:* minimal code fix until all tests are green.
  4. *Classify & version:* classify per ISO (*corrective, preventive, adaptive, additive, perfective, emergency*) and bump SemVer (*patch, minor, major*).
  5. *Align design:* update `design.md` and the diagrams in the same commit.
- [ ] **Drift detection (code vs. UML):**
  - Mechanism (e.g. via Python `ast`) that checks whether classes/methods in the code diverge from the diagrams (e.g. after manual edits).
  - Offer bidirectional repair: adapt the diagram to the code or the code to the diagram.

#### MCP tools, sandboxing & agent security

- [ ] **Safe tool infrastructure / MCP servers:**
  - Encapsulate workspace file access (read, write, list).
  - Secure shell execution (commands only inside the workspace; block destructive system commands per GuardiAgent/OWASP LLM06).

#### Developer interface & usability (criterion C3)

- [ ] **Streamlit dashboard (two-column layout):**
  - **Left column:** chat with the agents, current process step, correction prompt field, buttons (`Approve & continue`, `Change / refine`, `Edit manually`).
  - **Right column:** live artefact viewer with Mermaid.js rendering, code viewer with syntax highlighting, test reports and container status.

---

## 4. Shared team tasks

### 1. Run the three showcase projects (criterion C6)

- [ ] **Showcase 1 (small):** CLI task tracker with SQLite (focus: fast end-to-end pipeline, unit tests, additive maintenance).
- [ ] **Showcase 2 (medium):** room/resource booking system with FastAPI, persistent storage and Docker (focus: sequence diagrams, conflict logic, docker-compose, corrective maintenance).
- [ ] **Showcase 3 (large - stress test for DeepSeek):** distributed weather/market alerting service with worker, event queue and frontend (focus: multiple containers, exposing the model's limits on context length and consistency).

### 2. Final presentation (December 7-14)

- [ ] Keep strictly to the 12-minute limit (rehearse with a timer).
- [ ] Live demo: show requirements with clarifying questions, change a diagram live, show a test run and a propagated maintenance change.
- [ ] Prepare a backup video (only for the emergency case of an API outage).

### 3. Individual report (by December 30)

- [ ] Every team member writes their **own 6-page report** (A4, 12pt Times).
- [ ] Structure along P1 to P7 with an honest reflection: where did the agents fail? What happened with drift detection? Which interaction modes (prompting vs. agentic loop) were effective?

---

## 5. Immediate next steps

1. **GitHub setup & branching:**
   - Person 3 reviews the repo setup and creates the base LangGraph script.
   - Each person creates a feature branch:
     - Person 1: `feature/p1-p2-requirements-design`
     - Person 2: `feature/p4-p5-codegen-testing`
     - Person 3: `feature/orchestration-ui`
2. **API validation:**
   - Run a test call to `deepseek/deepseek-v4.1-flash-1017` via OpenRouter to check JSON mode and latency.
3. **Start P1 & P2:**
   - Person 1 starts with `src/agents/p1_requirements/agent.py` and the Mermaid prompts.