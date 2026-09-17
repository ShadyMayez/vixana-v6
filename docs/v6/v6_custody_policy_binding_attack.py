#!/usr/bin/env python3
"""V-6 CUSTODY — does the artifact's policy commitment BIND anything? COMMITTED RED.

⛔ THIS IS NOT A MEMBERSHIP CHECK. `row_content_bindings` was reproduced 1820/1820
and 5916/5916 at `3a75f91`, so the DELIVERED ROWS are correct and that proposition
is not reopened here. What is tested is a different and untested one:

    THE ARTIFACT DECLARES A SPLIT POLICY. Does anything make that declaration
    binding, or is it prose sitting next to a digest that never saw it?

`split_policy._policy_digest` hashes a payload containing `policy`, `task_type`,
`target_col`, `row_id_col`, `group_key`, `time_key`, `time_direction`, both
ratios and the seed. V6-CLS and V6-REG differ in AT LEAST policy, task_type and
target_col. Therefore their policy digests CANNOT legitimately be equal.

    Both shipped artifacts carry the SAME split_policy_digest.

Each artifact also asserts:

    "authority": "produced by the deterministic custody path
                  (split_policy.generate_split); NOT by any run or agent"

That claim is falsified by the artifact's own field. `generate_split` computes the
digest from the resolved policy; a value that is constant across two different
policies did not come from it.

⛔ DO NOT "FIX" THIS BY SEARCHING FOR PARAMETERS THAT REPRODUCE THE STORED VALUE.
An encoding adjusted until it matches is fitted to the answer, not verified
against it. The repair is to regenerate custody through the deterministic path
with the generator committed, which is a governance act, not an edit.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v6/v6_custody_policy_binding_attack.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))

CUSTODY = {
    "v6_cls": REPO / "docs/v6/custody/v6_cls_search_membership.json",
    "v6_reg": REPO / "docs/v6/custody/v6_reg_search_membership.json",
}

ok: list[str] = []
bad: list[str] = []
ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

ARTIFACTS = {}
for study, path in CUSTODY.items():
    try:
        ARTIFACTS[study] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        F("X-0 CONTROL", f"{study} custody artifact unreadable: {type(exc).__name__}")

try:
    from backend.brain.v5.split_policy import SplitPolicy, _policy_digest
except Exception as exc:  # noqa: BLE001
    SplitPolicy = _policy_digest = None
    _err = f"{type(exc).__name__}: {exc}"

# ── X-0 CONTROL — both artifacts load and declare a policy ────────────────
if len(ARTIFACTS) != 2:
    F("X-0 CONTROL", f"only {len(ARTIFACTS)}/2 custody artifacts loaded")
elif _policy_digest is None:
    F("X-0 CONTROL", f"split_policy digest function unavailable ({_err})")
else:
    declared = {s: a.get("split_policy") for s, a in ARTIFACTS.items()}
    if not all(declared.values()):
        F("X-0 CONTROL", f"an artifact declares no split_policy: {declared}")
    else:
        P(f"X-0 CONTROL both artifacts load and declare a policy: {declared}")

# ── X-A — the two studies must not share a policy digest ─────────────────
#
# This is the decisive check and it needs NO knowledge of the ratios, the seed or
# the time direction. Three payload fields are known to differ between the two
# studies from the artifacts themselves. A hash whose input differs cannot match.
if len(ARTIFACTS) != 2:
    NI("X-A NOT EXERCISED", "both artifacts required")
else:
    cls, reg = ARTIFACTS["v6_cls"], ARTIFACTS["v6_reg"]
    differing = [key for key in ("split_policy", "task_type")
                 if cls.get(key) != reg.get(key)]
    same_digest = cls.get("split_policy_digest") == reg.get("split_policy_digest")
    if not differing:
        F("X-A PRECONDITION LOST",
          "the two studies no longer differ in policy or task_type; this check assumed they do "
          "and must be re-derived rather than trusted")
    elif same_digest:
        F("X-A POLICY DIGEST DOES NOT BIND THE POLICY",
          f"both studies carry split_policy_digest={cls.get('split_policy_digest')!r} while "
          f"differing in {differing}. _policy_digest hashes those fields, so equal digests are "
          f"impossible from that function. The declared policy is therefore UNBACKED: it could be "
          f"changed and this commitment would not move.")
    else:
        P("X-A the two studies carry distinct policy digests, as differing inputs require")

# ── X-B — each artifact's digest reproduces EXACTLY from committed parameters ──
#
# ⛔ REPRODUCTION, NOT SEARCH. An earlier version brute-forced a grid of guessed
# parameters and reported "not reproducible" when the grid simply did not contain
# the real values -- an instrument measuring its own coverage. Now that the
# generator is committed (X-D), the digest is recomputed from ITS declared
# parameters and must match exactly.
#
# ⛔ HONEST LIMIT: this proves the artifact is CONSISTENT with the committed
# generator, not that the generator's parameters are the right ones. The
# generator quotes them from the pre-commitment and says so per field; that
# document, not this check, is the authority for whether they are correct.
if len(ARTIFACTS) != 2 or _policy_digest is None:
    NI("X-B NOT EXERCISED", "artifacts or digest function unavailable")
else:
    issues = []
    try:
        from importlib import util as _import_util

        _spec = _import_util.spec_from_file_location(
            "v6_custody_generate", REPO / "docs/v6/v6_custody_generate.py")
        GEN = _import_util.module_from_spec(_spec)
        _spec.loader.exec_module(GEN)
    except Exception as exc:  # noqa: BLE001
        GEN = None
        issues.append(f"committed generator not importable: {type(exc).__name__}: {exc}")
    if GEN is not None:
        import inspect as _inspect

        defaults = _inspect.signature(
            __import__("backend.brain.v5.split_policy", fromlist=["generate_split"]).generate_split
        ).parameters
        for study, artifact in ARTIFACTS.items():
            spec = GEN.STUDIES.get(study)
            if spec is None:
                issues.append(f"{study} has no entry in the committed generator")
                continue
            recomputed = _policy_digest(
                policy=SplitPolicy(spec["policy"]),
                task_type=spec["task_type"],
                target_col=spec["target_col"],
                row_id_col="_row_id",
                group_key=spec["group_key"],
                time_key=spec["time_key"],
                time_direction=GEN.TIME_DIRECTION,
                search_ratio=defaults["search_ratio"].default,
                confirmation_ratio=defaults["confirmation_ratio"].default,
                seed=GEN.SEED,
            )
            if recomputed != artifact.get("split_policy_digest"):
                issues.append(f"{study}: artifact carries "
                              f"{str(artifact.get('split_policy_digest'))[:16]}... but the committed "
                              f"generator's parameters yield {recomputed[:16]}...")
    if issues:
        F("X-B DIGEST DOES NOT REPRODUCE FROM COMMITTED PARAMETERS", " | ".join(issues))
    else:
        P("X-B both policy digests reproduce exactly from the committed generator's parameters")

# ── X-C — the artifact's own authority claim ─────────────────────────────
if len(ARTIFACTS) != 2:
    NI("X-C NOT EXERCISED", "both artifacts required")
else:
    claims = {s: str(a.get("authority", "")) for s, a in ARTIFACTS.items()}
    asserts_generate = [s for s, c in claims.items() if "generate_split" in c]
    digests_equal = (ARTIFACTS["v6_cls"].get("split_policy_digest")
                     == ARTIFACTS["v6_reg"].get("split_policy_digest"))
    if asserts_generate and digests_equal:
        F("X-C AUTHORITY CLAIM FALSIFIED BY ITS OWN FIELD",
          f"{asserts_generate} assert production by split_policy.generate_split, which derives the "
          f"policy digest from the resolved policy. A digest constant across two different policies "
          f"did not come from that path. ⛔ The prose claim is not the evidence; the field is.")
    elif not asserts_generate:
        F("X-C NO AUTHORITY CLAIM", f"neither artifact names its producing path: {claims}")
    else:
        P("X-C the authority claim is consistent with the artifact's own policy digest")

# ── X-D — the generator is committed and the artifact is reproducible ────
#
# An immutable artifact whose producer is absent from the repository cannot be
# regenerated, audited, or repaired without guessing. That is a reproducibility
# gap in the authority layer, not a convenience issue.
_GENERATOR_HINTS = ("build_search_membership_artifact",)
producers = []
for path in (REPO / "docs/v6").rglob("*.py"):
    text = path.read_text(encoding="utf-8", errors="ignore")
    if any(hint in text for hint in _GENERATOR_HINTS) and "attack" not in path.name:
        producers.append(str(path.relative_to(REPO)))
for path in (REPO / "backend").rglob("*.py"):
    text = path.read_text(encoding="utf-8", errors="ignore")
    if any(hint in text for hint in _GENERATOR_HINTS) and path.name != "split_policy.py":
        producers.append(str(path.relative_to(REPO)))
if not producers:
    F("X-D CUSTODY GENERATOR NOT COMMITTED",
      "no committed caller of build_search_membership_artifact produces these artifacts. They are "
      "marked immutable=true and are the authority for every downstream partition decision, yet "
      "nothing in the repository can regenerate or audit them.")
else:
    P(f"X-D the custody generator is committed: {producers}")

# ── X-E — the artifact SHAPE matches what the named producer emits ────────
#
# ⛔ INDEPENDENT OF THE DIGEST ARGUMENT. X-A..X-C reason about one field. This
# reasons about the artifact's STRUCTURE against the source of the function it
# names as its producer. A receipt that carries keys its stated producer never
# emits was not produced by it, whatever any field says.
#
# This is deliberately NOT a name check: nothing here trusts the `authority`
# string. It compares emitted key sets and literal payload text extracted from
# the producer's own source.
import inspect
import re

try:
    from backend.brain.v5 import split_policy as _SP

    _SRC = inspect.getsource(_SP.build_search_membership_artifact)
except Exception as exc:  # noqa: BLE001
    _SRC = ""
    _src_err = f"{type(exc).__name__}: {exc}"

if not _SRC or len(ARTIFACTS) != 2:
    NI("X-E NOT EXERCISED", "producer source or artifacts unavailable")
else:
    emitted = set(re.findall(r'^\s{8}"(\w+)":', _SRC, re.M))
    issues = []
    for study, artifact in ARTIFACTS.items():
        extra = sorted(set(artifact) - emitted)
        if extra:
            issues.append(f"{study} carries top-level key(s) {extra} that "
                          f"build_search_membership_artifact never emits")
        for field in ("authority", "prohibited_content"):
            match = re.search(rf'"{field}": \(\s*\n((?:\s*".*"\s*\n)+)\s*\)', _SRC)
            literal = ("".join(re.findall(r'"(.*?)"\s*$', match.group(1), re.M))
                       if match else None)
            if literal is None:
                issues.append(f"could not extract the producer's {field} literal")
            elif literal != artifact.get(field):
                issues.append(f"{study} {field} text differs from the producer's literal")
    if issues:
        F("X-E ARTIFACT SHAPE DOES NOT MATCH ITS NAMED PRODUCER",
          " | ".join(issues) + ". These receipts were NOT produced by the function they name. "
          "Combined with X-A, the artifacts are hand-authored records asserting deterministic "
          "provenance they do not have.")
    else:
        P("X-E artifact structure and payload text match the named producer exactly")

print("=" * 78)
print("V-6 CUSTODY — does the policy commitment bind anything?")
print("  ⛔ membership is NOT reopened here; only the POLICY commitment is tested")
print("=" * 78)
for line in ok:
    print(f"  [passed] {line}")
for line in bad:
    print(f"  [FAILED] {line}")
for line in ni:
    print(f"  [  NI  ] {line}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, "
      f"{len(ni)} NOT_EXERCISED")
print("  NOT_EXERCISED counts as failure.")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
