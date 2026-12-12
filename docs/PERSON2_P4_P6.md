# P4–P6 review and verification

| Course requirement | Implementation | Evidence and limits |
| --- | --- | --- |
| P4 derives code from an approved design | The agent requires approved requirements and UML. It parses the class diagram and supplies the state, sequence and deployment diagrams. AST checks cover syntax and modelled class, attribute, method and enum member names. | The checks do not establish semantic equivalence, type correctness or the sequence diagram's call order. The developer reviews the result before testing. |
| P5 derives and runs specification tests, explains failures and supports reruns | Test generation uses acceptance criteria and, in Streamlit, activity and sequence scenarios. An explicit action runs the reviewed suite in Docker and reports line and branch coverage together, pytest diagnostics and up to two repair attempts. Each repair keeps the same tests, and structurally invalid repairs are rejected. Code changes require a new review. | The integration fixture flips a task's completion flag, checks that the suite fails, and feeds the repaired code into P6. Overall scenario coverage and the quality of generated assertions still require review. |
| P6 prepares a working deployment | The deployment diagram helps generate a draft Dockerfile, Compose file, shell scripts and environment template. After separate approval, Docker builds a fixed recipe, starts the foreground app, checks Docker health, and removes the container and image. A successful check enables download of the matching build context. | Automated verification covers a single standard-library Python service and its internal health probe. Third-party dependencies, external reachability, persistent volumes and multi-service Compose deployments need a separately reviewed setup. |

## Streamlit with the configured LLM

