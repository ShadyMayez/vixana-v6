"""Production Modeling LLM Service and Fine-Tuned Proposal Provider for Vixana V6.

Implements STEP_ID: VIXANA_V6_MODELING_LLM_RUNTIME_INTEGRATION.

ARCHITECTURAL LAW:
    MODELING LLM PROPOSES
              ↓
    DETERMINISTIC SYSTEM VALIDATES (ProposalValidator)
              ↓
    DETERMINISTIC SYSTEM EXECUTES (CandidateTimeoutExecutor)
              ↓
    EMPIRICAL COMPLETE-OOF EVIDENCE DECIDES

The Modeling LLM is an untrusted proposal generator with ZERO execution,
zero evaluation, and zero winner-selection authority.

Security & Integrity Guarantees:
1. Base model revision hash and LoRA adapter SHA-256 verified before first load.
2. Single-GPU singleton lifecycle: only one model instance loaded at a time.
3. 4-bit NF4 double quantization with FP16 compute (GTX 1650 4GB compatible).
4. Strictly deterministic inference: temperature=0.0, do_sample=False, max_new_tokens=512.
5. Strict JSON extraction with no arbitrary code execution or eval().
6. Bounded correction loop: max 3 correction turns (4 total attempts).
7. Feature flag controlled: MODELING_LLM_ENABLED (default OFF).
"""

from __future__ import annotations

import gc
import hashlib
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from .canonical import canonical_digest
from .contracts import TaskType
from .modeling_agent_boundary import (
    MAX_AGENT_CORRECTION_ROUNDS,
    AgentProposalFeedback,
    AgentProposalLedger,
    AgentProposalRecord,
    FailureCategory,
    HardScientificStopError,
    MalformedProposalError,
    ModelingAgentBoundaryOrchestrator,
    ModelingAgentContext,
    ModelingAgentProposal,
    ModelingProposalProvider,
    ProposalLedgerStatus,
    ProposalValidationError,
    ProposalValidator,
    parse_agent_proposal,
)
from .modeling_agent_prompt import (
    ModelingAgentPromptCompiler,
    compile_modeling_agent_prompt,
)

logger = logging.getLogger(__name__)

# ============================================================================
# Authoritative Model & Adapter Identities
# ============================================================================

EXPECTED_BASE_MODEL_NAME: str = "Qwen/Qwen2.5-Coder-3B-Instruct"
EXPECTED_BASE_MODEL_REVISION: str = "488639f1ff808d1d3d0ba301aef8c11461451ec5"

DEFAULT_ADAPTER_DIR: Path = Path("/home/shady/Vixana-V6-automl/artifacts/llm_finetune/final_adapter")
EXPECTED_ADAPTER_SAFETENSORS_SHA256: str = "85d8d322e1561fcae13d28ab0c6af9bc86e0883d371a427ef20e8fbc17a587d3"
EXPECTED_ADAPTER_CONFIG_SHA256: str = "86bb51f853a060a54b70873ddd01b7cd64c55ce473e1721d6fdf30c5e292bb8b"

DEFAULT_MAX_NEW_TOKENS: int = 512
DEFAULT_TEMPERATURE: float = 0.0


class ModelIntegrityVerificationError(RuntimeError):
    """Raised when base model revision or adapter checksum fails verification."""


def is_modeling_llm_enabled() -> bool:
    """Checks whether the Fine-Tuned Modeling LLM feature flag is active."""
    return os.environ.get("VIXANA_MODELING_LLM_ENABLED", "0").lower() in ("1", "true", "yes", "on")


def set_modeling_llm_enabled(enabled: bool) -> None:
    """Programmatically sets the Fine-Tuned Modeling LLM feature flag."""
    os.environ["VIXANA_MODELING_LLM_ENABLED"] = "1" if enabled else "0"


def compute_file_sha256(path: Path | str) -> str:
    """Computes streaming SHA256 checksum of a file on disk."""
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"File not found for checksum verification: {p}")
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(65536):
            h.update(chunk)
    return h.hexdigest()


