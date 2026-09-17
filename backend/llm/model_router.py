from __future__ import annotations

import os
from pathlib import Path
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Iterable


def _load_env_file() -> None:
    try:
        env_file = Path(__file__).resolve().parent.parent.parent / ".env"
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    k, v = line.split("=", 1)
                    k = k.strip()
                    v = v.strip().strip("'\"")
                    if k and k not in os.environ:
                        os.environ[k] = v
    except Exception:
        pass


_load_env_file()

DEFAULT_AGENT_MODEL = "qwen3:4b-q4_K_M"
DEFAULT_CODER_MODEL = "qwen2.5-coder:7b-instruct-q4_K_M"
DEFAULT_REMOTE_REASONING_MODEL = "z-ai/glm-4.7-flash-free"
DEFAULT_OPENROUTER_REASONING_MODEL = "qwen/qwen3-next-80b-a3b-instruct:free"
DEFAULT_OPENROUTER_CODER_MODEL = "qwen/qwen3-coder:free"
DEFAULT_OPENROUTER_REASONING_POOL = [
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
]
DEFAULT_OPENROUTER_SCHEMA_POOL = [
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "google/gemma-4-31b-it:free",
]
DEFAULT_OPENROUTER_CODER_POOL = [
    "qwen/qwen3-coder:free",
]


class AgentModelRole(str, Enum):
    DEFAULT_REASONING = "default_reasoning"
    TASK_AWARENESS = "task_awareness"
    GOD_SUPERVISOR = "god_supervisor"
    TRAFFIC_CONTROLLER = "traffic_controller"
    SEARCH_QUERY = "search_query"
    SEARCH_SUMMARY = "search_summary"
    MEMORY_SUMMARY = "memory_summary"
    OBSIDIAN_WRITER = "obsidian_writer"
    BOOSTABLES_REASONING = "boostables_reasoning"
    HYPOTHESIS_REASONING = "hypothesis_reasoning"
    STAGE3_GATE_REASONING = "stage3_gate_reasoning"
    CODE_GENERATION = "code_generation"
    CODE_REPAIR = "code_repair"
    TEST_GENERATION = "test_generation"
    REFACTOR_PLANNING = "refactor_planning"
    INTEGRATION_DEBUGGING = "integration_debugging"


CODE_RELATED_ROLES = {
    AgentModelRole.CODE_GENERATION,
    AgentModelRole.CODE_REPAIR,
    AgentModelRole.TEST_GENERATION,
    AgentModelRole.REFACTOR_PLANNING,
    AgentModelRole.INTEGRATION_DEBUGGING,
}


@dataclass
class AgentModelRequest:
    role: AgentModelRole | str
    caller_name: str = ""
    preferred_model: str = ""


@dataclass
class AgentModelDecision:
    selected_model: str
    model_family: str
    role: str
    reason: str
    is_coder_model: bool
    is_default_model: bool
    fallback_used: bool
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def _env_list(name: str) -> list[str]:
    raw = os.getenv(name, "")
    if not raw.strip():
        return []
    parts = [item.strip() for item in raw.replace("\n", ",").split(",")]
    return [item for item in parts if item]


def _openrouter_enabled() -> bool:
    explicit = os.getenv("VIXANA_ENABLE_OPENROUTER")
    if explicit is not None:
        return explicit.strip().lower() not in {"0", "false", "no", "off"} and bool(get_openrouter_api_keys())
    try:
        import json
        from pathlib import Path
        config_path = Path(__file__).resolve().parent.parent / "ruflo" / "swarm_config.json"
        if config_path.exists():
            cfg = json.loads(config_path.read_text(encoding="utf-8"))
            if cfg.get("llm_routing", {}).get("provider") != "openrouter":
                return False
    except Exception:
        pass
    return bool(get_openrouter_api_keys())


def get_openrouter_api_keys() -> list[str]:
    explicit = os.getenv("VIXANA_ENABLE_OPENROUTER", "").strip().lower()
    if explicit in {"0", "false", "no", "off"}:
        return []
    keys = _env_list("VIXANA_OPENROUTER_API_KEYS")
    for var in ("VIXANA_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"):
        val = os.getenv(var, "").strip()
        if val and val not in keys:
            keys.insert(0, val)

    # If not found in env, check project root .env
    if not keys:
        try:
            from pathlib import Path
            env_path = Path(__file__).resolve().parent.parent.parent / ".env"
            if env_path.exists():
                for line in env_path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if "=" in line and not line.startswith("#"):
                        k, v = line.split("=", 1)
                        if k.strip() in ("OPENROUTER_API_KEY", "VIXANA_OPENROUTER_API_KEY"):
                            cleaned_v = v.strip().strip("'\"")
                            if cleaned_v and cleaned_v not in keys:
                                keys.append(cleaned_v)
        except Exception:
            pass

    # Check swarm_config.json
    if not keys:
        try:
            import json
            from pathlib import Path
            cfg_path = Path(__file__).resolve().parent.parent / "ruflo" / "swarm_config.json"
            if cfg_path.exists():
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
                k = cfg.get("llm_routing", {}).get("openrouter_api_key", "").strip()
                if k and k not in keys:
                    keys.append(k)
        except Exception:
            pass

    deduped: list[str] = []
    seen: set[str] = set()
    for key in keys:
        if key and key not in seen:
            seen.add(key)
            deduped.append(key)
    return deduped


