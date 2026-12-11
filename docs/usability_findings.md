# Usability test of the Streamlit UI (2026-12-11)

Manual test of the pipeline UI on `main` (after commit f882453) by Person 3, with
Claude Code reading the code alongside. Browser: Safari on macOS. Path tested:
showcase 1 via *Generate code from design* through P4, P5 (Docker), P6
(Docker), P7 drift check and repair, then the *Changes* and *Traceability*
tabs. A free-text project ("Build from an idea") and showcase 3 at P4 were
tried as well.

Result: showcase 1 runs through P4 to P7 in the UI. Two bugs were fixed during
the test (B1, U17). The other findings are listed below as known issues.

Severity: **high** = can stop a user or hide a wrong result; **medium** =
confusing, the user gets through with effort; **low** = cosmetic.

## Fixed during the test

| # | Finding | Fix |
|---|---|---|
| B1 | P5 self-healing: DeepSeek returned only the changed file instead of the full source set. The agent replaced all code with that file, the UML check reported six of seven classes as missing and rejected a valid repair. | Returned files are merged into the existing ones; regression test `test_partial_healing_keeps_untouched_files_and_passes_uml_check` (commit f80b4ac). |
| U17 | Code and test file lists showed `app/__init__.py` as a bold "init.py": Streamlit reads expander labels as Markdown. | File names are shown as code (commit 0da3f0e). |
| U8 (partly) | A stuck run showed only "The pipeline is not waiting for a review". | The message now says what probably happened and how to start again; *Start a new pipeline run* is highlighted (commit 0da3f0e). |
| – | Empty P1 tab and empty chat gave no hint what to do. | Hints and a chat placeholder added (commit 0da3f0e). |

## Open: high

| # | Where | Problem |
|---|---|---|
| U8, U9 | Any agent step | The whole app is blocked for minutes behind "this can take a minute". A click during that time (tab, sidebar) interrupts the step: no agent report appears, the app does not switch tabs, and the run is stuck. |
| U2 | Sidebar, "Reuse saved AI responses" | Clicking the `?` toggles the checkbox (Streamlit puts the help icon inside the label). Turning the cache off unnoticed makes live, paid model calls. The same happens with the Docker checkboxes. |
| U6 | Start, "Project name" | Runs are exported to `showcases/<name>/`. A name such as `01_small_task_tracker` would overwrite a submitted showcase; only *Generate code from design* creates a new folder. |
| U14 | Review after a failed step | Dead end: *Approve* and *Edit manually* are disabled, *Retry* fails the same way when the cause is the token limit. The only way out, *Start a new pipeline run*, is further down and not pointed to. |
| U33 | P7 drift view | In Safari the drift tables (`st.dataframe`) did not load ("TypeError: Importing a module script failed"); the differences were visible only in the chat. `st.table` would avoid the lazily loaded component. |

## Open: medium

| # | Where | Problem |
|---|---|---|
| U1 | App start | During a slow start the page stays white without any loading indicator, because the running figure is hidden on purpose (commit ea7ea69). |
| U3 | Start, Docker checkbox | On by default, even when the Docker engine is not running. The app checks only that the `docker` CLI exists; the failure shows minutes later in P5. |
| U4 | Browser reload | A reload drops the run (in-memory checkpointer) and resets all settings. |
| U7 | Spinner | Does not say which agent or step is running; no way to cancel. |
| U10, U19 | Error messages | Token-limit errors are shown raw (`Unterminated string … finish_reason=length`, a full `CompletionUsage` dump). Two different cases look the same: reasoning ran out (a retry usually helps) and the project is too big for one answer (a retry does not help). |
| U11, U25 | Review hints | Hints name internal actions ('refine', 'bugfix') while the buttons say *Retry*, *Request change*, *Send failures to P4 (bugfix)*. |
| U12 | Start, *Generate code from design* | Enabled for showcase 3, whose code does not fit the default 32k output tokens. P4 fails twice with truncated JSON. |
| U21 | P5 test generation | "Tests not executed: … pass allow_execution=True" is developer language and looks like an error, although the run is the next step. |
| U23, U24 | P5 review with red tests | "The test run did not pass." gives no count or names, and the highlighted primary button is *Accept test result*, not the bugfix. |
| U26, U27 | P5 failure list and healing log | Failure text is cut ("app.models.St…"); "repair rejected. Class 'Task' … missing" read as broken code (cause was B1). |
| U28 | Export | UI runs land in `showcases/` next to the submitted showcases: they appear in the sidebar picker and make `test_committed_showcase_deployments_pass_validation` fail. |
| U29, U39 | Chat and progress | An approval forced past a red test is recorded as a plain "Approve …" / "approved". |
| U35 | P7 buttons | "Update diagram fro…" and "Update code from di…" are cut off, the two directions are hard to tell apart. |
| U37 | Diagram view | Fixed height of 420 px cuts off larger class diagrams. |
| U40 | Chat | Does not scroll to the newest message. |
| U44 | Traceability | The name-based matching finds only part of the design for a requirement (UR-1: `create`, `delete`, not `markDone`, `edit`). The "heuristic" note is easy to miss, so gaps look like missing features. |

## Open: low

| # | Where | Problem |
|---|---|---|
| U5 | Start, idea text | Any text starts a paid run, also "ui project". |
| U13, U34 | Diagram picker | After switching, the previous diagram (or an empty box) shows for a few seconds. |
| U15, U22 | Chat | Long error messages need their own scroll bar inside the chat box. |
| U16 | Chat | "Start from showcase … at P4. Save as …_p4_<id>" is system language. |
| U18 | Code view | Empty files (`requirements.txt` with no dependencies) show an empty box without explanation. |
| U20 | Start | The Docker checkbox returns to its default after *Start a new pipeline run*. |
| U30 | Code view | Long lines are cut, no line wrapping. |
| U31 | P6 verification | Hint says "Approve to finish the pipeline", the button continues to the P7 drift check. |
| U32 | P7 chat | "Info only: 7 implementation detail(s)" is glued to the last list item. |
| U36 | P7 | Checkbox says "Approve despite failure" for drift. |
| U38 | Diagram | Hover shows the component name "streamlit_mermaid.streamlit_mermaid". |
| U41 | *Changes* | Shown in every tab even when there is only one version. |
| U42, U43 | *Changes* | Header says "for review" after the run finished; the unified diff headers (`@@ -35,4 +35,6 @@`) need explaining. |
| U45 | Traceability | Requirement title is cut although the full text follows. |

## Not UI issues, but observed during the test

- **Slow start and test runs**: the project folder was synced by iCloud Drive;
  every file access was slow (app start several minutes, the test suite once
  over ten minutes, once 8 seconds). Keep the repository outside synced folders.
- **Start command**: `streamlit run src/ui/app.py` fails with
  `No module named 'src'`; use `python -m streamlit run src/ui/app.py` as in
  the README.
- **Model behaviour**: see the entry of 2026-12-11 in [ai_log.md](ai_log.md).
