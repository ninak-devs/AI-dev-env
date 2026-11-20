# Plan for Person 2 (P4-P6) and Person 3 (P7, orchestration, UI)

> Written after P1-P3 was finished and verified. The original project plan
> (`project_plan_and_roles.md`) describes an earlier design; where the two
> disagree, this document and the code in `src/` are authoritative.

## 1. What changed since the original plan

| Original plan | Reality now |
| :--- | :--- |
| "4 mandatory diagrams" | **7** diagrams, each a Mermaid string |
| `use_case`, `architecture`, `items`, `is_clarified` | different field names, see section 2 |
| "LangGraph state graph" | installed and in `requirements.txt`, but **no state graph is written** yet |
| P1-P3 open | **done**: 34 tests green, showcases 1 and 2 populated |
| Showcases 1-3 | 1 done (P1+P2+P3); 2 done through P2; **3 still missing** |

The single most important change: `src/core/state.py` was rewritten. Code that
uses the old field names fails immediately with a `ValidationError`.

## 2. The contracts you must build against

### `src/core/state.py`

```python
RequirementsDocument:  raw_prompt, is_ambiguous, clarification_questions,
                       user_requirements: list[str],
                       system_requirements: list[SystemRequirement],
                       non_functional_requirements, is_approved
                       .unanswered_questions()

SystemRequirement:     id, user_requirement_ref, title, specification,
                       acceptance_criteria: list[str]

UMLDiagrams:           7 x *_diagram: str | None, architectural_decisions,
                       consistency_check, is_approved
                       .DIAGRAM_FIELDS   .diagrams()   .missing_diagrams()

ProjectState:          maintenance_log AND ai_log (both), .log(msg)

GeneratedCode:         files: dict[str, str], is_approved      # P4 fills this
TestResult:            test_files, passed, coverage_percent,
                       stdout, stderr, retry_count              # P5 fills this
DeploymentArtefacts:   dockerfile, docker_compose, run_script  # P6 fills this
```

Use `ProjectState.log()` rather than appending to one list, so both audit
trails stay in sync.

### `src/core/llm.py`

```python
LLMClient(use_cache=True, max_tokens=32000, reasoning_effort=None)
    .call_structured(system_prompt, user_prompt, ResponseModel,
                     use_cache=None, attempts=2) -> ResponseModel
```

Always go through this wrapper, never the OpenAI SDK directly: you get schema
validation, the disk cache and the retry handling for free. Errors raise
`LLMError`. The cache lives in `.llm_cache/`, keyed by model + prompts + schema.

### Artefacts already on disk

`exporter.py` writes, per showcase:

```
p1_requirements/requirements.json   (machine readable)
p1_requirements/requirements.md     (reviewable)
p2_design/01_use_case.mmd ... 07_deployment.mmd
p2_design/design.json
p3_refined/                          (only showcase 1 so far)
docs/design.md                       (Piz Alva style, all seven views)
```

## 3. Person 2 - P4, P5, P6

### P4: code generation - the real design decision

The diagrams exist as **Mermaid strings**, not as structured classes. There are
no `Class` objects carrying attributes and methods. Two options:

- **(a) Let the LLM read the Mermaid text.** Fast, but you would generate code
  from prose rather than from the model. Hard to defend against the requirement
  that code must be derived from the UML.
- **(b) Write a structure extractor** that parses `class_diagram` into a
  `ClassModel` (classes, attributes, methods, multiplicities) and generate code
  from that. More work, but this is where criteria C1/C5 are actually awarded.

**Recommendation: (b), at minimum for the class diagram.**

Tasks:

- [ ] Add a `ClassModel` to `state.py` - coordinate with Person 1, who owns that file
- [ ] Derive tests from `system_requirements[].acceptance_criteria`, not from the prompt
- [ ] Emit a workspace layout per showcase (`src/`, `models/`, `services/`)
- [ ] Security: no hard-coded secrets, validate all input

### P5: testing and self-healing

- [ ] Fill `TestResult`; run `pytest` + `pytest-cov` as a subprocess **inside the showcase folder**
- [ ] Self-healing loop: failure -> stack trace + code back to the LLM -> repair
- [ ] **Never weaken the test to make it pass.** That is the failure mode reviewers look for
- [ ] Increment `retry_count`; give up after N attempts
- [ ] Demonstrate mutation testing for criterion C7

### P6: deployment

- [ ] Fill `DeploymentArtefacts`
- [ ] Build the containers locally and **actually run the health check**

## 4. Person 3 - P7, orchestration, UI

### Critical path warning

Drift detection needs code from Person 2 and diagrams from Person 1. Person 3
cannot start P7 productively. Work in phases instead.

### Phase A - start immediately

- [ ] Save and load `ProjectState` as JSON (`exporter.save_state` already exists)
- [ ] **Diagram side of drift detection:** parse `03_class.mmd` into classes and
  methods. This produces the comparison baseline Person 2 needs.
- [ ] Implement review gates as a reusable function.

### Phase B - once P4 runs

- [ ] Code side via `ast`, compare against Phase A, set `drift_detected`
- [ ] Offer bidirectional repair (diagram to code, or code to diagram)

### Phase C - partly done already

The Streamlit app already exists at `src/ui/app.py` and covers P1-P3 end to end
(prompt -> requirements -> approval -> design -> refinement -> export), including
Mermaid rendering, the consistency audit, showcase loading and the cache toggle.
Extend it rather than starting a new UI.

- [x] Streamlit UI for P1-P3 (`src/ui/app.py`, run with
  `streamlit run src/ui/app.py`)
- [ ] P4-P6 tab (currently a placeholder) - render generated code, tests, deployment
- [ ] P7 tab (currently a placeholder) - drift results and the maintenance log
- [ ] Optional: two-pane layout (left: chat and gates; right: Mermaid, code, tests)
- [ ] Secure the shell tool: workspace-only, block destructive commands

## 5. Order of work that actually unblocks people

```
Person 2:  P4 --> P5 --> P6
Person 3:  Phase A (parser) --> wait --> Phase B (drift) --> Phase C (extend the UI)
Person 1:  run showcase 3 through the P1-P3 pipeline; P3 refinement for showcase 2
```

## 6. Three things to know

1. **`is_consistent: true` is not proof.** It is a floor, not a guarantee. The
   deterministic checks catch structural violations, not semantic contradictions
   between views. The committed P3 artefact for showcase 1 reports 0 issues and
   8 *suggestions* (those are design justifications, not defects) - earlier
   development runs did surface real contradictions, which is why the flag alone
   should not be trusted.
2. **`maintenance_log` and `ai_log` both exist** for backwards compatibility.
   Use `.log()` so both stay in sync.
3. **`.llm_cache/` protects the budget.** The key covers model + prompts +
   schema, so changing a prompt costs a fresh call. Warm the cache before a demo.

## 7. Before you start

Read [`HANDOVER.md`](HANDOVER.md) first: cloning, setup, how to run the UI and
CLI, and the state of each showcase. This plan assumes you have done that.

One gap in the notes above, found while checking them against the code:

- **There is no `load_state`.** `exporter.save_state` exists, but nothing loads
  it back. Phase A below is still open - do not assume half of it is done.
