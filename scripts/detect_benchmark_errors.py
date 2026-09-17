#!/usr/bin/env python3
"""
Vixana Benchmark Error & Progress Detector.
==========================================
Scans and monitors benchmark log files (e.g. benchmark_run.log) to detect:
1. Python exceptions and tracebacks (TypeError, KeyError, etc.).
2. Stage and holdout validation errors.
3. Dataset timeouts and per-fold budget limits.
4. Confirmation floor failures and fallback triggers.
5. Incomplete/pending folds per dataset.

Outputs structured diagnostics to console and docs/benchmark/detected_errors.json.
"""

from __future__ import annotations
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_PATH = PROJECT_ROOT / "benchmark_run.log"
RESULTS_JSON = PROJECT_ROOT / "docs" / "openml_benchmark_real_results.json"
OUTPUT_DIR = PROJECT_ROOT / "docs" / "benchmark"
REPORT_PATH = OUTPUT_DIR / "detected_errors.json"


def scan_incomplete_datasets(results_path: Path = RESULTS_JSON) -> Dict[str, Any]:
    """Inspects openml_benchmark_real_results.json to identify missing folds."""
    if not results_path.exists():
        return {"error": f"Results file not found: {results_path}"}

    try:
        data = json.loads(results_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"error": f"Failed to parse results JSON: {exc}"}

    summary: Dict[str, Any] = {
        "completed": [],
        "in_progress": [],
        "pending": [],
    }

    for record in data:
        name = record.get("name", "unknown")
        scores = record.get("scores", [])
        completed_folds = [i for i, s in enumerate(scores) if s is not None]
        missing_folds = [i for i in range(10) if i not in completed_folds]
        
        entry = {
            "name": name,
            "metric": record.get("primary_metric"),
            "task_type": record.get("task_type"),
            "completed_count": len(completed_folds),
            "completed_folds": completed_folds,
            "missing_folds": missing_folds,
            "mean": record.get("vixana_holdout_mean"),
            "std": record.get("vixana_holdout_std"),
        }

        if len(completed_folds) == 10:
            summary["completed"].append(entry)
        elif len(completed_folds) > 0:
            summary["in_progress"].append(entry)
        else:
            summary["pending"].append(entry)

    return summary


def parse_benchmark_log(log_path: Path) -> List[Dict[str, Any]]:
    """Parses a benchmark log file and extracts structured errors and incidents."""
    if not log_path.exists():
        return []

    lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    incidents: List[Dict[str, Any]] = []

    # Regex patterns
    dataset_start_pattern = re.compile(r"=== STARTING DATASET '([^']+)'")
    fold_start_pattern = re.compile(r"Running Vixana on '([^']+)' \(Fold (\d+)/10")
    timeout_pattern = re.compile(r"TIMED OUT: Dataset '([^']+)' exceeded 3-hour limit \(([\d\.]+) s\)")
    confirmation_fail_pattern = re.compile(
        r"Fold (\d+) '([^']+)' failed internal confirmation: outcome=([^,]+), reason=([^\.]+)\."
    )
    critical_error_pattern = re.compile(r"\[ERROR\] \[V5 Holdout Validation\] CRITICAL ERROR during holdout evaluation: (.*)")
    emergency_fallback_pattern = re.compile(
        r"Fold (\d+) '([^']+)': (standard and manual evaluation yielded no score|execution error caught); triggering EMERGENCY GUARANTEED FALLBACK"
    )

    current_dataset: Optional[str] = None
    current_fold: Optional[int] = None

    idx = 0
    n_lines = len(lines)

    while idx < n_lines:
        line = lines[idx]

        # Track active dataset and fold context
        d_match = dataset_start_pattern.search(line)
        if d_match:
            current_dataset = d_match.group(1)
            current_fold = None

        f_match = fold_start_pattern.search(line)
        if f_match:
            current_dataset = f_match.group(1)
            current_fold = int(f_match.group(2))

        # Check for dataset timeouts
        t_match = timeout_pattern.search(line)
        if t_match:
            d_name = t_match.group(1)
            elapsed_sec = float(t_match.group(2))
            incidents.append({
                "type": "TIMEOUT_BUDGET_EXCEEDED",
                "severity": "WARNING",
                "dataset": d_name,
                "fold": current_fold,
                "line_number": idx + 1,
                "elapsed_seconds": elapsed_sec,
                "message": f"Dataset '{d_name}' hit the 3-hour limit ({elapsed_sec:.1f}s). Remaining folds deferred.",
            })

        # Check for confirmation floor failures
        c_match = confirmation_fail_pattern.search(line)
        if c_match:
            fold_idx = int(c_match.group(1))
            d_name = c_match.group(2)
            outcome = c_match.group(3).strip()
            reason = c_match.group(4).strip()
            incidents.append({
                "type": "CONFIRMATION_FLOOR_FAILED",
                "severity": "WARNING",
                "dataset": d_name,
                "fold": fold_idx,
                "line_number": idx + 1,
                "outcome": outcome,
                "reason": reason,
                "message": f"Fold {fold_idx} '{d_name}' internal confirmation failed: {outcome} ({reason}). Proceeded with best finalist.",
            })

        # Check for emergency fallback triggers
        ef_match = emergency_fallback_pattern.search(line)
        if ef_match:
            fold_idx = int(ef_match.group(1))
            d_name = ef_match.group(2)
            incidents.append({
                "type": "EMERGENCY_FALLBACK_TRIGGERED",
                "severity": "WARNING",
                "dataset": d_name,
                "fold": fold_idx,
                "line_number": idx + 1,
                "message": f"Fold {fold_idx} '{d_name}' evaluation yielded no standard score; invoked emergency guaranteed fallback.",
            })

        # Check for critical errors and tracebacks
        ce_match = critical_error_pattern.search(line)
        is_traceback_start = "Traceback (most recent call last):" in line or "[ERROR]" in line and "Exception" in line

        if ce_match or is_traceback_start:
            # Capture the traceback block
            tb_lines = [line]
            peek = idx + 1
            while peek < n_lines and peek < idx + 35:
                peek_line = lines[peek]
                if peek_line.startswith("2026-") and (" [INFO] " in peek_line or " === " in peek_line):
                    break
                tb_lines.append(peek_line)
                peek += 1

            error_snippet = "\n".join(tb_lines)
            error_class = "UnknownException"
            for t_line in reversed(tb_lines):
                err_m = re.match(r"^([a-zA-Z0-9_\.]*(?:Error|Exception)): (.*)", t_line.strip())
                if err_m:
                    error_class = err_m.group(1)
                    break

            incidents.append({
                "type": "PYTHON_EXCEPTION",
                "severity": "ERROR",
                "dataset": current_dataset,
                "fold": current_fold,
                "line_number": idx + 1,
                "error_class": error_class,
                "snippet": error_snippet[:1200],
                "message": ce_match.group(1) if ce_match else line.strip(),
            })

            idx = peek - 1

        idx += 1

    return incidents


