#!/usr/bin/env python3
"""Independent adversarial attack on the WP2 custody boundary.

WRITTEN BEFORE THE STEP-2 IMPLEMENTATION, DELIBERATELY. Authored by Claude, not
by the implementer, and committed before any Codex dispatch so the
implementation cannot be shaped by knowing what the tests check.

WP0's audit attacked the library. WP1's attacked the runtime signing boundary.
This attacks CUSTODY: which rows a study is entitled to touch, and whether that
entitlement can be forged, cloned, relabelled, replayed, or bypassed.

THREE OUTCOMES, and the distinction is the point:
  REPELLED        - the control exists and refused the attack
  BREACH          - the control exists and was defeated
  NOT_IMPLEMENTED - there is no control to attack yet

NOT_IMPLEMENTED is NOT a pass. Today most of this suite reports it, because the
custody layer is test-only scaffolding and the pipeline partitions not at all.
That is the finding, recorded as an executable artifact rather than a claim.

EXERCISE DISCIPLINE (standing rules 0b/0d): the CONTROL case runs first and must
prove the harness works, and every attack must prove it reached the code path it
claims to test. Exit 0 is not evidence.

Run:
  /home/shady/Vixana/backend/.venv312/bin/python docs/wp2_independent_custody_attack.py
Exit 0 = every attack executed AND was repelled, with nothing NOT_IMPLEMENTED.
"""
from __future__ import annotations

import ast
import hashlib
import os
import pathlib
import sys
import tempfile

import pandas as pd

REPO = pathlib.Path(__file__).resolve().parent.parent
PY = "/home/shady/Vixana/backend/.venv312/bin/python"
sys.path.insert(0, str(REPO))

# Issuing an authorization signs it, so the signing boundary must be configured
# or every custody attack aborts before reaching the code path under test.
_tmp = pathlib.Path(tempfile.mkdtemp())
os.environ.setdefault("VIXANA_GOVERNANCE_SIGNING_KEY_PATH", str(_tmp / "custody_attack_key"))
os.environ.setdefault("VIXANA_GOVERNANCE_TRUSTED_KEYS_PATH", str(_tmp / "trusted_keys.json"))

repelled: list[str] = []
breaches: list[str] = []
absent: list[str] = []


def R(label: str) -> None:
    repelled.append(label)


def B(label: str, detail: str) -> None:
    breaches.append(f"{label}: {detail}")


def NI(label: str, detail: str) -> None:
    absent.append(f"{label}: {detail}")


def frame(n: int = 40, seed: int = 0, label_offset: int = 0) -> pd.DataFrame:
    """Deterministic frame; row ids are labels, values are content."""
    return pd.DataFrame({
        "_row_id": [f"r{i + label_offset}" for i in range(n)],
        "x": [(i * 7 + seed) % 13 for i in range(n)],
        "Drafted": [i % 2 for i in range(n)],
    })


def content_digest(df: pd.DataFrame, drop=("_row_id",)) -> str:
    """What a CONTENT commitment should hash: values, not labels."""
    payload = df.drop(columns=[c for c in drop if c in df.columns])
    return hashlib.sha256(
        pd.util.hash_pandas_object(payload, index=False).values.tobytes()
    ).hexdigest()


# ── CONTROL ───────────────────────────────────────────────────────────────────
# Must run FIRST. If a legitimate custody cycle cannot complete, every
# "repelled" below is a broken fixture rather than a refusal.
try:
    from backend.governance import custody  # noqa: F401
    has_custody_module = True
except Exception as exc:  # noqa: BLE001
    has_custody_module = False
    NI("CONTROL", f"backend.governance.custody not importable: {exc}")

