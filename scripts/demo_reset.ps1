# Restore a showcase to its committed state between demo runs.
#
# The P7 demo edits code by hand and the maintenance cycle writes new
# artefacts, so run this before each rehearsal and between demo parts:
#
#   powershell -ExecutionPolicy Bypass -File scripts\demo_reset.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\demo_reset.ps1 02_medium_booking
#
# Only the chosen showcase folder is touched. Untracked files in it (generated
# during the demo) are listed and then deleted. .llm_cache/ is NOT cleared, so
# a rehearsed demo stays free and fast.

param([string]$Showcase = "01_small_task_tracker")

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$path = "showcases/$Showcase"
if (-not (Test-Path $path)) { throw "No such showcase: $path" }

git restore --source=HEAD --staged --worktree -- $path
$untracked = git clean -nd -- $path
if ($untracked) {
    Write-Host "Removing files generated during the demo:"
    $untracked | ForEach-Object { Write-Host "  $_" }
    git clean -fd -- $path | Out-Null
}
Write-Host "$path restored to the committed state."

# Pre-flight for the next run.
docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Warning "Docker is not running. Start Docker Desktop before the demo." }
docker image inspect ai-dev-env-sandbox:1.0 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Warning "Sandbox image missing: docker build --tag ai-dev-env-sandbox:1.0 docker/sandbox" }
