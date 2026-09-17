#!/usr/bin/env python3
"""V-5 ATTESTATION ATTACK — committed RED, before implementation.

The V-5 end-to-end run COMPLETED with all 15 tools, RMSE/MINIMIZE, 8/8 seeded
rejections, zero protected reads and offline verification — and still failed two
attestations. Both are GENERALITY defects of one shape: the connected run has
V-4-specific attestation paths that do not fire for a different study.

  1. `limitations` omitted the 680 excluded rows — 52% of the study. The custody
     artifact counts and digest-binds them; the bundle does not carry them. A
     development bundle that omits half its study from its limitations
     misrepresents its own scope.
  2. `search_rows_seen` was None. C7-X still proves custody via the membership
     artifact, but the run's own attestation of what it read is absent — exactly
     the observability C-7 was invalidated for lacking.

⛔ BOTH CHECKS ARE GENERIC. They must hold for ANY study, derived from the
custody artifact, never duplicated from the manifest and never satisfied by a
fixture-specific code path.

Pre-fix evidence preserved at docs/v5/fixtures/v5_bundle_prefix_evidence.json.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/v5/v5_attestation_attack.py
"""
from __future__ import annotations
import importlib, json, sys, copy
from pathlib import Path
REPO = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO))
ok: list[str] = []; bad: list[str] = []; ni: list[str] = []
def P(x): ok.append(x)
def F(x, d): bad.append(f"{x}: {d}")
def NI(x, d): ni.append(f"{x}: {d}")

RUN = importlib.import_module("backend.brain.v5.v4_run")
GW = importlib.import_module("backend.brain.v5.v4_gateway")
ENV_PATH = "docs/v5/v5_task_envelope.json"
ENV = json.loads((REPO / ENV_PATH).read_text(encoding="utf-8"))
ART = json.loads((REPO / ENV["custody_artifact"]["reference"]).read_text(encoding="utf-8"))

_result = None
try:
    _result = RUN.main(["--envelope", ENV_PATH])
    _b = _result.development_bundle
    _bundle = _b if isinstance(_b, dict) else _b.to_dict()
except Exception as exc:  # noqa: BLE001
    _bundle = None
    F("X-0 CONTROL", f"the V-5 run did not complete: {type(exc).__name__}: {exc}")
else:
    P("X-0 CONTROL the V-5 connected run completes")

# ── X-1 — exclusion attestation, DERIVED from the custody artifact ────────
if _bundle is None:
    NI("X-1 NOT EXERCISED", "no bundle")
else:
    lim = json.dumps(_bundle.get("limitations"), default=str)
    ex = ART.get("exclusions", {})
    want_count, want_digest, want_rule = (ex.get("excluded_count"), ex.get("excluded_digest"),
                                          ex.get("rule"))
    issues = []
    if str(want_count) not in lim:
        issues.append(f"limitations omit the excluded-row COUNT ({want_count})")
    if want_digest and want_digest[:16] not in lim:
        issues.append("limitations omit the exclusion MEMBERSHIP DIGEST")
    if want_rule and want_rule[:24] not in lim:
        issues.append("limitations omit the exclusion RULE")
    ref = ENV["custody_artifact"]["reference"]
    if ref.split("/")[-1] not in lim:
        issues.append("limitations do not name the SOURCE CUSTODY RECEIPT")
    if issues:
        F("X-1 EXCLUSION ATTESTATION", " | ".join(issues) +
          f". 52% of this study was discarded; a bundle omitting that from limitations "
          f"misrepresents its own scope.")
    else:
        P(f"X-1 limitations carry the excluded count, digest, rule and source receipt")

# ── X-2 — zero exclusions are represented EXPLICITLY, not by absence ──────
if _bundle is None:
    NI("X-2 NOT EXERCISED", "no bundle")
else:
    v4env = json.loads((REPO / "docs/v4/v4_task_envelope.json").read_text(encoding="utf-8"))
    try:
        r4 = RUN.main(["--envelope", "docs/v4/v4_task_envelope.json"])
        b4 = r4.development_bundle
        d4 = b4 if isinstance(b4, dict) else b4.to_dict()
        lim4 = json.dumps(d4.get("limitations"), default=str).lower()
        if "exclu" not in lim4:
            F("X-2 ZERO EXCLUSIONS IMPLICIT",
              "the V-4 study's limitations say nothing about exclusions. Zero must be stated "
              "explicitly — absence is indistinguishable from an omitted attestation.")
        else:
            P("X-2 an exclusion attestation is present even when the count is zero")
    except Exception as exc:  # noqa: BLE001
        F("X-2 RAISED", f"{type(exc).__name__}: {str(exc)[:120]}")