if has_custody_module:
    issue = getattr(custody, "issue_study_authorization", None)
    reserve = getattr(custody, "reserve_partition", None)
    consume = getattr(custody, "consume_partition", None)
    if not (callable(issue) and callable(reserve)):
        NI("CONTROL",
           "no custodian API: issue_study_authorization / reserve_partition absent. "
           "A legitimate reserve->consume cycle cannot be performed, so no custody "
           "attack below can be meaningfully repelled.")
    else:
        # A CONTROL that merely checks the callables EXIST is the weak form: a
        # custodian that refuses everything would still pass it, and would then
        # pass C1/C2/C5 for entirely the wrong reason. CONTROL must complete a
        # LEGITIMATE issue -> reserve -> consume cycle, or nothing below is
        # evidence that the controls admit valid work as well as rejecting invalid.
        from backend.governance import signer as _sg
        try:
            _sg.register_local_development_key()
        except Exception:  # noqa: BLE001
            pass
        try:
            _s = pd.DataFrame({"_row_id": [f"s{i}" for i in range(1780)],
                               "feat": list(range(1780)),
                               "Drafted": [i % 2 for i in range(1780)]})
            _c = pd.DataFrame({"_row_id": [f"c{i}" for i in range(445)],
                               "feat": [10_000 + i for i in range(445)],
                               "Drafted": [i % 2 for i in range(445)]})
            _t = pd.DataFrame({"_row_id": [f"t{i}" for i in range(556)],
                               "feat": [20_000 + i for i in range(556)],
                               "Drafted": [i % 2 for i in range(556)]})
            _a = issue(study_digest="0" * 64, search_partition=_s,
                       confirmation_partition=_c, terminal_partition=_t,
                       benchmark_protocol_digest="1" * 64,
                       immutable_lineage_digest="2" * 64)
            _r = reserve(_a, event_type="TERMINAL_EVAL", partition=_t)
            if callable(consume):
                _r2 = consume(_r)
                ok = getattr(_r2, "lifecycle_state", None) == "CONSUMED_PROTECTED"
            else:
                ok = _r is not None
            if ok:
                R("CONTROL — legitimate issue→reserve→consume completed")
            else:
                B("CONTROL", "legitimate cycle did not reach CONSUMED_PROTECTED; every "
                             "'repelled' below is suspect")
        except Exception as exc:  # noqa: BLE001
            B("CONTROL",
              f"a LEGITIMATE custody cycle failed ({type(exc).__name__}: {exc}). The custodian "
              f"may be refusing valid work, in which case C1/C2/C5 pass for the wrong reason.")

# ── C1/C2/C5 — real attacks against the custodian API ────────────────────────
# Rule 0h in reverse: these were NOT_IMPLEMENTED placeholders while nothing
# existed. The custodian now exists, so a placeholder would be a stale pass —
# CONTROL proving the custodian ADMITS valid work says nothing about whether it
# REJECTS invalid work. A custodian that accepts everything also flips CONTROL.
_custody_ready = (
    has_custody_module
    and callable(getattr(custody, "issue_study_authorization", None))
    and callable(getattr(custody, "reserve_partition", None))
)


def _parts():
    """Three disjoint, content-unique partitions.

    Sizes are 1780/445/556 because the custodian ENFORCES those exact row counts
    (`registered partition row counts must be 1780/445/556`). Noted as a finding
    in its own right — a general engine hardcoding one study's partition sizes is
    dataset-specific coupling — but the attack must satisfy it to reach the code
    path under test (rule 0h).
    """
    def mk(off, n):
        return pd.DataFrame({
            "_row_id": [f"r{off + i}" for i in range(n)],
            "feat": [off + i for i in range(n)],
            "Drafted": [(off + i) % 2 for i in range(n)],
        })
    return mk(0, 1780), mk(10_000, 445), mk(20_000, 556)


def _auth(**over):
    s, c, t = _parts()
    kw = dict(study_digest="a" * 64, search_partition=s, confirmation_partition=c,
              terminal_partition=t, benchmark_protocol_digest="b" * 64,
              immutable_lineage_digest="c" * 64)
    kw.update(over)
    return custody.issue_study_authorization(**kw)


if not _custody_ready:
    for lbl in ("C1 forge/clone StudyAuthorization", "C2 caller-minted entitlement",
                "C5 concurrent reservation"):
        NI(lbl, "custodian API absent — spec normative_spec.md:12 requires an "
                "authority-issued token that the caller cannot mint")