def format_report(incidents: List[Dict[str, Any]], progress: Dict[str, Any]) -> str:
    """Formats findings as a clean Markdown report."""
    out: List[str] = []
    out.append("================================================================================")
    out.append("                  VIXANA BENCHMARK ERROR & STATUS REPORT                        ")
    out.append("================================================================================")

    # 1. Dataset Progress Overview
    out.append("\n### 1. Dataset Progress Overview")
    completed = progress.get("completed", [])
    in_prog = progress.get("in_progress", [])
    pending = progress.get("pending", [])

    out.append(f"- **Completed (10/10 folds)**: {len(completed)} datasets")
    for c in completed:
        out.append(f"  * `{c['name']}` ({c['task_type']}, {c['metric']}): {c['mean']:.4f} ± {c['std']:.4f}")

    out.append(f"\n- **In Progress / Incomplete**: {len(in_prog)} datasets")
    for ip in in_prog:
        out.append(f"  * `{ip['name']}` ({ip['task_type']}): Completed {ip['completed_count']}/10 folds | Missing: {ip['missing_folds']}")

    out.append(f"\n- **Queued / Pending**: {len(pending)} datasets")
    for p in pending:
        out.append(f"  * `{p['name']}` ({p['task_type']}, {p['metric']})")

    # 2. Detected Incidents & Errors
    out.append("\n### 2. Detected Incidents & Error Events")
    if not incidents:
        out.append("  No critical crashes or unhandled exceptions found.")
    else:
        errors = [i for i in incidents if i["severity"] == "ERROR"]
        warnings = [i for i in incidents if i["severity"] == "WARNING"]
        out.append(f"- Total Incidents: {len(incidents)} ({len(errors)} Errors, {len(warnings)} Warnings)")

        if errors:
            out.append("\n#### Critical Errors:")
            for err in errors:
                out.append(f"  - [Line {err['line_number']}] Dataset: `{err['dataset']}` | Fold: {err['fold']} | Class: `{err.get('error_class', 'Error')}`")
                out.append(f"    Message: {err['message'][:160]}")
                if "snippet" in err:
                    out.append("    Stack snippet:")
                    for s_line in err["snippet"].splitlines()[:5]:
                        out.append(f"      > {s_line}")

        if warnings:
            out.append("\n#### Timeouts & Recovered Warnings:")
            for w in warnings:
                out.append(f"  - [Line {w['line_number']}] `{w['type']}` on `{w['dataset']}` (Fold {w['fold']}): {w['message']}")

    out.append("\n================================================================================")
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description="Vixana Benchmark Log Error Detector & Status Monitor")
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG_PATH, help="Path to benchmark log file")
    parser.add_argument("--watch", action="store_true", help="Continuously watch log file for new errors")
    parser.add_argument("--poll-interval", type=int, default=5, help="Polling interval in seconds for watch mode")
    parser.add_argument("--save", action="store_true", default=True, help="Save structured report to docs/benchmark/detected_errors.json")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if args.watch:
        print(f"[*] Watching {args.log} for benchmark errors (poll every {args.poll_interval}s)... Press Ctrl+C to stop.")
        last_size = 0
        while True:
            try:
                if args.log.exists():
                    curr_size = args.log.stat().st_size
                    if curr_size != last_size:
                        incidents = parse_benchmark_log(args.log)
                        progress = scan_incomplete_datasets()
                        recent_errors = [i for i in incidents if i["severity"] == "ERROR"]
                        if recent_errors:
                            print(f"\n[!] ALERT: {len(recent_errors)} errors detected in log! Check {REPORT_PATH}")
                        if args.save:
                            report_data = {
                                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                                "incidents": incidents,
                                "progress": progress,
                            }
                            REPORT_PATH.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
                        last_size = curr_size
                time.sleep(args.poll_interval)
            except KeyboardInterrupt:
                print("\n[*] Stopped watcher.")
                break
    else:
        incidents = parse_benchmark_log(args.log)
        progress = scan_incomplete_datasets()
        report_text = format_report(incidents, progress)
        print(report_text)

        if args.save:
            report_data = {
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "incidents": incidents,
                "progress": progress,
            }
            REPORT_PATH.write_text(json.dumps(report_data, indent=2), encoding="utf-8")
            print(f"\n[✓] Diagnostic report saved to: {REPORT_PATH}")


if __name__ == "__main__":
    main()