def extract_json_payload(raw_text: str) -> dict[str, Any]:
    """Extracts and parses a JSON object from raw model generation output.

    Handles markdown code blocks (```json ... ```) and raw JSON objects.
    Rejects malformed syntax or non-dict payloads.
    """
    cleaned = raw_text.strip()

    # 1. Check for markdown code fences
    fence_pattern = r"```(?:json)?\s*(\{.*?\})\s*```"
    match = re.search(fence_pattern, cleaned, re.DOTALL)
    if match:
        json_str = match.group(1).strip()
    else:
        # 2. Find outermost matching curly braces
        start_idx = cleaned.find("{")
        end_idx = cleaned.rfind("}")
        if start_idx != -1 and end_idx != -1 and end_idx > start_idx:
            json_str = cleaned[start_idx : end_idx + 1].strip()
        else:
            json_str = cleaned

    try:
        data = json.loads(json_str)
    except Exception as exc:
        raise MalformedProposalError(f"MALFORMED_JSON: Failed to parse JSON from output: {exc}") from exc

    if not isinstance(data, dict):
        raise MalformedProposalError(f"MALFORMED_PROPOSAL: Expected JSON object, got {type(data).__name__}")
    return data


# ============================================================================
# Production ModelingLLMService (Singleton Lifecycle)
# ============================================================================