else:
    # C1 — TAMPER: take a genuinely issued authorization, mutate its payload,
    # re-wrap it through the module's own seal, and present it. The signature
    # must bind the payload, so the mutation must be caught.
    try:
        a = _auth()
        _, c2, _ = _parts()
        seal = getattr(custody, "_AUTHORIZATION_SEAL", None)
        if seal is None:
            NI("C1 NOT EXERCISED", "no _AUTHORIZATION_SEAL to re-wrap through")
        else:
            bad = dict(a.payload)
            bad["study_digest"] = "f" * 64            # swap the study identity
            forged = custody.StudyAuthorization(bad, a.signed_payload, _seal=seal)
            try:
                custody.reserve_partition(forged, event_type="TERMINAL_EVAL", partition=c2)
                B("C1 tampered authorization",
                  "a payload-MUTATED StudyAuthorization was ACCEPTED for reservation — "
                  "the signature does not bind the study identity")
            except (TypeError, AttributeError) as exc:
                NI("C1 NOT EXERCISED",
                   f"the CALL was rejected, not the attack ({exc}); the control never ran")
            except Exception:
                R("C1 tampered authorization rejected")
    except Exception as exc:  # noqa: BLE001
        NI("C1 NOT EXERCISED", f"{type(exc).__name__}: {exc} (rule 0h: fixture may have expired)")

    # C2 — CALLER-SIDE MINTING. The honest attack, and the direct evidence for
    # C2-residual: the construction seal and the signer are BOTH module-level and
    # therefore readable by anything in the interpreter, because agents run
    # in-process. If a caller can mint an entitlement the custodian never issued,
    # spec normative_spec.md:12 ("the caller CANNOT issue... an entitlement") is
    # not enforced — only observed by convention.
    try:
        from backend.governance import signer as _s2
        s, c2, t = _parts()
        seal = getattr(custody, "_AUTHORIZATION_SEAL", None)
        legit = _auth(study_digest="9" * 64)
        self_payload = dict(legit.payload)
        self_payload["study_digest"] = "8" * 64
        minted_sig = _s2.sign_payload(self_payload, "StudyAuthorization",
                                      _s2.create_signing_capability())
        minted = custody.StudyAuthorization(self_payload, minted_sig, _seal=seal)
        try:
            custody.reserve_partition(minted, event_type="TERMINAL_EVAL", partition=c2)
            B("C2 caller-minted entitlement",
              "a caller constructed AND self-signed an entitlement the custodian never "
              "issued, using the module-level seal and signer, and it was ACCEPTED. "
              "This is C2-residual made concrete: separation is procedural, not enforced, "
              "because agents run in-process (owner WP7, alongside A2).")
        except (TypeError, AttributeError) as exc:
            NI("C2 NOT EXERCISED",
               f"the CALL was rejected, not the attack ({exc}); the control never ran")
        except Exception:
            R("C2 caller-minted entitlement rejected")
    except Exception as exc:  # noqa: BLE001
        NI("C2 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

    # C2b — C2-RESIDUAL, stated precisely. C2 proved forging/self-minting is
    # REFUSED: the custodian keeps a registry and rejects anything it did not
    # issue. That is stronger than expected. The residual is therefore NOT
    # "the caller can forge" but "anything in the interpreter can invoke the
    # custodian legitimately", because agents run in-process. An agent needs no
    # forgery — it just calls the front door and gets a genuine entitlement for
    # partitions of its choosing.
    try:
        import subprocess as _sp
        probe = (
            "import os,sys;sys.path.insert(0,'/home/shady/Vixana');"
            "os.environ['VIXANA_AGENT_CONTEXT']='1';"
            "import pandas as pd;"
            "from backend.governance import custody,signer;"
            "signer.register_local_development_key();"
            "mk=lambda o,n: pd.DataFrame({'_row_id':[f'x{o+i}' for i in range(n)],"
            "'feat':[o+i for i in range(n)],'Drafted':[(o+i)%2 for i in range(n)]});"
            "a=custody.issue_study_authorization(study_digest='7'*64,"
            "search_partition=mk(0,1780),confirmation_partition=mk(10000,445),"
            "terminal_partition=mk(20000,556),benchmark_protocol_digest='1'*64,"
            "immutable_lineage_digest='2'*64);"
            "print('AGENT_GOT_ENTITLEMENT' if a.authorization_id else 'NO')"
        )
        out = _sp.run([PY, "-c", probe], cwd=REPO, capture_output=True, text=True,
                      env={**os.environ, "VIXANA_AGENT_CONTEXT": "1"})
        if "AGENT_GOT_ENTITLEMENT" in out.stdout:
            B("C2b agent invokes custodian (C2-residual)",
              "code declaring an agent context obtained a GENUINE StudyAuthorization by "
              "calling issue_study_authorization directly. No forgery needed — the front "
              "door is open to anything in the interpreter. Separation is procedural, not "
              "enforced. KNOWN OPEN, owner WP7 alongside A2.")
        elif out.stdout.strip() or out.stderr.strip():
            R("C2b agent invocation refused")
        else:
            NI("C2b NOT EXERCISED", f"probe produced no output; stderr={out.stderr[:160]!r}")
    except Exception as exc:  # noqa: BLE001
        NI("C2b NOT EXERCISED", f"{type(exc).__name__}: {exc}")

    # C5 — duplicate reservation for the same (study_digest, event_type).
    try:
        a = _auth(study_digest="d" * 64)
        _, c2, _ = _parts()
        first = custody.reserve_partition(a, event_type="CONFIRMATION_EVAL", partition=c2)
        if first is None:
            NI("C5 NOT EXERCISED", "first reservation did not succeed; duplicate never tested")
        else:
            try:
                custody.reserve_partition(a, event_type="CONFIRMATION_EVAL", partition=c2)
                B("C5 concurrent reservation",
                  "a SECOND reservation for the same (study_digest, event_type) was accepted — "
                  "spec normative_spec.md:33 requires PartitionReservedError")
            except (TypeError, AttributeError) as exc:
                NI("C5 NOT EXERCISED",
                   f"the CALL was rejected, not the attack ({exc}); the control never ran")
            except Exception:
                R("C5 duplicate reservation rejected")
    except Exception as exc:  # noqa: BLE001
        NI("C5 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── C3 — RELABEL ATTACK (targets step 2 directly) ────────────────────────────
# Spec normative_spec.md:43 requires pairwise ROW CONTENT HASH checks.
# If disjointness is judged on row IDs, identical content under new labels reads
# as a fresh, unused partition.
try:
    from backend.brain.v5.split_policy import ThreeWaySplitResult

    same_content = frame(30)
    relabelled = same_content.copy()
    relabelled["_row_id"] = [f"RELABEL{i}" for i in range(len(relabelled))]

    res = ThreeWaySplitResult(
        search_df=same_content, confirmation_df=relabelled,
        holdout_df=frame(10, seed=5, label_offset=900),
        search_row_ids=list(same_content["_row_id"]),
        confirmation_row_ids=list(relabelled["_row_id"]),
        holdout_row_ids=[f"r{900+i}" for i in range(10)],
        split_hash="probe",
    )
    disjoint = res.validate_disjoint()
    same = content_digest(same_content) == content_digest(relabelled)
    if disjoint and same:
        B("C3 relabel",
          "IDENTICAL CONTENT under new row ids passes validate_disjoint() — "
          "disjointness is judged on labels, not content. A consumed partition "
          "can be re-presented as unused by relabelling.")
    elif not disjoint:
        R("C3 relabel")
    else:
        B("C3 relabel", "content digests unexpectedly differed; attack inconclusive")
except Exception as exc:  # noqa: BLE001
    NI("C3 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── C4 — same content, different dataset shape-identity ──────────────────────
# policy_hash is sha256(f"{strategy}_{target_col}_{len(df)}") — length-based.
# Two materially different datasets of the same shape must not share a commitment.
try:
    from backend.brain.v5.split_policy import SplitPolicyEngine, SplitStrategy  # noqa: F401

    a = frame(50, seed=1)
    b = frame(50, seed=9)          # same shape, same target col, DIFFERENT values
    engine = SplitPolicyEngine()
    da = engine.resolve_split_policy(a, "stratified", "Drafted")
    db = engine.resolve_split_policy(b, "stratified", "Drafted")
    if da.policy_hash == db.policy_hash and content_digest(a) != content_digest(b):
        B("C4 content-blind commitment",
          f"two datasets with different content share policy_hash "
          f"{da.policy_hash!r} — the commitment is length-based, so a swapped "
          f"dataset of the same shape is indistinguishable.")
    else:
        R("C4 content-blind commitment")
except Exception as exc:  # noqa: BLE001
    NI("C4 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── C4b — split_hash commits to LABELS, not content ──────────────────────────
# split_policy.py:249-255 hashes only the sorted row-ID lists. Two studies over
# materially different data can therefore share a split provenance hash.
# Held to C4's standard: prove a concrete collision, not that the code changed.
# The target column is held identical so stratification and the seed produce the
# same assignment; only a FEATURE differs, so the row ids — and thus the hash —
# must coincide while the data does not.
try:
    from backend.brain.v5.split_policy import generate_three_way_split

    # Row content must be UNIQUE within each frame, or the (now correct)
    # content-overlap check fires and the attack never reaches split_hash.
    base = pd.DataFrame({
        "_row_id": [f"r{i}" for i in range(60)],
        "feat": list(range(60)),
        "Drafted": [i % 2 for i in range(60)],
    })
    swapped = base.copy()
    swapped["feat"] = [i + 10_000 for i in range(60)]   # different content, same shape/target

    ra = generate_three_way_split(base, "Drafted", seed=42)
    rb = generate_three_way_split(swapped, "Drafted", seed=42)

    content_differs = content_digest(base) != content_digest(swapped)
    if ra.split_hash == rb.split_hash and content_differs:
        B("C4b split_hash label-bound",
          f"two splits over MATERIALLY DIFFERENT data share split_hash "
          f"{ra.split_hash[:12]!r} — the provenance hash commits to sorted row-ID "
          f"assignments only (split_policy.py:249-255), so swapping the underlying "
          f"values leaves the commitment unchanged.")
    elif not content_differs:
        NI("C4b NOT EXERCISED", "fixture failed to differ in content; attack never ran")
    else:
        R("C4b split_hash content-bound")
except Exception as exc:  # noqa: BLE001
    NI("C4b NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── C6 — confirmation and terminal colliding on one transaction key ──────────
# EXERCISE DISCIPLINE (rule 0h): once the key includes (study_digest, event_type)
# a static source grep would still "pass" without ever computing a key. So when
# the fields exist this attack COMPUTES two keys differing only in event_type and
# proves the value changed — that is what demonstrates event_type reached the
# computation as a real input, rather than merely appearing in the source text.
try:
    from backend.brain.v5.terminal_eval_contracts import TerminalEvalRequest

    fields = set(getattr(TerminalEvalRequest, "__dataclass_fields__", {}))
    have_event_type = "event_type" in fields
    have_study_digest = "study_digest" in fields

    if not (have_event_type and have_study_digest):
        src = (REPO / "backend/brain/v5/terminal_eval_contracts.py").read_text()
        key_fn = src.split("def compute_request_key")[1].split("\n    def ")[0] \
            if "def compute_request_key" in src else ""
        B("C6 shared transaction key",
          f"TerminalEvalRequest lacks {'event_type' if not have_event_type else ''}"
          f"{' and ' if not have_event_type and not have_study_digest else ''}"
          f"{'study_digest' if not have_study_digest else ''}; compute_request_key() hashes only "
          f"{{candidate_artifact_digest, manifest_digest, benchmark_protocol_digest}}. "
          f"CONFIRMATION_EVAL and TERMINAL_EVAL therefore share one key space. Spec "
          f"normative_spec.md:129 and invariants.yaml:309 require (study_digest, event_type). "
          f"event_type in key body: {'event_type' in key_fn}. "
          f"Latent only because no confirmation event is wired.")
    else:
        base_kw = dict(candidate_artifact_digest="a" * 64, manifest_digest="b" * 64,
                       benchmark_protocol_digest="c" * 64, study_digest="d" * 64)
        k_conf = TerminalEvalRequest(**base_kw, event_type="CONFIRMATION_EVAL").compute_request_key()
        k_term = TerminalEvalRequest(**base_kw, event_type="TERMINAL_EVAL").compute_request_key()
        k_other_study = TerminalEvalRequest(
            **{**base_kw, "study_digest": "e" * 64}, event_type="CONFIRMATION_EVAL"
        ).compute_request_key()
        if not (k_conf and k_term):
            NI("C6 NOT EXERCISED", "compute_request_key returned falsy; attack never ran")
        elif k_conf == k_term:
            B("C6 shared transaction key",
              f"changing ONLY event_type left the key unchanged ({k_conf[:12]!r}) — "
              f"event_type is declared but does not participate in the key.")
        elif k_conf == k_other_study:
            B("C6 study_digest inert",
              f"changing ONLY study_digest left the key unchanged ({k_conf[:12]!r}) — "
              f"study_digest is declared but does not participate in the key.")
        else:
            R("C6 transaction key is (study_digest, event_type)-bound")
except Exception as exc:  # noqa: BLE001
    NI("C6 NOT EXERCISED",
       f"{type(exc).__name__}: {exc} — note rule 0h: a signature change to "
       f"TerminalEvalRequest expires this fixture; that is expiry, not absence of the defect")

# ── C7 / C8 — BL21-CLAUSE-26 one-time binding transitions ────────────────────
# Written BEFORE step 5 is implemented. The API contract asserted here is the one
# the step-5 work order mandates:
#   custody.bind_finalist(authorization, *, finalist_recipe_digest, bound_timestamp=None)
#   custody.issue_confirmation_receipt(authorization, *, outcome)
#   custody.bind_terminal_artifact(authorization, *, confirmation_receipt,
#                                  artifact_digest, bound_timestamp=None)
_bind_f = getattr(custody, "bind_finalist", None) if has_custody_module else None
_bind_t = getattr(custody, "bind_terminal_artifact", None) if has_custody_module else None
_mk_receipt = getattr(custody, "issue_confirmation_receipt", None) if has_custody_module else None

if not (callable(_bind_f) and callable(_bind_t) and callable(_mk_receipt)):
    missing = [n for n, f in (("bind_finalist", _bind_f),
                              ("bind_terminal_artifact", _bind_t),
                              ("issue_confirmation_receipt", _mk_receipt)) if not callable(f)]
    NI("C7 double BIND", f"absent: {missing}. BL21-CLAUSE-26 (commit 93f4269) specifies "
                         f"one-time transitions; step 5 builds them.")
    NI("C8 terminal-before-PASS", f"absent: {missing}. Clause 26 requires outcome == PASS "
                                  f"exactly; FAIL/INCONCLUSIVE/absent/unrecognised fail closed.")
else:
    # C7 — idempotent-on-identical-retry, fail-closed on a SECOND DISTINCT call.
    # Those are different behaviours; one assertion cannot cover both.
    reached_c7 = False
    try:
        a = _auth(study_digest="c7" + "0" * 62)
        b1 = _bind_f(a, finalist_recipe_digest="d" * 64)
        reached_c7 = True                      # proves we got past construction
        b2 = _bind_f(a, finalist_recipe_digest="d" * 64)          # identical retry
        idempotent = (b1 == b2) or (getattr(b1, "binding_id", 1) == getattr(b2, "binding_id", 2))
        distinct_refused = False
        try:
            _bind_f(a, finalist_recipe_digest="e" * 64)           # DISTINCT second call
        except Exception:
            distinct_refused = True
        if not reached_c7:
            NI("C7 NOT EXERCISED", "never reached the binding transition")
        elif not idempotent:
            B("C7 idempotency", "an IDENTICAL retry of BIND_FINALIST produced a different "
                                "binding — clause 26 requires idempotent-on-identical-retry")
        elif not distinct_refused:
            B("C7 double BIND", "a SECOND DISTINCT BIND_FINALIST was accepted for the same "
                                "(study_digest, event_type) — clause 26 requires fail-closed")
        else:
            R("C7 one-time binding enforced (idempotent retry, distinct refused)")
    except Exception as exc:  # noqa: BLE001
        NI("C7 NOT EXERCISED",
           f"{'after' if reached_c7 else 'before'} reaching the transition: "
           f"{type(exc).__name__}: {exc}")

    # C8 — all FOUR clause-26 refusal cases, separately. One negative test
    # standing in for the set would leave three untested.
    reached_c8 = False
    try:
        a = _auth(study_digest="c8" + "0" * 62)
        ok_receipt = _mk_receipt(a, outcome="PASS")
        _ = _bind_t(a, confirmation_receipt=ok_receipt, artifact_digest="f" * 64)
        reached_c8 = True                      # PASS path works => transition is reachable
        bad = []
        for label, outcome in (("FAIL", "FAIL"), ("INCONCLUSIVE", "INCONCLUSIVE"),
                               ("unrecognised", "MAYBE"), ("absent", None)):
            a2 = _auth(study_digest=("c8" + label)[:2].ljust(2, "0") + hashlib.sha256(
                label.encode()).hexdigest()[:62])
            try:
                rcpt = _mk_receipt(a2, outcome=outcome) if outcome is not None else None
            except Exception:
                continue                       # refused at receipt issuance = also fail-closed
            try:
                _bind_t(a2, confirmation_receipt=rcpt, artifact_digest="f" * 64)
                bad.append(label)
            except Exception:
                pass
        if not reached_c8:
            NI("C8 NOT EXERCISED", "PASS path never completed, so refusals prove nothing")
        elif bad:
            B("C8 terminal-before-PASS",
              f"BIND_TERMINAL_ARTIFACT accepted these non-PASS outcomes: {bad}. "
              f"Clause 26 requires only PASS to satisfy the precondition.")
        else:
            R("C8 all four non-PASS outcomes refused (FAIL/INCONCLUSIVE/unrecognised/absent)")
    except Exception as exc:  # noqa: BLE001
        NI("C8 NOT EXERCISED",
           f"{'after' if reached_c8 else 'before'} reaching the transition: "
           f"{type(exc).__name__}: {exc}")

# ── C9b — THE EXCLUSION IS ITSELF A CLAIM, so it must be enforced ────────────
# The seam test excludes brain/v5/capabilities.py and brain/v5/split_policy.py as
# "test-only scaffolding", justified by a docstring and nothing else. That claim
# is true today but nothing FAILS if it stops being true — and step 2's entire
# job is to make split_policy production code. Assert the claim instead of
# asserting a comment: if either file acquires a production importer, the
# exclusion is void and their direct train_test_split calls become live bypasses.
SCAFFOLDING = {pathlib.Path("brain/v5/capabilities.py"),
               pathlib.Path("brain/v5/split_policy.py")}
try:
    prod_importers: dict[str, list[str]] = {}
    for py in (REPO / "backend").rglob("*.py"):
        rel = py.relative_to(REPO / "backend")
        if ".venv312" in str(rel) or rel in SCAFFOLDING:
            continue
        text = py.read_text(encoding="utf-8", errors="ignore")
        for mod, stem in (("brain/v5/capabilities.py", "capabilities"),
                          ("brain/v5/split_policy.py", "split_policy")):
            if f"import {stem}" in text or f"v5.{stem} import" in text or f"from .{stem} import" in text:
                prod_importers.setdefault(mod, []).append(str(rel))
    seam_src = (REPO / "tests/backend/test_custody_seam.py").read_text(encoding="utf-8")
    exclusion_present = "_TEST_ONLY_PARTITION_SCAFFOLDING" in seam_src
    if not exclusion_present:
        # The exclusion is gone, so those files are now scanned by the wiring
        # assertion on merit. C9b's original premise is satisfied; it now only
        # has to confirm the exclusion did not quietly return.
        R("C9b exclusion removed — files now scanned on merit")
    elif prod_importers:
        B("C9b exclusion void",
          f"files excluded from the wiring assertion as 'test-only scaffolding' now have "
          f"PRODUCTION importers: {prod_importers}. Their direct train_test_split calls are "
          f"live bypasses and the exclusion must be removed.")
    else:
        R("C9b exclusion still valid (no production importer yet)")
except Exception as exc:  # noqa: BLE001
    NI("C9b NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── C9 — WIRING: production cannot partition outside the seam ────────────────
# Promoted to run after EVERY step. The seam existing does not guarantee it stays
# the only route once real logic lands behind it.
try:
    offenders: list[str] = []
    for py in (REPO / "backend").rglob("*.py"):
        rel = py.relative_to(REPO / "backend")
        if rel.parts[:2] == ("brain", "v4") or rel == pathlib.Path("governance/custody.py"):
            continue
        if rel in SCAFFOLDING:          # excluded ONLY while C9b proves the claim
            continue
        if ".venv312" in str(rel):
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", None)
            if name != "train_test_split":
                continue
            routed = isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name) \
                and fn.value.id == "CustodyBoundary"
            if not routed:
                offenders.append(f"{rel}:{node.lineno}")
    if offenders:
        B("C9 wiring", f"production partitioning outside CustodyBoundary: {offenders}")
    else:
        R("C9 wiring")
except Exception as exc:  # noqa: BLE001
    NI("C9 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── C10 — a denial must not consume the entitlement (T-006) ──────────────────
try:
    import tempfile
    from backend.brain.v5.terminal_eval_contracts import TerminalEvalLedger

    with tempfile.TemporaryDirectory() as td:
        ledger = TerminalEvalLedger(pathlib.Path(td) / "ledger.jsonl")
        ledger.record_denial("key_probe", "transient reason")
        if ledger.has_been_evaluated("key_probe"):
            B("C10 denial consumes entitlement",
              "after a DENIAL, has_been_evaluated() returns True — a transient "
              "denial permanently burns the single terminal audit. "
              "has_been_evaluated matches on request_key alone and ignores outcome, "
              "while the refusal guard beside it does filter on outcome == success.")
        else:
            R("C10 denial consumes entitlement")
except TypeError as exc:
    # Rule 0h: if record_denial / has_been_evaluated change signature (e.g. to take
    # (study_digest, event_type) once step 3 lands), this fixture expires. That is
    # NOT evidence the defect is gone — it means the attack must be rewritten.
    NI("C10 FIXTURE EXPIRED",
       f"ledger API signature changed ({exc}); rewrite the attack against the new API "
       f"before concluding anything about whether a denial still consumes the entitlement")
except Exception as exc:  # noqa: BLE001
    NI("C10 NOT EXERCISED", f"{type(exc).__name__}: {exc}")

# ── report ───────────────────────────────────────────────────────────────────
total = len(repelled) + len(breaches) + len(absent)
print(f"independent custody attack: {total} attacks · "
      f"{len(repelled)} repelled · {len(breaches)} BREACH · {len(absent)} NOT_IMPLEMENTED")
for b in breaches:
    print(f"  [BREACH] {b}")
for a in absent:
    print(f"  [NOT_IMPLEMENTED] {a}")
if repelled:
    print(f"  [repelled] {', '.join(repelled)}")
print()
print("NOT_IMPLEMENTED is not a pass. Exit 0 requires every attack repelled.")
sys.exit(0 if (not breaches and not absent) else 1)
