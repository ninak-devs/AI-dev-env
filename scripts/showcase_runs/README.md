# Showcase runs

`drive_showcase.py` ran showcases 1, 2 and 3 on 2026-12-12 from P1 to P7 plus
one change request each, one review decision at a time. Every decision and the
agent's report after it are in each showcase's `review_log/` (`prompt.txt`,
`cmd_NNN.json`, `out_NNN.txt`).

```
python scripts/showcase_runs/drive_showcase.py <run dir> <project name>
```

The run starts at P1 from `<run dir>/prompt.txt`, writes the agent's report
after every step to `out_NNN.txt` and waits for the next decision in
`cmd_NNN.json` (a `ReviewDecision` as JSON, or `{"quit": true}`). Docker and the
compose check are on; approvals export to `showcases/<project name>/`. A failure
is never approved automatically.

The scripts of the first runs (2026-12-04 to 2026-12-05) are in the git history
before commit `1f433d5`.
