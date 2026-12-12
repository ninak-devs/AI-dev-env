# Restore a showcase between demo runs.
#
#   powershell -ExecutionPolicy Bypass -File scripts\demo_reset.ps1
#       showcase 1 back to its committed state (after the demo)
#   powershell -ExecutionPolicy Bypass -File scripts\demo_reset.ps1 -Before
#       showcase 1 rewound to just before its committed maintenance change,
#       so the live demo can replay that change (red -> green) (before the demo)
#   ... demo_reset.ps1 02_medium_booking [-Before]
#
# Only the chosen showcase folder is touched. Files generated during the demo
# (untracked) are listed and then deleted. Nothing is committed, and
# .llm_cache/ is NOT cleared, so a rehearsed demo stays free and fast.
# A rewind only changes the working tree: run this script without -Before
# afterwards, and never commit while the showcase is rewound.

param(
    [string]$Showcase = "01_small_task_tracker",
    [switch]$Before
)

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

$path = "showcases/$Showcase"
if (-not (Test-Path $path)) { throw "No such showcase: $path" }

# 1. Back to the committed state (also undoes an earlier rewind).
git restore --source=HEAD --staged --worktree -- $path
$untracked = git clean -nd -- $path
if ($untracked) {
    Write-Host "Removing files generated during the demo:"
    $untracked | ForEach-Object { Write-Host "  $_" }
    git clean -fd -- $path | Out-Null
}

if ($Before) {
    # The showcases were run again on 2026-12-12 and committed only after their
    # change requests, so there is no earlier state of them to rewind to. The
    # presentation demo used the first runs (git history before 1f433d5).
    throw "-Before is not available for the current showcases: they were committed after their change request. Start the drift check (P7) and run a new change request instead."
    # 2. The commit that added this showcase's maintenance history.
    $marker = "$path/p7_maintenance/maintenance.json"
    $added = git log --diff-filter=A --format=%h -1 -- $marker
    if (-not $added) { throw "$Showcase has no committed maintenance change to rewind." }
    # Worktree only (no-overlay): files that did not exist yet are removed.
    git restore --source="$added^" --worktree -- $path
    Write-Host "$path rewound to the state before $added (its maintenance change)."
    Write-Host "Run the demo, then: scripts\demo_reset.ps1 $Showcase"
} else {
    Write-Host "$path restored to the committed state."
}

# Pre-flight for the next run.
docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Warning "Docker is not running. Start Docker Desktop before the demo." }
docker image inspect ai-dev-env-sandbox:1.0 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Warning "Sandbox image missing: docker build --tag ai-dev-env-sandbox:1.0 docker/sandbox" }
