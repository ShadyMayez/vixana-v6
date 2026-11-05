"""Stage 0.5 semantic feature proposals for the LLM attribution experiment (RESEARCH_ONLY).

The LLM receives schema metadata only — column names, value types and category
levels seen in the training partition — never rows, targets or held-out data.
It must answer in a closed operator grammar; anything else is discarded.
Controls: random proposals from the same grammar, and the same LLM prompt with
obfuscated column names. One cached LLM call per (dataset, arm).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import time
import urllib.request
from pathlib import Path
from typing import Any

OPS_BINARY = ("ratio", "product", "diff", "sum")
OPS_UNARY = ("log1p",)
OPS_GROUP = ("group_mean",)
MAX_PROPOSALS = 8
OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_MODEL = "qwen3.5:4b"
PROMPT_VERSION = "vixana-stage0.5-feature-proposals/1"
LLM_CPU_THREADS = 1  # the Ollama service cannot be CPU-pinned; keep its CPU share minimal


def _wait_for_quiet_budgeted_cells(poll: float = 15.0) -> None:
    """Never run an LLM call while a time-budgeted benchmark cell (FLAML/AutoGluon) is executing."""
    import subprocess
    while subprocess.run(["pgrep", "-f", "tools.research.child (flaml|autogluon)"], capture_output=True).returncode == 0:
        time.sleep(poll)


def _model_digest(model: str) -> str | None:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=10) as resp:
            tags = json.loads(resp.read())["models"]
        return next((m["digest"] for m in tags if m["name"] == model), None)
    except Exception:
        return None

PROMPT = """You are helping an AutoML system engineer features for a tabular prediction task.
Dataset: {dataset}
Prediction target: {target} ({task})
Columns (name: type [levels]):
{columns}

Propose up to {k} new features that a domain expert would expect to be predictive.
Use ONLY these operations on the listed column names:
  ratio(a,b) product(a,b) diff(a,b) sum(a,b)  -- a,b numeric
  log1p(a)                                     -- a numeric, non-negative
  group_mean(a,g)                              -- mean of numeric a within category g
