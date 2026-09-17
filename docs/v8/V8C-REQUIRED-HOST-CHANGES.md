# V-8c — the exact host changes required to close M-5/M-6/M-7

⛔ **NONE OF THIS IS APPLIED.** No user created, no ownership changed, no service
started, no process launched as another identity, no `sudo` invoked. This is the
report you asked for before anything touches the host.

Attack frozen RED **0 PASSED / 2 FAILED / 6 NOT_EXERCISED** at `docs/v8/v8c_os_isolation_attack.py`.

## ⛔ The finding that reorders the work

The agent runs as **uid 1000 (`shady`), which is in `wheel` and has sudo.**

> **Giving the signer its own identity changes nothing while the agent can sudo.**
> An agent that can run `sudo cat` reads any key on the host regardless of who owns it.

So the smallest real boundary requires the **agent to lose privilege**, not merely the
signer to gain an identity. A package that creates `vixana-custody`, moves the key, and
leaves the agent in `wheel` has moved the ceiling by exactly zero. That is check I-4,
and it is the one I would not ship without.

**This is a decision about how you run this project, not a code change.** It is the
first thing that needs your ruling.

## Measured host state

| fact | value |
|---|---|
| agent identity | uid 1000 `shady`, groups `shady`, **`wheel`**, `ollama` |
| `vixana-custody` / `vixana-agent` | **neither exists** |
| key | `/home/shady/.vixana/governance/signing.key` — `0600`, owned by `shady`, 32 bytes |
| registry | `/home/shady/.vixana/governance/trusted-keys.json` — `0600`, owned by `shady` |
| custody directory | `/home/shady/.vixana/governance` — **`0755`**, owned by `shady` |
| SELinux | `unconfined_t` — will not constrain this by default |
| available | `setfacl`, `systemctl`, btrfs with `seclabel`, `sudo` |

⛔ The key currently lives **under the agent's own home directory**. No ownership change
alone fixes that: a custody identity owning a file inside `/home/shady` is still inside a
tree the agent controls. The material has to move off the agent's home.

## The smallest boundary that actually closes M-5/M-6/M-7

Seven changes. Each maps to a check.

**1. Create a custody identity — no login, no shell.** *(I-1)*
```
useradd --system --no-create-home --shell /usr/sbin/nologin vixana-custody
```

**2. Create a de-privileged agent identity, or remove the agent from `wheel`.** *(I-4)*
The agent must not be in `wheel`/`sudo`/`admin` and must not be uid 0. Either run the
pipeline as a new `vixana-agent` system user, or take `shady` out of `wheel` — the second
affects your daily login and is probably not what you want.

**3. Move custody material off the agent's home.** *(I-2)*
```
install -d -o vixana-custody -g vixana-custody -m 0700 /var/lib/vixana-custody
mv  ~/.vixana/governance/{signing.key,trusted-keys.json}  /var/lib/vixana-custody/
chown vixana-custody:vixana-custody /var/lib/vixana-custody/*
chmod 0600 /var/lib/vixana-custody/*
```
The `0700` **directory** is what makes the `0600` file mode mean anything — today the
containing directory is `0755`.

**4. Run the signer as `vixana-custody`, socket-only.** *(I-1, I-5)*
A systemd unit with `User=vixana-custody`, `RuntimeDirectory=vixana-custody`
(`0750`, group `vixana-clients`), socket `0660`. The agent identity joins
`vixana-clients` and so may **connect**, never **read the key**.

**5. Narrow the IPC grammar to a closed verb set.** *(I-5)*
Currently I-5 fails as `NO CLOSED VERB SET` — the request grammar could not be derived
from `custody_service.py`, and an underivable grammar is *unresolved*, not *narrow*. The
service must accept a fixed set of verbs over **service-side material only**: no
`key_path`, no `registry_path`, no code, no module name from the caller.

**6. Owner-controlled provisioning.** *(I-6)*
`provision_signing_material()` runs as `root` or `vixana-custody` only, via a separate
unit or a one-shot the agent identity cannot start. Under change 3 the agent gets
`EACCES` on the directory, which is what makes I-6 a kernel denial rather than a policy.

