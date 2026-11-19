"""Quick inspection helper for a generated design (development only)."""

import json
import sys
from pathlib import Path

base = Path(sys.argv[1] if len(sys.argv) > 1 else "showcases/01_small_task_tracker")
md = (base / "docs" / "design.md").read_text(encoding="utf-8")
print("design.md chars:", len(md))
print("mermaid blocks:", md.count("```mermaid"))
print("missing markers:", md.count("_(diagram missing)_"))
print("sections:")
for line in md.splitlines():
    if line.startswith("#"):
        print("  ", line)

design = json.loads((base / "p2_design" / "design.json").read_text(encoding="utf-8"))
print("\ndiagram sizes:")
for key, value in design.items():
    if key.endswith("_diagram"):
        print(f"   {key:<26} {len(value or '')} chars")
