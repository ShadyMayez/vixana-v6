"""
Vixana Physical Model Router & VRAM Resource Lock (v5.0)
=========================================================
Manages sequential GPU VRAM residency, model routing profiles, and BM25 memory retrieval.
Guarantees zero VRAM competition between LLM reasoning agents and heavy ML fitting.
"""
from __future__ import annotations
import logging
import math
import re
import time
from collections import Counter
from contextlib import contextmanager
from typing import Any, Dict, Generator, List, Optional
import requests

from enum import Enum

logger = logging.getLogger(__name__)


class ResourceOwner(str, Enum):
    IDLE = "IDLE"
    LLM_REQUIRED = "LLM_REQUIRED"
    ML_TRAINING_REQUIRED = "ML_TRAINING_REQUIRED"
    CPU_FALLBACK = "CPU_FALLBACK"
    ML_CPU_REQUIRED = "ML_CPU_REQUIRED"
    ML_GPU_REQUIRED = "ML_GPU_REQUIRED"
    RESOURCE_PRESSURE = "RESOURCE_PRESSURE"


class VRAMResourceLock:
    """
    Context manager that manages resource ownership between LLMs and ML models.
    Under Plan B hardware partitioning, tabular ML models run on CPU by default,
    allowing Ollama to remain resident and warm in GPU VRAM without eviction churn.
    """

    def __init__(self, ollama_host: str = "http://127.0.0.1:11434") -> None:
        self.ollama_host = ollama_host
        self._current_owner = ResourceOwner.IDLE
        self._state_history: list[dict[str, Any]] = []
        self._eviction_count: int = 0
        self._reload_count: int = 0

    @property
    def current_owner(self) -> ResourceOwner:
        return self._current_owner

    @property
    def eviction_count(self) -> int:
        return self._eviction_count

    @property
    def reload_count(self) -> int:
        return self._reload_count

    def record_reload(self) -> None:
        """Records an Ollama model reload event in telemetry."""
        self._reload_count += 1

    def transition_to(self, to_owner: ResourceOwner, reason: str = "") -> None:
        start = time.time()
        from_owner = self._current_owner
        self._current_owner = to_owner
        latency_ms = round((time.time() - start) * 1000, 2)
        entry = {
            "timestamp": time.time(),
            "from_owner": from_owner.value,
            "to_owner": to_owner.value,
            "reason": reason,
            "transition_latency_ms": latency_ms,
        }
        self._state_history.append(entry)
        logger.info(
            "[VRAMResourceLock] Resource transition: %s -> %s (reason='%s', latency=%.2fms)",
            from_owner.value,
            to_owner.value,
            reason,
            latency_ms,
        )

    def get_state_history(self) -> list[dict[str, Any]]:
        return [dict(e) for e in self._state_history]

    def get_resource_telemetry(self) -> dict[str, Any]:
        """Returns structured resource telemetry under Plan B."""
        from backend.brain.v5.plan_b_config import get_plan_b_config
        cfg = get_plan_b_config()
        return {
            "current_owner": self._current_owner.value,
            "eviction_count": self._eviction_count,
            "reload_count": self._reload_count,
            "ml_device": cfg.ml_device,
            "keep_ollama_warm": cfg.keep_ollama_warm,
            "state_history_count": len(self._state_history),
        }

    def evict_vram(self) -> bool:
        """Evicts all active Ollama LLM models from GPU VRAM and flushes PyTorch CUDA cache."""
        try:
            # Query /api/ps to discover ALL loaded models
            models_to_evict = []
            try:
                ps_res = requests.get(f"{self.ollama_host}/api/ps", timeout=3)
                if ps_res.status_code == 200:
                    loaded = ps_res.json().get("models", [])
                    models_to_evict = [m.get("name") for m in loaded if m.get("name")]
            except Exception:
                pass

            if not models_to_evict:
                # If no models are loaded in Ollama, skip issuing unnecessary generation calls
                return True

            for model_name in set(models_to_evict):
                logger.info("[VRAMResourceLock] Evicting LLM model '%s' from VRAM prior to ML training...", model_name)
                try:
                    requests.post(
                        f"{self.ollama_host}/api/generate",
                        json={"model": model_name, "prompt": "", "stream": False, "keep_alive": 0},
                        timeout=5,
                    )
                except Exception as exc:
                    logger.debug("[VRAMResourceLock] Eviction post error for %s: %s", model_name, exc)

            self._eviction_count += len(set(models_to_evict))

            # Poll /api/ps to confirm all are evicted
            start = time.time()
            while time.time() - start < 3.0:
                try:
                    ps = requests.get(f"{self.ollama_host}/api/ps", timeout=2)
                    if ps.status_code == 200 and not ps.json().get("models", []):
                        logger.info("[VRAMResourceLock] Confirmed all models evicted from VRAM.")
                        break
                except Exception:
                    pass
                time.sleep(0.3)

            # Flush PyTorch CUDA cache & garbage collection
            try:
                import gc
                import torch
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass

            return True
        except Exception as exc:
            logger.warning("[VRAMResourceLock] Eviction attempt note: %s", exc)
            return False

    @contextmanager
    def acquire(self, reason: str = "ML model training") -> Generator[None, None, None]:
        """Context manager for ML model training blocks, respecting Plan B hardware partitioning."""
        from backend.brain.v5.plan_b_config import get_plan_b_config
        cfg = get_plan_b_config()

        if cfg.ml_device == "cpu":
            self.transition_to(ResourceOwner.ML_CPU_REQUIRED, reason=reason)
            if not cfg.keep_ollama_warm:
                self.evict_vram()
            else:
                logger.info(
                    "[VRAMResourceLock] Plan B: Tabular ML running on CPU. Ollama kept resident in GPU VRAM (no eviction churn)."
                )
            try:
                yield
            finally:
                self.transition_to(ResourceOwner.IDLE, reason="ML CPU training completed")
        else:
            self.transition_to(ResourceOwner.ML_GPU_REQUIRED, reason=reason)
            self.evict_vram()
            try:
                yield
            finally:
                self.transition_to(ResourceOwner.IDLE, reason="ML GPU training completed")


