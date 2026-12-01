"""Fold-level facts of the V5-Agents AMLB run from its own logs (old repository ~/.codex/Vixana, read-only):
benchmark_folds_run.log (09-09), benchmark_run_prev_sep11.log (09-10..11), benchmark_run.log (09-12..14).

Per (task, fold), the LAST recorded outcome across the logs in time order: the holdout score, whether it came from the
driver's EMERGENCY estimator (after an execution error, or after "no score"), and the fold's wall time (from the dataset
start or the previous fold event in the same session to this fold's score line). Checked against
docs/openml_benchmark_real_results.json (the result file). Also: which tasks fell back to local K-fold splits.

    python3 paper-v5-agents/evidence/v5_logs.py ~/.codex/Vixana docs/openml_benchmark_real_results.json
"""
import json, re, sys
from datetime import datetime
from pathlib import Path
root, res_path = Path(sys.argv[1]), Path(sys.argv[2])
LOGS = ["benchmark_folds_run.log", "benchmark_run_prev_sep11.log", "benchmark_run.log"]
T = r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ \[\w+\] "
start = re.compile(T + r"=== STARTING DATASET '([^']+)'")
score = re.compile(T + r"Fold (\d+) '([^']+)' Holdout Score \(\w+\): ([-\d.e]+)")
emerg = re.compile(T + r"Fold (\d+) '([^']+)' EMERGENCY FALLBACK( \(post-error\))? succeeded with score \(\w+\): ([-\d.e]+)")
noscore = re.compile(T + r"Fold (\d+) '([^']+)': (standard and manual evaluation yielded no score|execution error caught)")
nosplit = re.compile(r"Could not download splits for task (\d+)")
ts = lambda s: datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
folds, kfold_tasks, last = {}, set(), None
for name in LOGS:
    for line in (root / name).read_text(errors="ignore").splitlines():
        if m := nosplit.search(line):
            kfold_tasks.add(int(m.group(1)))
        if m := start.match(line):
            last = ts(m.group(1)); continue
        if m := emerg.match(line):
            t, f, task, post, v = m.groups()
            k = (task, int(f))
            folds[k] = {"score": float(v), "emergency": "post-error" if post else "no-score",
                        "seconds": (ts(t) - last).total_seconds() if last else None, "log": name}
            last = ts(t); continue
        if m := score.match(line):
            t, f, task, v = m.groups()
            k = (task, int(f))
            if k in folds and folds[k].get("emergency") and folds[k]["score"] == float(v) and folds[k]["log"] == name \
                    and abs((ts(t) - last).total_seconds()) < 2:
                continue  # the score line that repeats an emergency score
            folds[k] = {"score": float(v), "emergency": None,
                        "seconds": (ts(t) - last).total_seconds() if last else None, "log": name}
            last = ts(t)
res = {x["name"]: x for x in json.loads(res_path.read_text())}
out, mism = {}, []
for name, x in res.items():
    rows = []
    for f, s in enumerate(x["scores"]):
        r = folds.get((name, f))
        if r is None:
            rows.append({"fold": f, "in_logs": False}); continue
        same = s is not None and abs(r["score"] - s) < 5e-5
        if not same:
            mism.append((name, f, s, r["score"]))
        rows.append({"fold": f, "in_logs": True, "matches_result_file": same, **r})
    em = [r for r in rows if r.get("emergency")]
    secs = [r["seconds"] for r in rows if r.get("seconds") is not None and not r.get("emergency")]
    v5_only = [x["scores"][r["fold"]] for r in rows if r.get("in_logs") and not r.get("emergency") and r["matches_result_file"]]
    out[name] = {"task_id": x["openml_task_id"], "official_splits": x["openml_task_id"] not in kfold_tasks,
                 "folds_in_logs": sum(r["in_logs"] for r in rows), "emergency_folds": len(em),
                 "emergency_kinds": sorted({r["emergency"] for r in em}),
                 "median_fold_seconds_non_emergency": sorted(secs)[len(secs) // 2] if secs else None,
                 "max_fold_seconds": max(secs) if secs else None,
                 "v5_only_mean": sum(v5_only) / len(v5_only) if v5_only else None, "v5_only_n": len(v5_only),
                 "rows": rows}
summary = {"tasks": len(out), "local_kfold_tasks": sorted(n for n, o in out.items() if not o["official_splits"]),
           "folds_in_logs": sum(o["folds_in_logs"] for o in out.values()),
           "emergency_folds": sum(o["emergency_folds"] for o in out.values()),
           "tasks_with_emergency": {n: o["emergency_folds"] for n, o in out.items() if o["emergency_folds"]},
           "score_mismatches_with_result_file": mism}
Path(__file__).with_name("v5_logs.json").write_text(json.dumps({"summary": summary, "tasks": out}, indent=1))
print(json.dumps(summary, indent=1))
for n, o in out.items():
    print(f"{n:22s} splits={'OpenML' if o['official_splits'] else 'K-fold'} logs={o['folds_in_logs']} emerg={o['emergency_folds']} "
          f"median_fold_s={o['median_fold_seconds_non_emergency']} v5_only_n={o['v5_only_n']}")

import statistics as st
secs = [r['seconds'] for o in out.values() for r in o['rows'] if r.get('in_logs') and not r.get('emergency') and r.get('seconds') is not None]
em = [r['seconds'] for o in out.values() for r in o['rows'] if r.get('emergency') and r.get('seconds') is not None]
q = lambda v: {"n": len(v), "median": st.median(v), "p10": sorted(v)[len(v) // 10], "p90": sorted(v)[int(len(v) * 0.9)],
               "min": min(v), "max": max(v)}
summary["fold_seconds"] = {"non_emergency": q(secs), "emergency": q(em)}
Path(__file__).with_name("v5_logs.json").write_text(json.dumps({"summary": summary, "tasks": out}, indent=1))
print(json.dumps(summary["fold_seconds"]))

sessions, timeouts = {}, {}
for name in LOGS:
    for line in (root / name).read_text(errors="ignore").splitlines():
        if m := start.match(line):
            sessions[m.group(2)] = sessions.get(m.group(2), 0) + 1
        if m := re.search(r"TIMED OUT: Dataset '([^']+)' exceeded", line):
            timeouts[m.group(1)] = timeouts.get(m.group(1), 0) + 1
summary["dataset_sessions"] = sessions
summary["dataset_timeouts_3h"] = timeouts
Path(__file__).with_name("v5_logs.json").write_text(json.dumps({"summary": summary, "tasks": out}, indent=1))
print("sessions", sessions); print("3 h time-outs", timeouts)
