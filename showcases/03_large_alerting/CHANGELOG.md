# Changelog

## [1.1.0] - 2026-12-12

### Additive (CR-1)
- Added a Paused rule status with pause/resume endpoints and repository support so paused rules remain visible but are excluded from evaluation until resumed.
- Public API: added RuleRepository.findById, added RuleRepository.findVisible, added RuleRepository.updateStatus
- Tests: tests/test_cr1_pause_resume.py

