# CR-1: CR-1 requests a new pause/resume lifecycle for rules so paused rules remain stored and visible but are excluded from evaluation and alerting until resumed.

- Category: **additive**, SemVer: **minor** (1.0.0 -> 1.1.0)
- Status: closed

## Request

Users should be able to pause a rule and resume it later: a paused rule keeps all its settings and stays in the list marked as paused, but it is not evaluated and never fires until it is resumed.

## 1. Reproduce

- Affected: REQ-2.1, REQ-2.2, REQ-3.2, REQ-5.1, Rule, RuleStatus, RuleRepository, EvaluatorWorker, AlertWebServer, Handler
- Expected: A paused rule keeps all its settings, remains in the rule list marked as paused, is not evaluated against new measurements, and never fires an alert until it is resumed; after resume it is evaluated again and can fire on a new false-to-true crossing.
- Actual: The code has no paused rule status or pause/resume operation: RuleStatus only defines Active and Deleted, RuleRepository.findActive returns only Active rules, validate_rule_payload and the web handlers do not accept or persist a paused status, and the evaluator continues evaluating any Active rule, so a rule cannot be paused and will still fire alerts.
1. Start the web server and evaluator worker against a temporary SQLite database.
2. Create an active rule via POST /rules with one condition, for example metric 'Weather:Zurich:temperature', operator 'above', threshold 20, aggregation 'latest'.
3. Attempt to pause the rule via POST /rules/{ruleId}/pause or by sending PUT /rules/{ruleId} with a paused status field.
4. Read the rule list via GET /rules and inspect the rule status.
5. Insert or collect a measurement for the rule metric that crosses the threshold, then run the evaluator consumeEvents cycle.
6. Read GET /alerts and the web frontend alert history.

## 2. Failing test

- Files: tests/test_cr1_pause_resume.py
- Red confirmed: True
- Run: RED as expected: 4 new test(s) fail.
FAILED tests/test_cr1_pause_resume.py::test_pause_rule_keeps_settings_and_status
FAILED tests/test_cr1_pause_resume.py::test_paused_rule_not_evaluated_and_no_alert
FAILED tests/test_cr1_pause_resume.py::test_resume_rule_evaluates_and_fires_on_crossing
FAILED tests/test_cr1_pause_resume.py::test_resume_preserves_last_result - As...

## 3. Fix

- Added a Paused rule status with pause/resume endpoints and repository support so paused rules remain visible but are excluded from evaluation until resumed.
- Changed files: app/models.py, app/repository.py, app/service.py
- Green confirmed: True
- Run: GREEN: all 10 test files pass, coverage 86%, self-healing attempts 0.

## 4. Classify & version

- CR-1 introduces new pause/resume lifecycle functionality for rules, including new status handling and repository methods, without changing existing behavior for unpaused rules. The public API additions are backwards-compatible, so a minor version bump is appropriate.
- Public API changes: added RuleRepository.findById, added RuleRepository.findVisible, added RuleRepository.updateStatus

## 5. Align design

- Aligned: requirements, all seven diagrams (P3 refine), code, tests, CHANGELOG.md, deployment (regenerated in P6)

## Commit message

```
feat: added a Paused rule status with pause/resume endpoints and repo...

Maintenance CR-1 (additive, minor): 1.0.0 -> 1.1.0

Request: Users should be able to pause a rule and resume it later: a paused rule keeps all its settings and stays in the list marked as paused, but it is not evaluated and never fires until it is resumed.
Fix: Added a Paused rule status with pause/resume endpoints and repository support so paused rules remain visible but are excluded from evaluation until resumed.
Aligned in this commit: requirements, all seven diagrams (P3 refine), code, tests, CHANGELOG.md, deployment (regenerated in P6)
New tests: tests/test_cr1_pause_resume.py
```
