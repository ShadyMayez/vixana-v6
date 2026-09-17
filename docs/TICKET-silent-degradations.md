# TICKET — silent degradations found in the first real production run (open)

**Found:** 2026-08-15, during the acceptance run for the runnable-production package.
**Status:** OPEN. Found live, ticketed live, not fixed.

---

## S-1 — the sanctioned creation point is the only DOCUMENTED path, not the only POSSIBLE one

> `require_initialised_custody()` is enforced by **the runner**
> (`backend/run_v5_production.py`). A caller importing `V5Pipeline` directly with fresh paths
> still gets a key **silently minted** by `signer._private_key()` (`signer.py:126-129`).

⛔ **Stated in ceiling form because this package will otherwise be read as more than it is.**
A-0b is closed — production can start V5, verified by a real run past line 230 with no pytest.
**What is not closed is that key creation is a default rather than a boundary.**

**Same family as `VIXANA_ALLOW_UNGOVERNED`**, and it inherits A2/C2b for the same reason: a
boundary enforced by convention at one entry point is not enforced by the OS or by the type
system, and any caller that skips the entry point skips the boundary.

**Cost of closing it:** an explicit creation flag in `signer.py` so `_private_key()` refuses to
mint unless the caller passes it. Every fixture relying on auto-creation would regress — the
autouse `conftest` fixture sets paths and lets the first `sign_payload` mint. **A real package
with a real cost. Scope it as one; do not absorb it.**

---

## S-2 — `sentence_transformers` absent; retrieval silently degrades to metadata matching

Observed live:

```
[VixanaEmbedder] SentenceTransformer encoding failed: No module named
'sentence_transformers'. Fallback to metadata matching.
```

**Derived — the degradation is invisible to everything except stdout:**

`VixanaEmbedder.embed_text` (`backend/memory/embedder.py:24-33`) catches **every** exception,
emits `logger.warning`, and returns `None`. It sets no flag, no field, no receipt.

Callers receive only the `None`:

| caller | handling |
|---|---|
| `memory_manager.py:51` | passes `embedding` straight into the `runs` insert |
| `memory_manager.py:146-148` | `if embedding is not None:` → similarity query; else `matched_runs` stays `[]` |
| `skills/skill_match_agent.py:17` | module-level `_GLOBAL_EMBEDDER` |

> ⛔ **`matched_runs == []` from a degraded embedder is INDISTINGUISHABLE from
> `matched_runs == []` because no similar run exists.** One means "retrieval is broken", the
> other means "retrieval worked and found nothing". Nothing downstream can tell them apart.

**This is a `missing_evidence` gap, not merely a missing package.** The agent receives worse
evidence and **nothing reports it** — not to the agent, not to any evidence bundle, not to the
run summary. It is exactly the shape Stage D6 exists to catch, found before D6 ran.

⛔ **Two separate defects, and installing the package fixes only one:**
1. the dependency is absent — an environment fact;
2. **its absence is unobservable** — a design fact, which persists after installation and would
   hide the *next* embedding failure (network, model load, OOM) just as silently.

Fixing (1) without (2) removes today's symptom and leaves the mechanism.

---

## S-3 — model routing spends ~60s before the first useful agent call

Observed live: `phi4-mini` warmup timed out twice at 20.0s, was cached to `UNAVAILABLE_MODELS`,
the brain swapped to `qwen3:4b-q4_K_M`, evicted, then **swapped back to `phi4-mini` later in the
same run** (`00:44:37`) and warmed it again for 14.0s.

**Belongs to Stage E's "search budget spent badly" component.** Not measured as a fraction of
total runtime yet — **mechanism, not evidence of impact.**
