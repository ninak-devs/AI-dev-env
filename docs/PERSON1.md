# Person 1 - Requirements & Architecture (P1-P3)

This document describes the left wing of the pipeline: turning a vague idea into
an approved requirements document (P1) and a complete, mutually consistent UML
design (P2/P3).

## 1. What is implemented

| Phase | Responsibility | Module |
| :--- | :--- | :--- |
| P1 | Analyse a vague description, ask clarifying questions instead of guessing, fold answers in, refine on feedback | `src/agents/p1_requirements/` |
| P2 | Derive seven Mermaid views plus architectural decisions from the approved requirements | `src/agents/p2_p3_design/agent.py` |
| P3 | Apply developer feedback consistently across all views; run a self-audit against the consistency rules | `src/agents/p2_p3_design/agent.py` |
| - | Persist artefacts (JSON + Markdown + `.mmd`) | `src/agents/p2_p3_design/exporter.py` |
| - | Shared data contract between all phases | `src/core/state.py` |
| - | Structured LLM access with schema enforcement, cache, retries | `src/core/llm.py` |

## 2. Design decisions worth defending

### Structured output instead of text parsing
Every agent call passes a Pydantic model. The client serialises its JSON schema
into the prompt and validates the response against the same model. Agents never
parse free text, so a prompt change cannot silently break downstream code.

### Deterministic checks on top of the LLM self-review
The model reports its own `consistency_check`, but a self-report is not evidence.
`DesignAgent.run_programmatic_consistency_checks` additionally verifies, in plain
Python:

- all seven diagrams exist and carry the right Mermaid header,
- the use case diagram declares an explicit system boundary,
- decision nodes in the activity diagram have labelled branches and swimlanes,
- the class diagram has a status enumeration and multiplicities,
- the state machine has initial/final pseudo-states,
- the sequence diagram uses dashed responses,
- deployment paths carry protocol and data labels,
- state names also appear in the class diagram (Rule 4).

If the model claims "consistent" but a check fails, the design is marked
inconsistent. This is the "immediately verifiable output" requirement.

### Failure handling
Long JSON streams occasionally truncate mid-string. That is transient, so
`call_structured` re-requests up to `attempts` times, dumps the offending payload
to `debug/`, and reports `finish_reason` in the error. A missing API key fails
immediately instead of burning retries on a configuration problem.

Reasoning tokens count against `max_tokens`. An 8k budget was exhausted by the
reasoning trace before the JSON was emitted, which surfaced as "empty content".
The budget is now 32k.

## 3. Running it

```powershell
.\.venv\Scripts\python.exe -m src.cli_left_wing --project showcases/01_small_task_tracker
```

Review gates: after P1 and during P3 the developer approves or requests changes.
Nothing advances without approval (`is_approved` stays `false` until then).

## 4. Test coverage

```powershell
.\.venv\Scripts\python.exe -m pytest tests/ -q
```

28 tests, none of which need an API key:

- `test_consistency_checks.py` - deterministic checks, including that a
  well-formed design produces *zero* false positives.
- `test_agents_with_stub.py` - agent wiring against a stub client (ID repair,
  answer handling, restoring diagrams the model dropped).
- `test_llm_retry.py` - retry on truncated JSON, cache round-trip, fail-fast on
  a missing key.
- `test_exporter.py` - artefact layout and JSON round-trip.
- `test_consistency_invariant.py` - a design that lists issues can never be
  reported as consistent, and an audit without a requirements document fails
  loudly instead of silently.

## 5. Showcase result (01_small_task_tracker)

Generated from a one-sentence prompt in ~47 s:

- P1: 6 user requirements, 13 system requirements, 6 NFRs, 5 clarification
  questions with answers.
- P2: all 7 diagrams present, 5 architectural decisions, self-audit consistent
  with 0 issues and 6 improvement suggestions.

AD-5 records explicitly that no AI service exists in this system and therefore
no confidence guard is required - a requirement-level justification rather than
a boilerplate rule application.

### P3 against the real model

P3 was exercised on the exported P2 design with a real change request ("add a
due date and make overdue tasks visible"). Two results matter:

1. **The change propagated.** The words "due"/"overdue" appear in four
   independent views afterwards (class, state machine, sequence, activity), and
   a sixth architectural decision was added. Propagation is real, not just a
   plausible-looking reply.
2. **The self-audit is stricter on a second pass.** The P2 audit reported 0
   issues. The P3 audit on the same diagrams reported 8, including a use case
   that `<<include>>`s persistence on a read-only search path, a sequence
   lifeline (`SQLiteDatabase`) with no matching class or component (Rule 2), and
   delete guards that disagree between activity, sequence and state machine
   (Rule 1). These are concrete, checkable contradictions - exactly what the
   consistency rules are for.

The second finding is the honest one to report: a single self-review pass is not
a guarantee. The deterministic checks catch structural violations; the semantic
contradictions only surfaced when the design was re-read with a specific change
in mind. `showcases/01_small_task_tracker/p3_refined/` keeps the refined design
so the two states can be compared.

## 6. Known limits

- P3 propagation was verified against the real model on showcase 1, but with a
  single change request only. Refinement on showcases 2 and 3, and chained
  multi-step refinements, are still untested.
- A clean self-audit is evidence, not proof. The same design scored 0 issues in
  P2 and 8 in P3 (section 5). `is_consistent = true` is not a guarantee.
- `reasoning_effort` defaults to `low` for demo latency. Diagram quality at
  `medium`/`high` has not been compared.
- `src/core/state.py` was rewritten. Field names differ from the original stub
  (`items`, `is_clarified`, `use_case`, `architecture`); Phases P4-P7 must use
  the current models.