def get_openrouter_model_candidates(role: AgentModelRole | str, preferred_model: str = "") -> list[str]:
    role = _normalize_role(role)
    if role in CODE_RELATED_ROLES:
        base = _env_list("VIXANA_OPENROUTER_CODER_MODELS") or DEFAULT_OPENROUTER_CODER_POOL
    else:
        base = _env_list("VIXANA_OPENROUTER_REASONING_MODELS") or DEFAULT_OPENROUTER_REASONING_POOL

    candidates: list[str] = []
    for model in [preferred_model, *base]:
        model = (model or "").strip()
        if model and model not in candidates:
            candidates.append(model)
    return candidates


def get_openrouter_schema_model_candidates(preferred_model: str = "") -> list[str]:
    base = _env_list("VIXANA_OPENROUTER_SCHEMA_MODELS") or DEFAULT_OPENROUTER_SCHEMA_POOL
    candidates: list[str] = []
    for model in [preferred_model, *base]:
        model = (model or "").strip()
        if model and model not in candidates:
            candidates.append(model)
    return candidates


def get_default_reasoning_model() -> str:
    if _openrouter_enabled():
        return os.getenv("VIXANA_OPENROUTER_REASONING_MODEL", DEFAULT_OPENROUTER_REASONING_MODEL).strip() or DEFAULT_OPENROUTER_REASONING_MODEL
    zenmux_enabled = _env_flag("VIXANA_ENABLE_ZENMUX", False)
    zenmux_api_key = os.getenv("VIXANA_ZENMUX_API_KEY", "").strip()
    zenmux_model = os.getenv("VIXANA_ZENMUX_MODEL", DEFAULT_REMOTE_REASONING_MODEL).strip() or DEFAULT_REMOTE_REASONING_MODEL
    if zenmux_enabled and zenmux_api_key:
        return zenmux_model
    return os.getenv("VIXANA_AGENT_BRAIN_MODEL", DEFAULT_AGENT_MODEL).strip() or DEFAULT_AGENT_MODEL


def get_default_coder_model() -> str:
    if _openrouter_enabled():
        return os.getenv("VIXANA_OPENROUTER_CODER_MODEL", DEFAULT_OPENROUTER_CODER_MODEL).strip() or DEFAULT_OPENROUTER_CODER_MODEL
    return os.getenv("VIXANA_CODER_BRAIN_MODEL", DEFAULT_CODER_MODEL).strip() or DEFAULT_CODER_MODEL


def get_local_reasoning_fallback_model() -> str:
    return os.getenv("VIXANA_LOCAL_AGENT_BRAIN_MODEL", DEFAULT_AGENT_MODEL).strip() or DEFAULT_AGENT_MODEL


def get_local_coder_fallback_model() -> str:
    return os.getenv("VIXANA_LOCAL_CODER_BRAIN_MODEL", DEFAULT_CODER_MODEL).strip() or DEFAULT_CODER_MODEL


def _normalize_role(role: AgentModelRole | str) -> AgentModelRole:
    if isinstance(role, AgentModelRole):
        return role
    try:
        return AgentModelRole(str(role).strip().lower())
    except ValueError:
        return AgentModelRole.DEFAULT_REASONING


def _model_family(model_name: str) -> str:
    normalized = (model_name or "").strip().lower()
    if normalized.startswith("qwen3"):
        return "qwen3"
    if normalized.startswith("qwen2.5-coder"):
        return "qwen2.5-coder"
    if "coder" in normalized or "north-mini-code" in normalized:
        return "coder"
    if normalized.startswith("nvidia/") or normalized.startswith("qwen/") or normalized.startswith("google/") or normalized.startswith("cohere/") or normalized.startswith("openai/") or normalized.startswith("nousresearch/") or normalized.startswith("poolside/"):
        return "openrouter"
    if normalized.startswith("z-ai/"):
        return "zenmux"
    return "unknown"


def _is_coder_model_name(model_name: str) -> bool:
    normalized = (model_name or "").strip().lower()
    return "coder" in normalized or "north-mini-code" in normalized or normalized.startswith("qwen2.5-coder")


