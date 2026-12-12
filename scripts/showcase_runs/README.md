# Showcase runs (Person 3)

**Current runs (2026-12-12):** `drive_showcase.py` ran showcases 1, 2 and 3
from P1 to P7 plus one change request each, one review decision at a time.
Every decision and the agent's report after it are in each showcase's
`review_log/` (`cmd_NNN.json`, `out_NNN.txt`, and the initial `prompt.txt`).

**First runs (2026-12-04 to 2026-12-05):** the other scripts below ran
showcases 2 and 3 (P1 to P7) and showcase 1 (P7) through the LangGraph
orchestrator. Their results were replaced by the current runs and are in the
git history (before commit `1f433d5`). They replay the developer's review
decisions in order, so every piece of feedback given at a review gate is recorded here verbatim. LLM calls
are cached in `.llm_cache/`; scratch output goes to `debug/` (gitignored).

Usage: `python scripts/showcase_runs/<script>.py "$PWD" [stage]` from the repo root.

| Script | What it does |
| --- | --- |
| `drive_showcase.py` | Current runs of showcases 1 to 3, P1 to P7 plus a change request, one decision at a time (`python drive_showcase.py <run dir> <project>`) |
| `s2_p1_refine.py` | Showcase 2: answers to the five P1 questions and the stdlib feedback (replaces FastAPI) |
| `s2_run.py` | Showcase 2, P1 to P3 by stage (`p1`, `p2`, `p3`, `p3fix`, `export`) |
| `s2_p4p6.py` | Showcase 2, P4 to P6 with Docker: test review feedback, targeted bugfix note |
| `s2_p7.py` | Showcase 2, P7 from the exported artefacts: drift repair, change request (cancellation notice) |
| `s3_run.py` | Showcase 3, P1 to P3 by stage, answers and architecture feedback |
| `s3_p4p6.py` | Showcase 3, P4 to P6 with Docker (`max_tokens=96000`, see `docs/ai_log.md`) |
| `s3_p7.py` | Showcase 3, P7: drift repair, bug report (startup race), step 2 feedback |
| `s1_p7.py` | Showcase 1, P7 (2026-12-05): drift repair, change request "overdue warning" verbatim from `docs/demo_p7.md` (additive, 1.0.0 to 1.1.0) |
| `race_stress.py` | Stress test that reproduces the startup race outside the pipeline |

Notes:

- Replays are not fully deterministic: self-healing prompts contain test output
  with random ports, so those calls miss the cache. P7 therefore starts from the
  exported artefacts, like the UI's "drift check at P7" option.
- A failure is never approved automatically; the scripts stop instead.