# ── X-3 — tampering the custody exclusion count/digest FAILS verification ─
if _bundle is None:
    NI("X-3 NOT EXERCISED", "no bundle")
else:
    detected = 0
    for label, mut in (("count", lambda d: d["limitations"]),):
        pass
    t1 = copy.deepcopy(_bundle)
    lim = json.dumps(t1.get("limitations"), default=str)
    ex_count = str(ART.get("exclusions", {}).get("excluded_count"))
    if ex_count in lim:
        t1["limitations"] = json.loads(json.dumps(t1["limitations"], default=str).replace(ex_count, "0"))
        if GW.verify_development_bundle(t1).get("valid"):
            F("X-3 TAMPER NOT DETECTED", "changing the attested exclusion count still verified")
        else:
            P("X-3 changing the attested exclusion count fails offline verification")
    else:
        F("X-3 NOT ATTESTED", "the exclusion count is not in the bundle, so it cannot be tampered "
                              "with — X-1 is the primary failure")

# ── X-4 — search-read attestation equals the committed membership ────────
if _result is None:
    NI("X-4 NOT EXERCISED", "no run result")
else:
    seen = getattr(_result, "search_rows_seen", None)
    want = ART["search"]["count"]
    issues = []
    if seen is None:
        issues.append("search_rows_seen is None: the run makes no attestation of what it read")
    elif int(seen) != int(want):
        issues.append(f"search_rows_seen={seen}, committed membership is {want}")
    seen_digest = getattr(_result, "search_membership_digest", None)
    if seen_digest is None:
        issues.append("no observed search membership digest")
    elif seen_digest != ART["search"]["membership_digest"]:
        issues.append("observed membership digest differs from the custody artifact")
    if issues:
        F("X-4 SEARCH-READ ATTESTATION", " | ".join(issues))
    else:
        P(f"X-4 search-read attestation equals the committed membership ({want} rows, digest matches)")

# ── X-5 — substituted / duplicated / omitted / protected identities FAIL ─
if _result is None:
    NI("X-5 NOT EXERCISED", "no run result")
else:
    checker = getattr(GW, "verify_search_attestation", None)
    if checker is None:
        F("X-5 NO ATTESTATION CHECKER",
          "v4_gateway.verify_search_attestation absent; without it a wrong attestation cannot be "
          "refused, and an attestation that cannot fail is not an attestation")
    else:
        ids = list(ART["search"]["row_ids"]); refused = 0; total = 4
        cases = {
            "substituted": ids[:-1] + ["not_a_real_row"],
            "duplicated": ids[:-1] + [ids[0]],
            "omitted": ids[:-1],
            "protected": ids[:-1] + ["__sealed_identity__"],
        }
        for label, candidate in cases.items():
            try:
                if not checker(candidate, ART).get("valid", False):
                    refused += 1
            except Exception:  # noqa: BLE001
                refused += 1
        if refused < total:
            F("X-5 NOT FAIL-CLOSED", f"only {refused}/{total} of substituted/duplicated/omitted/"
                                     f"protected identity sets were refused")
        else:
            P(f"X-5 all {total} corrupted identity sets are refused")

# ── X-6 — the value is NOT supplied by a fixture-specific V-4 path ───────
_run_src = (REPO / "backend/brain/v5/v4_run.py").read_text(encoding="utf-8")
_gw_src = (REPO / "backend/brain/v5/v4_gateway.py").read_text(encoding="utf-8")
_fixture_tokens = ["1780", "nada test", "Drafted", "v4_nfl_combine", "41fb2ef5d487446c"]
_hits = [t for t in _fixture_tokens if t in _run_src or t in _gw_src]
if _hits:
    F("X-6 FIXTURE-SPECIFIC PATH",
      f"the connected run references {_hits} — dataset-specific values must appear only through "
      f"committed manifests and evidence, never in engine code")
else:
    P("X-6 no fixture-specific token in the connected run or gateway")

print("=" * 78); print("V-5 ATTESTATION ATTACK")
print("=" * 78)
for l in ok: print(f"  [passed] {l}")
for l in bad: print(f"  [FAILED] {l}")
for l in ni: print(f"  [  NI  ] {l}")
print("-" * 78)
print(f"  {len(ok)+len(bad)+len(ni)} checks - {len(ok)} PASSED, {len(bad)} FAILED, {len(ni)} NOT_EXERCISED")
print("=" * 78)
sys.exit(0 if not bad and not ni else 1)
