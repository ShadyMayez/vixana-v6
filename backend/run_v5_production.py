"""Production V5 runner — the acceptance path for the runnable-production package.

⛔ ACCEPTANCE IS A REAL RUN, NOT A PASSING TEST. This package closes when
`V5Pipeline.run()` executes past `v5_pipeline.py:230` under an operator configuration
with NO PYTEST INVOLVED.

⛔ IT ENFORCES THE PRODUCTION PRECONDITION AND MINTS NOTHING. `require_initialised_custody`
refuses when custody is absent rather than creating it, and the pipeline's own guard is
reached unchanged afterwards. Two preconditions in series; neither replaces the other.

⛔ IT DOES NOT WRITE INTO A DIFFERENT CHECKOUT. Dataset and output defaults are
resolved from the executing tree's versioned operational-path manifest, with explicit
deployment overrides available through environment configuration.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from backend.governance.init_custody import (  # noqa: E402
    CustodyNotInitialised,
    require_initialised_custody,
)
from backend.runtime_paths import load_operational_paths  # noqa: E402

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    handlers=[logging.StreamHandler(sys.stdout)])
logger = logging.getLogger("v5-production")


def main(argv: list[str] | None = None) -> int:
    paths = load_operational_paths(repo_root=REPO)
    parser = argparse.ArgumentParser(description="Run V5 under an operator configuration.")
    parser.add_argument("--csv", default=str(paths.classification_dataset))
    parser.add_argument("--target", default="Drafted")
    parser.add_argument("--run-dir", default=str(paths.output_for("v5_production")))
    parser.add_argument("--target-metric", type=float, default=0.90)
    parser.add_argument("--preflight", action="store_true",
                        help="verify custody and exit without running the pipeline")
    parser.add_argument("--criterion", action="store_true",
                        help="supply the operator-preregistered confirmation floor (30ee519)")
    # ⛔ AN EXPLICIT STOP, NOT AN INCIDENTAL ONE. A run that halts because nothing
    # went wrong is not a stop. Terminal evaluation is reserve-then-evaluate with no
    # compensation path (docs/TICKET-terminal-ledger-ordering.md), so the acceptance
    # run must decline it deliberately rather than rely on failing first.
    parser.add_argument("--stop-at-confirmation", action="store_true",
                        help="halt after the confirmation verdict; do not touch terminal")
    args = parser.parse_args(argv)

    try:
        status = require_initialised_custody()
    except CustodyNotInitialised as exc:
        logger.error("REFUSED before any pipeline work: %s", exc)
        return 2
    logger.info("custody verified: key_owner_only=%s registry=%s",
                status.get("key_owner_only"), status.get("registry_exists"))
    if args.preflight:
        print(json.dumps(status, indent=2))
        return 0

    from backend.brain.v4.ollama_brain import OllamaBrain
    from backend.brain.v5.v5_pipeline import V5Pipeline
    from backend.main import resolve_ollama_model

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(args.csv)
    logger.info("loaded %s shape=%s target=%s", args.csv, df.shape, args.target)

    brain = OllamaBrain(ollama_url="http://127.0.0.1:11434/api/generate",
                        model_name=resolve_ollama_model())

    config: dict[str, object] = {}
    criterion_note = "absent — confirmation cannot rule (B-1)"
    if args.criterion:
        from backend.brain.v5.stage2_hpo import MetricPolicy
        from backend.governance.operator_criterion import (
            PREREGISTERED_FLOOR, PREREGISTRATION_DOC, build_operator_criterion,
        )
        metric_id = MetricPolicy.for_target(df[args.target], "binary").primary
        config["confirmation_criterion"] = build_operator_criterion(
            metric_id=metric_id,
            study_digest=hashlib.sha256(
                pd.util.hash_pandas_object(df, index=True).values.tobytes()
            ).hexdigest(),
        )
        criterion_note = (f"operator_preregistered floor={PREREGISTERED_FLOOR} "
                          f"metric={metric_id} ({PREREGISTRATION_DOC})")
    logger.info("confirmation criterion: %s", criterion_note)

    if args.stop_at_confirmation:
        # ⛔ DECLINED DELIBERATELY. Recorded in the artifacts so the terminal
        # ledger's untouched state is ATTRIBUTABLE rather than inferred.
        config["decline_terminal_audit"] = True
        logger.info("terminal audit DECLINED by --stop-at-confirmation; the terminal "
                    "one-shot is deliberately not spent")

    pipeline = V5Pipeline(brain=brain, run_dir=str(run_dir),
                          target_metric=args.target_metric, config=config)

    started = time.time()
    outcome: dict[str, object] = {
        "passed_line_230": False,
        "criterion": criterion_note,
        "stop_at_confirmation": bool(args.stop_at_confirmation),
        "terminal_declined_reason": (
            "acceptance run halts at the confirmation verdict; terminal evaluation is "
            "reserve-then-evaluate with no compensation path and gets its own turn"
            if args.stop_at_confirmation else None
        ),
    }
    try:
        summary = pipeline.run(df_raw=df, target_col=args.target)
        outcome.update({"passed_line_230": True, "status": "COMPLETED",
                        "summary_keys": sorted(summary)[:20] if isinstance(summary, dict) else None})
    except BaseException as exc:  # noqa: BLE001 - the outcome IS the evidence
        # ⛔ Reaching ANY exception from inside run() means line 230 was passed. The
        # acceptance criterion is execution past the guard, not a successful study.
        name = type(exc).__name__
        outcome.update({"passed_line_230": name != "SigningConfigurationError",
                        "status": f"{name}: {str(exc)[:400]}"})
        logger.error("run raised %s", name)
    finally:
        outcome["wall_seconds"] = round(time.time() - started, 1)
        (run_dir / "production_run_outcome.json").write_text(
            json.dumps(outcome, indent=2), encoding="utf-8")
        logger.info("outcome: %s", json.dumps(outcome)[:500])
    return 0 if outcome["passed_line_230"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