def match_available_ollama_model(model_name: str, available_models: Iterable[str] | None) -> str:
    """Resolve model_name against available Ollama model tags.
    
    Handles tag normalization, matching 'phi4-mini' to 'phi4-mini:latest' or vice-versa.
    Returns the exact matching tag reported by Ollama if found, otherwise returns model_name as-is.
    """
    if not model_name or not available_models:
        return model_name

    target = model_name.strip()
    available = [str(m).strip() for m in available_models if str(m).strip()]
    if not available:
        return target

    # 1. Direct exact match
    if target in available:
        return target

    # 2. Try adding ':latest' if target has no tag
    if ":" not in target:
        tagged = f"{target}:latest"
        if tagged in available:
            return tagged

    # 3. Base name match (strip tag after ':')
    target_base = target.split(":", 1)[0]
    for candidate in available:
        candidate_base = candidate.split(":", 1)[0]
        if target_base == candidate_base:
            return candidate

    return target


def resolve_agent_model(
    request: AgentModelRequest,
    available_models: Iterable[str] | None = None,
) -> AgentModelDecision:
    role = _normalize_role(request.role)
    warnings: list[str] = []
    fallback_used = False

    default_model = get_default_reasoning_model()
    coder_model = get_default_coder_model()
    openrouter_active = _openrouter_enabled()
    force_single = _env_flag("VIXANA_FORCE_SINGLE_MODEL", False)
    coder_enabled = _env_flag("VIXANA_ENABLE_CODER_MODEL", True)
    available = {str(model).strip() for model in (available_models or []) if str(model).strip()}

    preferred_model = (request.preferred_model or "").strip()
    if preferred_model:
        selected_model = match_available_ollama_model(preferred_model, available_models)
        reason = "Explicit model override provided by caller; resolved against available tags."
        family = _model_family(selected_model)
        return AgentModelDecision(
            selected_model=selected_model,
            model_family=family,
            role=role.value,
            reason=reason,
            is_coder_model=_is_coder_model_name(selected_model),
            is_default_model=selected_model == default_model,
            fallback_used=False,
            warnings=warnings,
        )

    if force_single:
        return AgentModelDecision(
            selected_model=default_model,
            model_family=_model_family(default_model),
            role=role.value,
            reason="Single-model mode is enabled; using the default agent brain model for every role.",
            is_coder_model=_is_coder_model_name(default_model),
            is_default_model=True,
            fallback_used=False,
            warnings=warnings,
        )

    if role in CODE_RELATED_ROLES and coder_enabled:
        if openrouter_active:
            selected_model = coder_model
            reason = "OpenRouter is enabled; code-related role uses the remote coder model."
        elif available and coder_model not in available:
            warnings.append(
                f"Coder model '{coder_model}' is unavailable; falling back to default model '{default_model}'."
            )
            fallback_used = True
            selected_model = default_model
            reason = "Code-related role requested the coder model, but it is unavailable locally."
        else:
            selected_model = coder_model
            reason = "Code-related role benefits from the specialized coder model."
    else:
        selected_model = default_model
        if role in CODE_RELATED_ROLES and not coder_enabled:
            reason = "Coder model is disabled; using the default agent brain model for the code-related role."
        else:
            reason = "Reasoning role uses the default agent brain model for fast coordination and summaries."

    family = _model_family(selected_model)
    return AgentModelDecision(
        selected_model=selected_model,
        model_family=family,
        role=role.value,
        reason=reason,
        is_coder_model=_is_coder_model_name(selected_model),
        is_default_model=selected_model == default_model,
        fallback_used=fallback_used,
        warnings=warnings,
    )


def resolve_v5_agent_model(agent_name: str, swarm_config: dict | None = None) -> str:
    """Resolve the target LLM model for a given V5 agent based on swarm_config.json.
    
    Defaults to 'primary' model ('qwen3:4b-q4_K_M') if agent is unlisted.
    If tier is 'high_reasoning', returns the model configured under 'high_reasoning' ('phi4-mini').
    """
    if swarm_config is None:
        try:
            import json
            from pathlib import Path
            config_path = Path(__file__).parent.parent / "ruflo" / "swarm_config.json"
            if config_path.exists():
                swarm_config = json.loads(config_path.read_text(encoding="utf-8"))
            else:
                swarm_config = {}
        except Exception:
            swarm_config = {}

    routing = swarm_config.get("llm_routing", {}) if isinstance(swarm_config, dict) else {}
    primary_model = routing.get("primary", DEFAULT_AGENT_MODEL)
    
    agent_tiers = routing.get("agent_model_tier", {})
    tier = agent_tiers.get(agent_name, "primary")
    
    if tier == "high_reasoning":
        return routing.get("high_reasoning", DEFAULT_AGENT_MODEL)
    
    return routing.get(tier, primary_model)