**7. Pin the trust root; forbid silent re-bootstrap.** *(I-7)*
`/etc/vixana/custody-topology.json`, owner-written, declaring `agent_user`,
`custody_user`, `key_path`, `registry_path`, `socket_path` and **`expected_key_id`**.
The service must fail closed on a missing key rather than provision, and the registry
must hold exactly one root — the pinned one.

⛔ Without the pin, a service that restarted with a *different* key is
indistinguishable from one that restarted correctly. This project already shipped the
generate-on-absence bug once; on a restart path it would reopen the boundary every time
something crashed, and silently.

## What the attack cannot tell you from here

I-3, I-4 and I-6 report `NOT_EXERCISED` and **must be run as the agent identity**. Run
as the owner they would test the owner and pass for the wrong reason — the same
false-green shape M-7 hit. The acceptance run has to be executed as `vixana-agent`,
never as `shady`.

## Order of operations, if you approve

Change **2** first. It is the one that decides whether the rest is a boundary or a
decoration, and it is the only one that changes how you use this machine.

⛔ Module or package relocation remains forbidden as evidence of isolation. V-8 already
ran the custody service as a separate **process** over AF_UNIX with an HMAC token, and
M-5/M-6/M-7 still failed — because that process ran as the **same uid**.

---

# Step 2 preparation — two blockers found that change the plan

⛔ **Still nothing applied.** Scripts written and syntax-checked; neither executed.
`sudo` requires your password, which is correct — an agent that could run the migration
could write itself into the trust root, which is what V-8c exists to prevent.

## ⛔ Blocker 1 — `/home/shady` is `0700`, so the project MUST move

`drwx------ shady /home/shady`

No other uid can **traverse** into your home at all. `/home/shady/Vixana` being `0755`
is irrelevant — `vixana-agent` cannot reach it. This confirms your own instruction and
makes it mandatory rather than tidy: the project has to live outside your home.

**Cost: 16G.** `backend/` 7.3G, `vendor-reference/` 4.0G, `test/` 1.7G,
`external_research/` 1.5G. 213G free on `/`, so space is not the problem — time and
care are. Only 1337 files are git-tracked; the bulk is venv, data and vendored
reference material.

## ⛔ Blocker 2 — the venv interpreter is INSIDE the 0700 home

```
pyvenv.cfg home = /home/shady/.local/share/uv/python/cpython-3.12-linux-x86_64-gnu/bin
```

`backend/.venv312/bin/python` resolves into `~/.local/share/uv/`. Moving the project
does **not** fix this: `vixana-agent` still cannot reach the interpreter, so the venv
must be **rebuilt** at `/srv/vixana` against a system-reachable Python. Copying the venv
directory will produce a venv that cannot start, and the failure will look like a
migration bug rather than a path problem.

## Artifacts, written and not run

| file | |
|---|---|
| `v8c_preflight.py` | unprivileged checks — run before migrating |
| `v8c_migrate.sh` | the privileged migration. **Read it before running it.** |
| `v8c_rollback.sh` | removes everything the migration creates |
| `vixana-custody.service` | systemd unit, `User=vixana-custody`, socket `0750` group `vixana-clients` |
| `custody-topology.json.template` | owner-written, `expected_key_id` deliberately unset |

## Decisions built into the script you should check

- **`Restart=no`.** The signer fails closed on a missing key. `Restart=on-failure` would
  turn that terminal refusal into a restart loop and hide it — and a restart path that
  hides a missing key is one edit away from re-provisioning one. I-7 exists for this.
- **The key is COPIED, never moved**, per your step 3. Nothing is deleted; the final
  `shred` of the old key is listed as a manual step *after* the probes pass.
- **`vixana-custody` is removed from `vixana-clients`** if present. The signer must not
  be a client of itself.
- **The script aborts** if either new identity lands in `wheel`/`sudo`/`admin`.
- **Rollback shreds the copied key** rather than unlinking it. A rollback that leaves
  private material in a directory it is deleting has moved the key, not removed it.
- **`expected_key_id` ships unset**, so I-7 fails until you pin it by hand. That is
  deliberate: an agent-chosen trust root is not a pinned trust root.

## What I did not automate, on purpose

The `rsync`, the venv rebuild, reading the key id, pinning it, starting the service, and
running the acceptance probes as `vixana-agent`. Each either needs your judgement or is
the step where an error would be silent.