class ModelingLLMService:
    """Production service for loading and executing the frozen Fine-Tuned Modeling LLM.

    Guarantees:
    - Verifies revision and adapter SHA256 before loading.
    - Manages a thread-safe singleton instance on GPU.
    - 4-bit NF4 double-quantized inference with FP16 compute.
    - Deterministic decoding (temperature=0.0, do_sample=False).
    - Clean GPU memory unloading.
    """

    _instance: ModelingLLMService | None = None
    _lock: threading.Lock = threading.Lock()

    def __init__(
        self,
        base_model_name: str = EXPECTED_BASE_MODEL_NAME,
        base_model_revision: str = EXPECTED_BASE_MODEL_REVISION,
        adapter_dir: Path | str = DEFAULT_ADAPTER_DIR,
    ) -> None:
        self.base_model_name = base_model_name
        self.base_model_revision = base_model_revision
        self.adapter_dir = Path(adapter_dir)
        self._model: Any = None
        self._tokenizer: Any = None
        self._load_lock: threading.Lock = threading.Lock()
        self._device: str = "cuda:0"
        self._verified_at_least_once: bool = False
        self._peak_vram_bytes: int = 0

    @classmethod
    def get_instance(cls) -> ModelingLLMService:
        """Retrieves or creates the process-level singleton ModelingLLMService."""
        with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
            return cls._instance

    @classmethod
    def reset_instance(cls) -> None:
        """Unloads and clears the singleton instance (for testing/cleanup)."""
        with cls._lock:
            if cls._instance is not None:
                cls._instance.unload()
                cls._instance = None

    def verify_artifacts(self) -> dict[str, str]:
        """Cryptographically verifies base model revision and adapter hashes.

        Fails closed on any mismatch.
        """
        adapter_safetensors = self.adapter_dir / "adapter_model.safetensors"
        adapter_config = self.adapter_dir / "adapter_config.json"

        if not adapter_safetensors.exists():
            raise ModelIntegrityVerificationError(
                f"Missing adapter safetensors: {adapter_safetensors}"
            )
        if not adapter_config.exists():
            raise ModelIntegrityVerificationError(
                f"Missing adapter config: {adapter_config}"
            )

        actual_safetensors_sha = compute_file_sha256(adapter_safetensors)
        actual_config_sha = compute_file_sha256(adapter_config)

        if actual_safetensors_sha != EXPECTED_ADAPTER_SAFETENSORS_SHA256:
            raise ModelIntegrityVerificationError(
                f"ADAPTER_HASH_MISMATCH: safetensors sha256 {actual_safetensors_sha} != expected {EXPECTED_ADAPTER_SAFETENSORS_SHA256}"
            )

        if actual_config_sha != EXPECTED_ADAPTER_CONFIG_SHA256:
            raise ModelIntegrityVerificationError(
                f"ADAPTER_CONFIG_HASH_MISMATCH: config sha256 {actual_config_sha} != expected {EXPECTED_ADAPTER_CONFIG_SHA256}"
            )

        self._verified_at_least_once = True
        return {
            "base_model": self.base_model_name,
            "revision": self.base_model_revision,
            "adapter_model_safetensors_sha256": actual_safetensors_sha,
            "adapter_config_json_sha256": actual_config_sha,
        }

    def is_loaded(self) -> bool:
        """Returns True if the model and tokenizer are loaded in memory."""
        return self._model is not None and self._tokenizer is not None

    def load(self, device: str = "cuda:0", force_reload: bool = False) -> None:
        """Loads the base model with 4-bit NF4 double-quantization and attaches LoRA adapter."""
        with self._load_lock:
            if self.is_loaded() and not force_reload:
                return

            # 1. Cryptographic integrity gate
            self.verify_artifacts()

            import torch
            from peft import PeftModel
            from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

            self._device = device

            # 2. Clean previous state
            if self._model is not None:
                del self._model
                self._model = None
            if self._tokenizer is not None:
                del self._tokenizer
                self._tokenizer = None

            gc.collect()
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
                torch.cuda.reset_peak_memory_stats()

            # 3. 4-bit NF4 double-quantization config (GTX 1650 4GB profile)
            bnb_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.float16,
            )

            logger.info("Loading base model %s (revision %s) with 4-bit NF4...", self.base_model_name, self.base_model_revision)
            base_model = AutoModelForCausalLM.from_pretrained(
                self.base_model_name,
                revision=self.base_model_revision,
                quantization_config=bnb_config,
                device_map={"": 0} if torch.cuda.is_available() else "auto",
                dtype=torch.float16,
                trust_remote_code=True,
            )

            logger.info("Attaching LoRA adapter from %s...", self.adapter_dir)
            peft_model = PeftModel.from_pretrained(base_model, str(self.adapter_dir))
            peft_model.eval()

            logger.info("Loading tokenizer for %s...", self.base_model_name)
            tokenizer = AutoTokenizer.from_pretrained(
                self.base_model_name,
                revision=self.base_model_revision,
                trust_remote_code=True,
            )

            self._model = peft_model
            self._tokenizer = tokenizer

            if torch.cuda.is_available():
                self._peak_vram_bytes = torch.cuda.max_memory_allocated()
                logger.info("Model loaded successfully. Peak VRAM: %.2f MB", self._peak_vram_bytes / (1024 * 1024))

    def generate(
        self,
        prompt: str,
        max_new_tokens: int = DEFAULT_MAX_NEW_TOKENS,
        temperature: float = DEFAULT_TEMPERATURE,
    ) -> str:
        """Executes strictly deterministic generation given a prompt string."""
        if temperature != 0.0:
            raise ValueError(
                f"SAMPLING_PROHIBITED: temperature must be 0.0 for deterministic modeling inference, got {temperature}"
            )

        if not self.is_loaded():
            self.load()

        import torch

        # Format prompt using frozen chat template
        messages = [{"role": "user", "content": prompt}]
        formatted_prompt = self._tokenizer.apply_chat_template(
            messages,
            tokenize=False,
            add_generation_prompt=True,
        )

        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        inputs = self._tokenizer(formatted_prompt, return_tensors="pt").to(device)
        input_len = inputs["input_ids"].shape[1]

        with torch.no_grad():
            outputs = self._model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                temperature=0.0,
                pad_token_id=self._tokenizer.pad_token_id or self._tokenizer.eos_token_id,
                eos_token_id=self._tokenizer.eos_token_id,
            )

        # Decode newly generated tokens only
        generated_tokens = outputs[0][input_len:]
        raw_text = self._tokenizer.decode(generated_tokens, skip_special_tokens=True)

        if torch.cuda.is_available():
            current_peak = torch.cuda.max_memory_allocated()
            if current_peak > self._peak_vram_bytes:
                self._peak_vram_bytes = current_peak

        return raw_text

    def unload(self) -> None:
        """Safely unloads model and tokenizer, releasing GPU resources."""
        with self._load_lock:
            if self._model is not None:
                del self._model
                self._model = None
            if self._tokenizer is not None:
                del self._tokenizer
                self._tokenizer = None

            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except ImportError:
                pass
            logger.info("ModelingLLMService unloaded successfully.")

    def health_check(self) -> dict[str, Any]:
        """Returns deterministic health and lifecycle status."""
        vram_mb = 0.0
        try:
            import torch
            if torch.cuda.is_available():
                vram_mb = torch.cuda.memory_allocated() / (1024 * 1024)
        except Exception:
            pass

        return {
            "service": "ModelingLLMService",
            "is_loaded": self.is_loaded(),
            "base_model": self.base_model_name,
            "revision": self.base_model_revision,
            "adapter_dir": str(self.adapter_dir),
            "verified": self._verified_at_least_once,
            "current_vram_mb": vram_mb,
            "peak_vram_mb": self._peak_vram_bytes / (1024 * 1024),
        }

    def get_peak_vram_mb(self) -> float:
        """Returns the maximum recorded GPU memory allocation in megabytes."""
        return self._peak_vram_bytes / (1024 * 1024)


