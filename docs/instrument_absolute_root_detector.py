"""STANDING DETECTOR — an instrument must resolve its root relative to __file__.

Why this exists (owner ruling, 2026-08-12), and why it is standing rather than a
one-time fix:

`agent_contract_conformance_attack.py` held `REPO = pathlib.Path("/home/shady/Vixana")`.
All work happens in git worktrees under `.claude/worktrees/`, so that instrument
read main's spec, main's registry and main's `backend/` no matter which tree it
was invoked from. It ran every line, traced perfectly, and measured a different
repository. **Step 7a does not catch this** — symbol tracing confirms execution,
not subject.

    THE INSTRUMENT'S SUBJECT IS AS MUCH A CLAIM AS ITS VERDICT.

It cost nothing that day only by luck: V-1 had not started, so both trees agreed
and the derived gap read 59 either way. Run the same instrument after an
implementation lands in a worktree and it reports the OLD number against a tree
that has already moved — failing a correct package, with the wrong conclusion.

An absolute path to DATA is authorised (the project has a hard fixture path). An
absolute path used as a REPOSITORY ROOT is the defect. Both are reported; the
classification is stated, not silently applied, because a detector that decides
for you is one whose exclusions nobody reads.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent  # the rule this detector enforces
SCAN_DIRS = ("docs", "tests")

# ⛔ THE FIRST VERSION OF THIS DETECTOR CLASSIFIED BY VARIABLE NAME — a set of
# {REPO, ROOT, BASE, ...} — which is keying behaviour on naming convention, the
# 0-NAME family, and is the exact defect this project ticketed as T-059. It also
# MISSED real defects: `_main = '/home/shady/Vixana/backend/main.py'` and three
# gate-resident tests reading source through names like `stage1_file`.
#
# Derived instead: the OTHER checkout's root is obtained from git, not guessed.
# In a worktree, --git-common-dir points at the main checkout's .git, so its
# parent is the main working tree. Any absolute constant under that root is
# addressing a different tree than the one it runs in. The venv is excluded by
# derivation, not by name: an interpreter is a TOOL, not a SUBJECT.


def _other_checkout_root() -> Path | None:
    import subprocess
    try:
        common = subprocess.run(
            ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
            cwd=REPO, capture_output=True, text=True, check=True).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    root = Path(common).parent.resolve()
    return None if root == REPO else root


OTHER = _other_checkout_root()


def _abs_string_constants(node: ast.AST) -> list[str]:
    return [n.value for n in ast.walk(node)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and n.value.startswith("/") and len(n.value) > 1]


def main() -> int:
    root_defects: list[str] = []
    data_paths: list[str] = []
    tool_paths: list[str] = []
    seen: set[tuple[str, str]] = set()
    unparsed: list[str] = []

    if OTHER is None:
        print("CONTROL FAILED: cannot derive the other checkout's root from git. Every check "
              "below would classify vacuously.")
        return 1

    for scan in SCAN_DIRS:
        base = REPO / scan
        if not base.exists():
            continue
        for path in sorted(base.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError) as exc:
                unparsed.append(f"{path.relative_to(REPO)}: {exc}")   # rule 0ao
                continue
            for node in ast.walk(tree):
                # ⛔ THIS ONLY INSPECTED ast.Assign, AND THAT MISSED THE WORST
                # INSTANCES IN THE REPOSITORY. Seven test modules carry
                #     sys.path.insert(0, str(Path("/home/shady/Vixana").resolve()))
                # which is a CALL, not an assignment, so the detector reported
                # them nowhere. Those seven put the main checkout at sys.path[0]
                # for the whole pytest session, so `pytest tests/` run from a
                # worktree imports MAIN's backend/ -- the entire gate measures
                # the wrong tree, not merely the five source-reading tests.
                # A detector scoped to one syntactic form is a detector whose
                # coverage is an accident of how the defect happens to be typed.
                if isinstance(node, ast.Assign):
                    targets = [t.id for t in node.targets if isinstance(t, ast.Name)]
                    values = _abs_string_constants(node.value)
                elif isinstance(node, ast.Call):
                    func = node.func
                    name = (f"{getattr(func.value, 'id', '?')}.{func.attr}"
                            if isinstance(func, ast.Attribute) else getattr(func, "id", "?"))
                    targets = [f"{name}()"]
                    values = [v for arg in node.args for v in _abs_string_constants(arg)]
                else:
                    continue
                for value in values:
                    site = f"{path.relative_to(REPO)}:{node.lineno}"
                    # Deduplicate by (site, value). One offending line yields a
                    # nested Assign + Path() + str() + insert(), and reporting it
                    # four times inflates the count -- 62 for what are 24 distinct
                    # sites. A count that overstates is as wrong as one that
                    # understates; both stop being derivations.
                    key = (site, value)
                    if key in seen:
                        continue
                    seen.add(key)
                    bound = ", ".join(targets) or "(unnamed)"
                    entry = f"{site}  {bound} = {value!r}"
                    # Containment is tested on the LITERAL path, not on resolve().
                    # resolve() follows symlinks, and the venv interpreter is a
                    # symlink to /usr/bin/python3.12 -- which silently carried it
                    # out of the repo and left the tool branch below UNREACHABLE.
                    # A branch that can never fire is a check that does not exist.
                    literal = Path(value)
                    inside_other = literal.is_relative_to(OTHER)
                    if not inside_other:
                        data_paths.append(entry)          # /tmp, sentinels, other homes
                    elif literal.is_relative_to(OTHER / "backend" / ".venv312"):
                        tool_paths.append(entry)          # interpreter: a TOOL, not a subject
                    elif literal.is_relative_to(OTHER / "test"):
                        # The standing brief fixes the dataset at an absolute path
                        # under the main checkout. Shared fixture data is the same
                        # bytes for every worktree by design -- authorised, and
                        # recorded here as an authorisation rather than an exception.
                        tool_paths.append(entry)
                    else:
                        root_defects.append(entry)

    print("=" * 78)
    print("INSTRUMENT ROOT ADDRESSING DETECTOR")
    print(f"scanning: {', '.join(SCAN_DIRS)}   under: {REPO}")
    print("=" * 78)

    if unparsed:
        print(f"\n!! {len(unparsed)} file(s) did not parse — reported, not skipped:")
        for item in unparsed:
            print(f"   {item}")

    print(f"\nthis tree : {REPO}")
    print(f"other tree: {OTHER}  (derived from git --git-common-dir, not guessed)")

    print(f"\n--- ADDRESSING A DIFFERENT CHECKOUT (defect): {len(root_defects)}")
    for item in root_defects:
        print(f"    {item}")
    if not root_defects:
        print("    (none) — every instrument addresses the tree it runs in")

    print(f"\n--- interpreter/venv paths (tool, not subject — allowed): {len(tool_paths)}")
    for item in tool_paths:
        print(f"    {item}")

    print(f"\n--- absolute paths outside the repository ({len(data_paths)}) — /tmp, fixtures, "
          f"sentinels; reported for classification, not flagged")
    for item in data_paths:
        print(f"    {item}")

    if root_defects:
        print("\nFAIL: an instrument bound to an absolute repository root measures the tree it "
              "names, not the tree it runs in.")
        return 1
    print("\nPASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
