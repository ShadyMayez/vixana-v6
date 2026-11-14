"""Hash manifest of the final-evaluation worktree (reviewer item 2): every *.py under backend/ and tools/, plus
docs/research/*freeze*.json and final_eval_options.json. `snap NAME` writes manifests/NAME.json; `diff A B`
prints added/removed/changed paths and exits 1 on any difference."""
import hashlib, json, sys
from pathlib import Path
R = Path("/home/shady/Vixana-V6-automl/.claude/worktrees/vixana-v6-ml-handoff-8698ec")
M = Path("/home/shady/vixana-engine-work/manifests")

def snap():
    files = [p for d in ("backend", "tools") for p in (R / d).rglob("*.py") if "__pycache__" not in p.parts]
    files += list((R / "docs/research").glob("*freeze*.json")) + [R / "docs/research/final_eval_options.json"]
    return {str(p.relative_to(R)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}

if sys.argv[1] == "snap":
    m = snap(); (M / f"{sys.argv[2]}.json").write_text(json.dumps(m, indent=0, sort_keys=True))
    print(sys.argv[2], len(m), "files, digest", hashlib.sha256(json.dumps(m, sort_keys=True).encode()).hexdigest()[:16])
else:
    a, b = (json.loads((M / f"{n}.json").read_text()) for n in sys.argv[2:4])
    diff = sorted({k for k in a.keys() | b.keys() if a.get(k) != b.get(k)})
    print("no change" if not diff else "CHANGED: " + " ".join(diff)); sys.exit(1 if diff else 0)
