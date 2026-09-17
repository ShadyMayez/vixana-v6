---
name: instrument-surface-blindness
description: "Treating one evidence surface as the only one, or trusting a captured identifier without verifying it points at the real target -- two instances this session, both caught only by re-deriving instead of trusting the first read"
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 0c4fb49c-b592-44cc-93c2-e979627a259c
---

# Instrument surface blindness — assuming a surface is exhaustive, or that a captured handle points where you think

Two distinct instances in the P9-c session (2026-09-01), same family as [[liveness-reports-the-past]]
and [[remembering-vs-enumerating]]: an instrument was read once, its result treated as complete or
correct, and only re-checking with a different method surfaced the gap.

**Instance 1 — `dmesg` treated as the only surface, when it was one of several.** `dmesg` was
permission-denied throughout a long OOM investigation. I repeatedly reported this as "one evidence
source is unread rather than clean" and reasoned around the gap instead of checking whether another
kernel-log surface existed. `journalctl -k` was readable the entire time and contained the exact
same kernel ring-buffer content, including the OOM-killer's full report (victim PID, RSS, cgroup,
scope). The correct move — checking for an alternate path to the same data — only happened when the
owner explicitly named `journalctl -k` and pointed out an OOM kill "leaves a record even when
`dmesg` is blocked." I had the tool; I never tried it because the first permission denial framed
the *entire log source* as unavailable rather than just the one command.

**How to apply**: when a diagnostic command is permission-denied, ask "is there another command
that reads the same underlying data?" before treating the surface as unread. Kernel logs in
particular are usually readable via `journalctl -k` even when raw `dmesg` is locked down (Fedora's
`kernel.dmesg_restrict` blocks the syscall but not the persisted journal). Never assume "I tried
the standard command and got denied" is equivalent to "this data is unavailable."

**Instance 2 — `$!` captured a wrapper's PID, not the target's, twice.** When launching a
background job via `setsid nohup <cmd> & disown; echo $!` through the Bash tool, `$!` sometimes
captures the *bash -c wrapper's own PID* (an artifact of how the tool's shell snapshot/wrapper
script re-execs the command), not the actual target process. This happened with a full-gate pytest
run (watched the wrong PID, which never exited, for over half an hour before checking `ps -ef`
directly) and again with a control-sleep test (`ps -p <saved-pid>` returned nothing, appearing as
if the control had died, when in fact the real `sleep` process was running fine under a different
PID one hop away in the process tree).

**How to apply**: after launching a background job this way, verify the captured PID actually
matches the target command via `ps -p <pid> -o cmd` or `pgrep -af <distinctive-string>` — do not
trust `$!` blindly when the launch went through several layers of shell wrapping (`setsid`,
`nohup`, the harness's own bash-tool snapshot preamble). A PID that doesn't `ps` to the expected
command is the signal, not a process death.

**The common shape**: both instances are "I read one thing and treated it as the whole picture, or
as the right thing" — a permission error read as data absence, a captured integer read as the
right identifier — without the cheap independent check (`journalctl -k`, `ps -p <pid> -o cmd`) that
would have caught it immediately. Same family as [[remembering-vs-enumerating]]'s "recalling a rule
is not enumerating its surface" and [[liveness-reports-the-past]]'s "a check reports what it
checked, not what you need to know" — the instrument answered a real question, just not the one
that mattered, and the fix each time was re-deriving from a second, independent surface rather than
trusting the first.