Answer with JSON only: {{"features": [{{"op": "...", "a": "...", "b": "..." or null, "g": "..." or null, "why": "..."}}]}}"""


def schema(train_features: dict[str, list[Any]], max_levels: int = 8) -> list[dict[str, Any]]:
    out = []
    for name in sorted(train_features):
        values = [v for v in train_features[name] if v is not None]
        if values and all(isinstance(v, str) for v in values):
            levels = sorted(set(values))
            out.append({"name": name, "type": "categorical", "levels": levels[:max_levels], "n_levels": len(levels)})
        else:
            out.append({"name": name, "type": "numeric", "nonnegative": bool(values) and min(values) >= 0})
    return out


def _render(cols: list[dict[str, Any]]) -> str:
    lines = []
    for c in cols:
        if c["type"] == "categorical":
            more = "" if c["n_levels"] <= len(c["levels"]) else f", ... ({c['n_levels']} levels)"
            lines.append(f"  {c['name']}: categorical [{', '.join(c['levels'])}{more}]")
        else:
            lines.append(f"  {c['name']}: numeric{' (>=0)' if c['nonnegative'] else ''}")
    return "\n".join(lines)


def validate(proposals: list[Any], cols: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keep only well-formed grammar terms over real columns; deduplicate."""
    numeric = {c["name"] for c in cols if c["type"] == "numeric"}
    nonneg = {c["name"] for c in cols if c["type"] == "numeric" and c["nonnegative"]}
    cats = {c["name"] for c in cols if c["type"] == "categorical"}
    seen, out = set(), []
    for p in proposals if isinstance(proposals, list) else []:
        if not isinstance(p, dict):
            continue
        op, a, b, g = p.get("op"), p.get("a"), p.get("b"), p.get("g")
        if op in OPS_BINARY and a in numeric and b in numeric and a != b:
            term = {"op": op, "a": a, "b": b}
        elif op in OPS_UNARY and a in nonneg:
            term = {"op": op, "a": a}
        elif op in OPS_GROUP and a in numeric and g in cats:
            term = {"op": op, "a": a, "g": g}
        else:
            continue
        key = json.dumps(term, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(term)
    return out[:MAX_PROPOSALS]


def random_proposals(cols: list[dict[str, Any]], k: int, seed: int) -> list[dict[str, Any]]:
    """Matched control: k terms drawn uniformly from the same grammar and columns."""
    rng = random.Random(seed)
    numeric = [c["name"] for c in cols if c["type"] == "numeric"]
    nonneg = [c["name"] for c in cols if c["type"] == "numeric" and c["nonnegative"]]
    cats = [c["name"] for c in cols if c["type"] == "categorical"]
    pool: list[dict[str, Any]] = []
    for a in numeric:
        for b in numeric:
            if a != b:
                pool += [{"op": op, "a": a, "b": b} for op in OPS_BINARY]
        pool += [{"op": "group_mean", "a": a, "g": g} for g in cats]
    pool += [{"op": "log1p", "a": a} for a in nonneg]
    rng.shuffle(pool)
    return validate(pool, cols)[:k]


def llm_proposals(*, dataset: str, target: str, task: str, cols: list[dict[str, Any]], obfuscate: bool,
                  model: str, cache_dir: Path, seed: int = 0) -> dict[str, Any]:
    """One Ollama call (cached on disk). Obfuscated arm renames columns f1..fn and maps answers back."""
    mapping = {c["name"]: (f"f{i + 1}" if obfuscate else c["name"]) for i, c in enumerate(cols)}
    shown = [{**c, "name": mapping[c["name"]],
              **({"levels": [f"L{j + 1}" for j in range(len(c["levels"]))]} if obfuscate and c["type"] == "categorical" else {})}
             for c in cols]
    prompt = PROMPT.format(dataset="(withheld)" if obfuscate else dataset, target="(withheld)" if obfuscate else target,
                           task=task, columns=_render(shown), k=MAX_PROPOSALS)
    key = hashlib.sha256(json.dumps([PROMPT_VERSION, model, prompt, seed]).encode()).hexdigest()
    cache = cache_dir / f"{key}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    options = {"temperature": 0.0, "seed": seed, "num_predict": 1200, "num_thread": LLM_CPU_THREADS}
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "format": "json", "think": False,
                       "options": options}).encode()
    _wait_for_quiet_budgeted_cells()
    t0 = time.perf_counter()
    req = urllib.request.Request(OLLAMA_URL, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as resp:
        raw = json.loads(resp.read())
    latency = time.perf_counter() - t0
    text = raw.get("response", "")
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        parsed = json.loads(m.group(0)) if m else {}
    inverse = {v: k for k, v in mapping.items()}
    rows = parsed.get("features", []) if isinstance(parsed, dict) else []
    remapped = [{**p, **{f: inverse.get(p.get(f), p.get(f)) for f in ("a", "b", "g")}} for p in rows if isinstance(p, dict)]
    valid = validate(remapped, cols)
    record = {"prompt_version": PROMPT_VERSION, "model": model, "ollama_options": options,
              "model_digest": _model_digest(model), "obfuscated": obfuscate, "prompt_sha256":
              hashlib.sha256(prompt.encode()).hexdigest(), "prompt": prompt, "raw_response": text,
              "latency_seconds": latency, "prompt_tokens": raw.get("prompt_eval_count"),
              "completion_tokens": raw.get("eval_count"), "proposed": len(rows), "valid": valid}
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(record, indent=2))
    return record


def proposals_for(arm: str, *, dataset: str, target: str, task: str, train_features: dict[str, list[Any]],
                  seed: int, cache_dir: Path, model: str = DEFAULT_MODEL) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Proposals for one experimental arm plus a provenance record (prompt/response kept in the cache file)."""
    cols = schema(train_features)
    if arm == "none":
        return [], {"arm": arm}
    named = llm_proposals(dataset=dataset, target=target, task=task, cols=cols, obfuscate=False, model=model,
                          cache_dir=cache_dir)
    if arm == "llm":
        rec = named
    elif arm == "llm_obfuscated":
        rec = llm_proposals(dataset=dataset, target=target, task=task, cols=cols, obfuscate=True, model=model,
                            cache_dir=cache_dir)
    elif arm == "random":  # matched count to the named-LLM arm
        terms = random_proposals(cols, len(named["valid"]), seed)
        return terms, {"arm": arm, "k": len(terms), "matched_to_llm_valid": len(named["valid"]), "seed": seed}
    else:
        raise ValueError(arm)
    meta = {k: rec[k] for k in ("model", "prompt_version", "prompt_sha256", "latency_seconds", "prompt_tokens",
                                 "completion_tokens", "proposed", "obfuscated")}
    return list(rec["valid"]), {"arm": arm, "k": len(rec["valid"]), **meta}