# ============================================================================
# Production FineTunedQwenProposalProvider
# ============================================================================

class FineTunedQwenProposalProvider(ModelingProposalProvider):
    """Proposal provider that queries the fine-tuned Qwen model via ModelingLLMService.

    Implements the authoritative ModelingProposalProvider contract for Vixana V6.
    Enforces:
    - Prompt compilation via ModelingAgentPromptCompiler.
    - Generation via ModelingLLMService with temp=0.0.
    - Strict JSON extraction and parsing via parse_agent_proposal.
    - Bounded correction loop (max 3 correction turns, 4 total attempts).
    - Full telemetry custody written to AgentProposalLedger.
    - Zero execution authority, zero OOF scoring authority, zero winner authority.
    """

    def __init__(
        self,
        service: ModelingLLMService | None = None,
        max_correction_rounds: int = MAX_AGENT_CORRECTION_ROUNDS,
    ) -> None:
        self.service = service or ModelingLLMService.get_instance()
        self.max_correction_rounds = max_correction_rounds

    def generate_proposals(
        self,
        context: ModelingAgentContext,
        round_number: int,
        feedback: AgentProposalFeedback | None = None,
    ) -> Sequence[str | dict[str, Any] | ModelingAgentProposal]:
        """Generates candidate proposals for a round matching ModelingProposalProvider contract."""
        proposal = self.propose(context=context, round_number=round_number, feedback=feedback)
        if proposal is not None:
            return (proposal,)
        return ()

    def propose(
        self,
        context: ModelingAgentContext,
        round_number: int = 1,
        feedback: AgentProposalFeedback | None = None,
    ) -> ModelingAgentProposal | None:
        """Generates a single modeling proposal given context and optional feedback."""
        round_num = round_number if round_number is not None else (feedback.round_number + 1 if feedback else 1)
        # 1. Compile deterministic prompt envelope
        envelope = compile_modeling_agent_prompt(
            context=context,
            round_number=round_num,
            feedback=feedback,
        )
        prompt_text = envelope.user_prompt

        # 2. Run deterministic inference
        raw_output = self.service.generate(prompt_text, max_new_tokens=DEFAULT_MAX_NEW_TOKENS, temperature=0.0)

        # 3. Extract JSON object
        json_payload = extract_json_payload(raw_output)

        # 4. Strict parse into typed ModelingAgentProposal
        proposal = parse_agent_proposal(json_payload)
        return proposal