From the repository root, use the project virtual environment with the dependencies from `requirements.txt`. The shared client reads the local OpenRouter configuration described in the [README](../README.md#api-key). Configure any missing settings privately. Keep credentials out of prompts, exports and screenshots. Start Docker Desktop in Linux-container mode and put Docker on `PATH`. If the P5 sandbox image is missing, build it from the repository's trusted recipe after approving Docker execution.

```powershell
docker build --tag ai-dev-env-sandbox:1.0 docker/sandbox
.\.venv\Scripts\python.exe -m streamlit run src/ui/app.py
```

Open the local URL printed by Streamlit. To make fresh calls to the configured model, turn off **Use LLM Cache (.llm_cache/)** in the sidebar before generation. Fresh calls use the group's OpenRouter budget. Open **P4-P6 Code (Person 2)** after reviewing the upstream artefacts.

1. Load a showcase or finish P1–P3. Review the requirements and diagrams, then choose **Approve design for code generation** in P4–P6.
2. Generate code, examine the files and validation results, and choose **Approve generated code**.
3. Generate and review tests. Choose **Approve and run tests in Docker** to give permission for that run and its bounded self-healing retries. Review and approve any repaired source before proceeding.
4. Generate deployment artefacts and review the scripts. After a passing P5 run, choose **Approve and verify deployment in Docker**. Read the build, startup, health and cleanup log. Use **Download verified Docker bundle** to obtain the checked source, scripts and fixed Dockerfile. **Export P4-P6 artefacts** writes the phase outputs, including the separate generated Dockerfile and Compose drafts.

Changing the requirements or design resets the right-wing approvals and artefacts. Running or regenerating tests invalidates the prior deployment.

## Showcase preparation

| Showcase | Starting point | Evidence to collect |
| --- | --- | --- |
| Small task tracker | Load `01_small_task_tracker` in the sidebar. Streamlit prefers its refined design. Run the steps above for live model outputs, and run the Docker fixture below to reproduce the intentional fault and repair. | Verify task completion and its negative case, collect the failing and passing fixture results, and record a maintenance request such as adding a due-date filter. The deterministic fixture and the Streamlit generation run are separate pieces of evidence. |
| Medium room booking | Load `02_medium_booking`. Review and refine the existing design in P3 before starting P4. If the design requires a third-party framework, agree on a compatible standard-library variant or record the existing P6 dependency limit. | Exercise overlapping reservations, cancellation and persistence. SQLite in `/tmp` can demonstrate persistence across requests during verification. Persistence across container restarts needs a separate reviewed deployment. Try a maintenance request such as a minimum cancellation notice. |
| Larger incident and escalation service | Start a fresh Streamlit session. Specify incident intake, role restrictions, escalation deadlines and an audit trail. Use a standard-library local service, repository and scheduling module for the verified baseline. Track separate workers or an external notification adapter as an extension that stresses P6. | Review how timeout, retry and duplicate-notification rules appear in the UML and tests. Demonstrate a change such as an escalation override with an audit entry. Record which deployment topology was actually verified and where the extension exceeds the current verifier. |

Save each showcase's requirements, UML, P4–P6 exports, test and health results, and before/after evidence for the maintenance change. The current UI exports a fresh project under `showcases/my_new_project/`. Archive or rename that output to a unique showcase directory before exporting the next fresh project. Coordinate maintenance execution and drift evidence with Person 3. The existing booking project and the proposed incident service are preparation paths. The verification below covers the small fixture.

## Docker verification

Use a local Linux Docker engine or Docker Desktop in Linux-container mode. Put the Docker CLI on `PATH`. The live fixture uses deterministic response stubs and deliberately failing source, so it needs no OpenRouter call. Run these commands only when approving Docker execution.

```powershell
docker build --tag ai-dev-env-sandbox:1.0 docker/sandbox
$env:P4_P6_APPROVE_DOCKER = "1"
try {
    .\.venv\Scripts\python.exe -m pytest -q -rP tests/test_p4_p6_integration.py -k live-docker
} finally {
    Remove-Item Env:P4_P6_APPROVE_DOCKER
}
```

The P5 image remains available for later tests. P6 removes the per-run container and tagged image and reports cleanup errors by resource name. Docker may retain the base image and build cache.

## Verification results — 1 December 2026

Docker Desktop engine **28.5.1** ran the task-tracker smoke fixture with deterministic LLM responses. P4 produced the fixture from approved UML. Real pytest inside the P5 sandbox failed `test_task_lifecycle` because marking a task complete left its flag false. The repair changed the flag assignment and kept the test file identical. The second Docker-backed pytest run passed with **57% combined line and branch coverage** for the fixture. P6 then built the fixed Docker recipe, started the repaired app, passed the internal TCP health probe and produced the matching verification bundle.

The full suite passed **88 tests with the live Docker fixture enabled**. Streamlit approval gates were verified using Streamlit AppTest with stub agent calls. Other Docker regression cases simulate the CLI, including build failure, unhealthy state, timeout and cleanup failure. No live OpenRouter call was needed.

The Docker engine reported **zero** remaining `p5-sandbox-*` or `p6-verify-*` containers, **zero** `p6-verify-*` tags and **zero** images with the P6 verification label, including untagged images. The existing reusable P5 sandbox image was retained.

## Remaining course evidence

- **C6 — showcase and scalability.** The verified fixture covers P4–P6 for a small task tracker. The course still calls for three increasingly complex end-to-end showcases, each with a maintenance change. This result does not verify the medium and large projects or the full maintenance workflow.
- **C7 — artefact quality.** The fail–repair–pass fixture and real deployment provide runtime evidence for one scenario. Evaluation of live model outputs, broader test coverage and review of generated Dockerfile and Compose drafts remain open.

The fixed recipe copies the validated source and scripts. It has no build-time application commands or dependency installation. At runtime the app and health script run as UID/GID 10001 with a read-only root, a small writable `/tmp`, no Linux capabilities or network, and CPU, process and memory limits. The health probe can use the container's loopback interface. The probe is generated and should be reviewed for a meaningful check. An interactive CLI needs a foreground, non-interactive mode compatible with this verification path.

The generated Dockerfile and Compose file are export drafts. Their static checks are advisory and do not validate all Dockerfile/YAML semantics or Compose settings. Review the generated deployment configuration separately before using it. The verified ZIP contains the exact source, launch script, probe and fixed Dockerfile staged by the verifier. It contains no Compose file or host configuration. Docker isolation and secret-pattern checks reduce exposure, and generated source and scripts still need human review.

## Offline regression coverage

Run `python -m pytest -q` without the Docker opt-in. The suite exercises the whole P4–P6 handoff with simulated Docker responses, plus approval gates in Streamlit, malformed build contexts, sandbox settings, failed starts and health checks, timeout cleanup, and bundle verification.

## Handover checklist

- [ ] Install the environment, confirm the local OpenRouter settings privately, and build or locate the P5 sandbox image.
- [ ] Run the offline suite and the explicitly approved Docker fixture. Keep the output showing the fail–repair–pass sequence, health result and cleanup.
- [ ] Walk through the real-LLM Streamlit flow and retain the reviewed artefacts and logs. Inspect exports for credentials before sharing them.
- [ ] Complete the medium and large showcases, then record each maintenance change and compare outcomes across all three projects.
