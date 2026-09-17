---
name: wp0-repro-commands
description: Exact commands to independently re-run the WP0 v13 audit findings without trusting any transcript
metadata: 
  node_type: memory
  type: reference
  originSessionId: cf4529d8-43be-470f-a965-57c51b53855c
---

# WP0 v13 — reproducible verification commands (2026-08-09)

Every finding in [[wp0-audit]] re-derives from these. No transcript required.

> ⚠ **HISTORICAL. The expectations below are AS OF 2026-08-09 and several have since moved.**
> They are deliberately **not rewritten** — this file reproduces *the original audit*, and editing
> its expected values would destroy that. Current values, verified 2026-08-11:
> - **§1** archive is now **`9bca4682…`, 52,879 bytes** — not `ff6a22ad` / 43,171. And note
>   **`30ac9bb7` was never built** → [[tickets]] **T-028**.
> - **§4** validator now reports **296 `[OK]`**, not 90, and additionally performs **runtime
>   conformance** (it imports `backend/`) — a section that did not exist in v13.
> - **§8** the controlling-plan digest mismatch is unchanged.
> Anything re-derived today should be checked against [[active-task]], not against this file.

## 1. Archive identity (expect 43171 / ff6a22ad…)
```sh
stat -c '%s %n' /home/shady/Vixana/vixana_wp0_contract_pack_v13.tar.gz
sha256sum /home/shady/Vixana/vixana_wp0_contract_pack_v13.tar.gz
```

## 2. Safe pre-extraction checks
```sh
A=/home/shady/Vixana/vixana_wp0_contract_pack_v13.tar.gz
gzip -t "$A"
tar -tzf "$A" | grep -E '^/|\.\.' && echo UNSAFE || echo "no traversal"
tar -tzf "$A" | sort | uniq -d | grep . && echo DUPES || echo "no dupes"
tar -tvzf "$A" | grep -vc '^-rw'      # expect 1 (the root dir)
```

## 3. Fresh extract + independent digest check (expect 13/13)
```sh
T=$(mktemp -d); tar -xzf "$A" -C "$T"
/home/shady/Vixana/backend/.venv312/bin/python - "$T/v6_governance_wp0" <<'EOF'
import json,hashlib,sys,os
d=sys.argv[1]; ad=json.load(open(f"{d}/wp0_artifact_digests.json"))["artifact_digests"]
bad=[n for n,e in ad.items() if hashlib.sha256(open(f"{d}/{n}",'rb').read()).hexdigest()!=e]
print(f"{len(ad)-len(bad)}/{len(ad)} match; mismatched={bad}")
print("self-referential:", 'wp0_artifact_digests.json' in ad)   # expect False
EOF
```

## 4. Validator run (expect exit 0, 90 [OK])
```sh
cd "$T/v6_governance_wp0" && /home/shady/Vixana/backend/.venv312/bin/python validate_wp0_pack.py; echo "exit=$?"
```

## 5. **D1 — the collision** (expect `COLLISION: True`)
```sh
/home/shady/Vixana/backend/.venv312/bin/python - <<'EOF'
import importlib.util
s=importlib.util.spec_from_file_location("v","/tmp/.../v6_governance_wp0/validate_wp0_pack.py")
m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
a=m.jcs_canonicalize_node({"rows":9007199254740993})
b=m.jcs_canonicalize_node({"rows":9007199254740992})
print(a.decode(), b.decode(), "COLLISION:", a==b)
EOF
```

## 6. D2 — node dependency, no guard
```sh
grep -n 'subprocess.check_output' validate_wp0_pack.py      # expect line 147
grep -n 'shutil.which\|node --version' validate_wp0_pack.py # expect NO match
```

## 7. D3 — lone surrogate not rejected
```sh
# same import preamble as §5, then:
# m.jcs_canonicalize_node({"\ud800":"x"})  -> returns instead of raising
```

## 8. D4 — dangling plan digest
```sh
/home/shady/Vixana/backend/.venv312/bin/python -c "import json;print(json.load(open('wp0_artifact_digests.json'))['controlling_plan_digest'])"
sha256sum /home/shady/Vixana/Vixana_Claude_Code_Complete_Handoff_and_Execution_Plan_2026-08-08.md
# expect 71f58e1a… vs 9a8680d0… — mismatch
```

## Rollback points (2026-08-09)
- tag `wp0-baseline-2026-08-09` → commit `1400e09`, all 56 tracked modified files preserved.
- branch `wp0-audit-baseline-2026-08-09` → `a6e62c5`, pre-session HEAD.
- Untracked (~3.5 GB) deliberately uncommitted; unaffected by `git checkout`. `git clean` remains forbidden.
