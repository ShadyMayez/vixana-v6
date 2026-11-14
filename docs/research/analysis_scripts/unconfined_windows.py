"""Reviewer item 1 follow-up: every Bash command run by a Claude session or helper agent beside the final evaluation,
as a [start, end] wall window (tool_use timestamp -> tool_result timestamp), from the session transcripts. These ran
unconfined (not in a vixana-engine-* unit), so their CPU was not sampled; the sensitivity analysis treats each as up
to one full core over its window (upper bound). Background launches (run_in_background) return at once and are listed
with their own flag; their long-running loops are sleep-only monitors.
Usage: python3 unconfined_windows.py OUT.json TRANSCRIPT.jsonl [...]"""
import json, sys
from datetime import datetime

RUN_START = datetime.fromisoformat("2026-11-05T14:48:59+00:00")  # vixana-final ExecMainStart 16:48:59 EET


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


out = []
for path in sys.argv[2:]:
    uses, done = {}, {}
    for line in open(path, errors="ignore"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        t = e.get("timestamp")
        msg = e.get("message") or {}
        for c in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
            if c.get("type") == "tool_use" and c.get("name") == "Bash" and t:
                inp = c.get("input") or {}
                uses[c["id"]] = (ts(t), inp.get("description", ""), bool(inp.get("run_in_background")))
            elif c.get("type") == "tool_result" and t:
                done[c.get("tool_use_id")] = ts(t)
    for k, (start, desc, bg) in uses.items():
        end = done.get(k)
        if end and end >= RUN_START:
            out.append({"transcript": path.rsplit("/", 1)[-1][:8], "start": start.timestamp(), "end": end.timestamp(),
                        "start_local": start.astimezone().strftime("%H:%M:%S"), "seconds": round((end - start).total_seconds(), 1),
                        "background_launch": bg, "description": desc[:90]})
out.sort(key=lambda r: r["start"])
json.dump(out, open(sys.argv[1], "w"), indent=1)
print(len(out), "commands;", round(sum(r["seconds"] for r in out if not r["background_launch"])), "s total wall")