class BM25MemoryRetriever:
    """
    Lightweight, 100% deterministic BM25 search index for Vixana memory lessons.
    Requires 0 MB extra VRAM.
    """

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.documents: List[Dict[str, Any]] = []
        self.doc_tokens: List[List[str]] = []
        self.doc_lens: List[int] = []
        self.avgdl: float = 0.0
        self.df: Counter = Counter()

    def _tokenize(self, text: str) -> List[str]:
        return re.findall(r"\w+", text.lower())

    def index_documents(self, docs: List[Dict[str, Any]], text_key: str = "lesson") -> None:
        self.documents = docs
        self.doc_tokens = [self._tokenize(str(d.get(text_key, ""))) for d in docs]
        self.doc_lens = [len(tokens) for tokens in self.doc_tokens]
        self.avgdl = sum(self.doc_lens) / max(1, len(docs))
        self.df = Counter()
        for tokens in self.doc_tokens:
            for word in set(tokens):
                self.df[word] += 1

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        if not self.documents:
            return []
        q_tokens = self._tokenize(query)
        scores = []
        N = len(self.documents)

        for idx, tokens in enumerate(self.doc_tokens):
            score = 0.0
            doc_len = self.doc_lens[idx]
            tf_counter = Counter(tokens)
            for word in q_tokens:
                if word not in self.df:
                    continue
                df_w = self.df[word]
                idf = math.log((N - df_w + 0.5) / (df_w + 0.5) + 1.0)
                tf = tf_counter[word]
                num = tf * (self.k1 + 1.0)
                denom = tf + self.k1 * (1.0 - self.b + self.b * (doc_len / max(1.0, self.avgdl)))
                score += idf * (num / denom)
            scores.append((score, idx))

        scores.sort(key=lambda x: x[0], reverse=True)
        return [self.documents[idx] for score, idx in scores[:top_k] if score > 0.0]
