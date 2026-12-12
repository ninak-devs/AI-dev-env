# How to run this deployment

The files here are the deployment artefacts generated in P6. The Dockerfile
expects one build context with the generated code (`../p4_code/`) and these
files side by side, so put them together first. From the repository root:

```bash
# writes C:/Users/ninak/AI-dev-env/showcases/01_small_task_tracker_v2/dist/
python scripts/package_deployment.py C:/Users/ninak/AI-dev-env/showcases/01_small_task_tracker_v2
cd C:/Users/ninak/AI-dev-env/showcases/01_small_task_tracker_v2/dist
docker compose up -d --build
```

`python scripts/package_deployment.py C:/Users/ninak/AI-dev-env/showcases/01_small_task_tracker_v2 --check` builds the bundle,
starts it with docker compose, waits until every service is running (and
healthy, where a health check is defined) and removes it again.

The P6 verification in the environment checks `run.sh` and `healthcheck.sh`
in a locked-down image with a Dockerfile of its own (no network, read-only,
writable state only in `/tmp`). It builds this Dockerfile and starts this
compose file only with the opt-in compose check; `--check` always does.
