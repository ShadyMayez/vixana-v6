from __future__ import annotations

import dataclasses
import datetime
import json
import re
from pathlib import Path
from typing import Any, Mapping

from .schemas import (
    CandidateSignature,
    HypothesisTemplate,
    build_candidate_signature,
)

CANDIDATE_SIGNATURE_REGISTRY_ARTIFACT = "candidate_signature_registry.json"
CANDIDATE_SIGNATURE_TRACE_ARTIFACT = "candidate_signature_trace.jsonl"
DEFAULT_DUPLICATE_POLICY = "block_exact"

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
PHONE_REGEX = re.compile(r"\b\d{3}[-.]?\d{3}[-.]?\d{4}\b")
PATH_REGEX = re.compile(r"(?:/home/|/usr/|/var/|/tmp/|[A-Za-z]:\\)")

FORBIDDEN_WORDS = [
    "api_key", "api-key", "apikey", "password", "secret",
    "api_token", "auth_token", "access_token", "token",
    "train.csv", "test.csv", "submission.csv",
    "raw_rows", "raw_target_values", "raw_predictions",
    "row_level_probabilities", "submission_predictions",
    "unredacted_stdout", "unredacted_stderr",
]


def _contains_private_pattern(value: Any) -> bool:
    text = str(value)
    if EMAIL_REGEX.search(text):
        return True
    if PHONE_REGEX.search(text):
        return True
    if PATH_REGEX.search(text):
        return True

    lower_text = text.lower()
    for w in FORBIDDEN_WORDS:
        if w in lower_text:
            return True
    return False


def _redact_text(text: str) -> str:
    text = EMAIL_REGEX.sub("[REDACTED_EMAIL]", text)
    text = PHONE_REGEX.sub("[REDACTED_PHONE]", text)
    text = PATH_REGEX.sub("[REDACTED_PATH]", text)

    lower_text = text.lower()
    for w in FORBIDDEN_WORDS:
        if w in lower_text:
            pattern = re.compile(re.escape(w), re.IGNORECASE)
            text = pattern.sub(f"[REDACTED_{w.upper().replace('.', '_').replace('-', '_')}]", text)
    return text


def _redact_dict_privacy(d: dict[str, Any]) -> dict[str, Any]:
    redacted = {}
    for k, v in d.items():
        new_k = k
        if _contains_private_pattern(k):
            new_k = _redact_text(k)

        if isinstance(v, dict):
            redacted[new_k] = _redact_dict_privacy(v)
        elif isinstance(v, list):
            redacted[new_k] = [
                _redact_dict_privacy(item) if isinstance(item, dict)
                else (_redact_text(str(item)) if _contains_private_pattern(item) else item)
                for item in v
            ]
        elif isinstance(v, str):
            if _contains_private_pattern(v):
                redacted[new_k] = _redact_text(v)
            else:
                redacted[new_k] = v
        else:
            if _contains_private_pattern(v):
                redacted[new_k] = _redact_text(str(v))
            else:
                redacted[new_k] = v
    return redacted


@dataclasses.dataclass
class CandidateSignatureRecord:
    candidate_signature_id: str
    signature_hash: str
    hypothesis_id: str
    hypothesis_name: str
    stage: str
    tier: str
    task_type: str
    model_family: str
    model_type: str
    preprocessing_signature: str
    feature_signature: str
    hpo_space_id: str
    validation_strategy_id: str
    prepared_data_contract_version: str
    feature_contract_hash: str
    source: str
    status: str
    created_at: str
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate_signature_id": self.candidate_signature_id,
            "signature_hash": self.signature_hash,
            "hypothesis_id": self.hypothesis_id,
            "hypothesis_name": self.hypothesis_name,
            "stage": self.stage,
            "tier": self.tier,
            "task_type": self.task_type,
            "model_family": self.model_family,
            "model_type": self.model_type,
            "preprocessing_signature": self.preprocessing_signature,
            "feature_signature": self.feature_signature,
            "hpo_space_id": self.hpo_space_id,
            "validation_strategy_id": self.validation_strategy_id,
            "prepared_data_contract_version": self.prepared_data_contract_version,
            "feature_contract_hash": self.feature_contract_hash,
            "source": self.source,
            "status": self.status,
            "created_at": self.created_at,
            "metadata": _redact_dict_privacy(self.metadata),
        }


@dataclasses.dataclass
class CandidateDuplicateCheck:
    candidate_signature_id: str
    signature_hash: str
    decision: str
    is_duplicate: bool
    is_near_duplicate: bool
    matched_signature_ids: list[str]
    matched_hypothesis_ids: list[str]
    reasons: list[str]
    warnings: list[str]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class CandidateSignatureRegistryReport:
    run_id: str
    registry_size: int
    new_count: int
    exact_duplicate_count: int
    near_duplicate_count: int
    allowed_repeat_count: int
    blocked_duplicate_count: int
    records: list[CandidateSignatureRecord]
    duplicate_checks: list[CandidateDuplicateCheck]
    warnings: list[str]
    keeper_safety: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "registry_size": self.registry_size,
            "new_count": self.new_count,
            "exact_duplicate_count": self.exact_duplicate_count,
            "near_duplicate_count": self.near_duplicate_count,
            "allowed_repeat_count": self.allowed_repeat_count,
            "blocked_duplicate_count": self.blocked_duplicate_count,
            "records": [r.to_dict() for r in self.records],
            "duplicate_checks": [c.to_dict() for c in self.duplicate_checks],
            "warnings": self.warnings,
            "keeper_safety": self.keeper_safety,
        }


@dataclasses.dataclass
class CandidateSignatureRegistryConfig:
    duplicate_policy: str = DEFAULT_DUPLICATE_POLICY
    near_duplicate_policy: str = "warn"
    allow_seed_repeats: bool = False
    block_same_hypothesis_id: bool = True
    block_same_signature_hash: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


class CandidateSignatureRegistry:
    def __init__(self, config: CandidateSignatureRegistryConfig | None = None) -> None:
        self.config = config or CandidateSignatureRegistryConfig()
        self._records: list[CandidateSignatureRecord] = []
        self._duplicate_checks: list[CandidateDuplicateCheck] = []

    def add(
        self,
        template: HypothesisTemplate,
        task_type: str,
        prepared_data_contract_version: str,
        feature_contract_hash: str,
        validation_strategy_id: str,
        source: str = "hypothesis_selector",
        metadata: Mapping[str, Any] | None = None,
    ) -> CandidateDuplicateCheck:
        record = create_candidate_signature_record(
            template=template,
            task_type=task_type,
            prepared_data_contract_version=prepared_data_contract_version,
            feature_contract_hash=feature_contract_hash,
            validation_strategy_id=validation_strategy_id,
            source=source,
            metadata=metadata,
        )

        dup_check = self.check_duplicate(record)

        if dup_check.decision != "blocked_duplicate":
            self._records.append(record)
        
        self._duplicate_checks.append(dup_check)
        return dup_check

    def add_many(
        self,
        templates: list[HypothesisTemplate],
        task_type: str,
        prepared_data_contract_version: str,
        feature_contract_hash: str,
        validation_strategy_id: str,
        source: str = "hypothesis_selector",
    ) -> CandidateSignatureRegistryReport:
        for t in templates:
            self.add(
                template=t,
                task_type=task_type,
                prepared_data_contract_version=prepared_data_contract_version,
                feature_contract_hash=feature_contract_hash,
                validation_strategy_id=validation_strategy_id,
                source=source,
            )
        return self.to_report()

    def check_duplicate(self, record: CandidateSignatureRecord) -> CandidateDuplicateCheck:
        matched_signature_ids = []
        matched_hypothesis_ids = []
        reasons = []
        warnings_list = []
        is_duplicate = False
        is_near_duplicate = False
        decision = "new_candidate"

        seed_test = record.metadata.get("seed_stability_test") is True or self.config.allow_seed_repeats

        # Compare against existing records
        for existing in self._records:
            is_exact = False
            if record.signature_hash == existing.signature_hash:
                is_exact = True
                reasons.append(f"Exact match on signature hash: {record.signature_hash}")
            elif (
                record.hypothesis_id == existing.hypothesis_id
                and record.prepared_data_contract_version == existing.prepared_data_contract_version
                and record.validation_strategy_id == existing.validation_strategy_id
            ):
                is_exact = True
                reasons.append("Exact match on hypothesis ID, data contract version, and validation strategy")

            if is_exact:
                is_duplicate = True
                matched_signature_ids.append(existing.candidate_signature_id)
                matched_hypothesis_ids.append(existing.hypothesis_id)

                if seed_test:
                    decision = "allowed_repeat"
                elif (
                    self.config.duplicate_policy == "block_exact"
                    or self.config.block_same_signature_hash
                    or self.config.block_same_hypothesis_id
                ):
                    decision = "blocked_duplicate"
                else:
                    decision = "exact_duplicate"
                break

        # If not exact, check near duplicate
        if not is_duplicate:
            for existing in self._records:
                if (
                    record.model_family == existing.model_family
                    and record.model_type == existing.model_type
                    and record.preprocessing_signature == existing.preprocessing_signature
                    and record.feature_signature == existing.feature_signature
                    and record.hpo_space_id == existing.hpo_space_id
                    and record.hypothesis_id != existing.hypothesis_id
                ):
                    is_near_duplicate = True
                    matched_signature_ids.append(existing.candidate_signature_id)
                    matched_hypothesis_ids.append(existing.hypothesis_id)
                    reasons.append(
                        f"Near duplicate detected with {existing.candidate_signature_id}: "
                        "same model family, type, and preprocessing/feature/HPO configurations"
                    )
                    decision = "near_duplicate"
                    if self.config.near_duplicate_policy == "warn":
                        warnings_list.append(f"Near duplicate candidate found: {existing.candidate_signature_id}")
                    break

        return CandidateDuplicateCheck(
            candidate_signature_id=record.candidate_signature_id,
            signature_hash=record.signature_hash,
            decision=decision,
            is_duplicate=is_duplicate,
            is_near_duplicate=is_near_duplicate,
            matched_signature_ids=matched_signature_ids,
            matched_hypothesis_ids=matched_hypothesis_ids,
            reasons=reasons,
            warnings=warnings_list,
        )

    def records(self) -> list[CandidateSignatureRecord]:
        return list(self._records)

    def to_report(self, run_id: str = "unknown") -> CandidateSignatureRegistryReport:
        new_count = 0
        exact_duplicate_count = 0
        near_duplicate_count = 0
        allowed_repeat_count = 0
        blocked_duplicate_count = 0

        for c in self._duplicate_checks:
            if c.decision == "new_candidate":
                new_count += 1
            elif c.decision == "exact_duplicate":
                exact_duplicate_count += 1
            elif c.decision == "near_duplicate":
                near_duplicate_count += 1
            elif c.decision == "allowed_repeat":
                allowed_repeat_count += 1
            elif c.decision == "blocked_duplicate":
                blocked_duplicate_count += 1

        warnings = []
        for c in self._duplicate_checks:
            warnings.extend(c.warnings)

        return CandidateSignatureRegistryReport(
            run_id=run_id,
            registry_size=len(self._records),
            new_count=new_count,
            exact_duplicate_count=exact_duplicate_count,
            near_duplicate_count=near_duplicate_count,
            allowed_repeat_count=allowed_repeat_count,
            blocked_duplicate_count=blocked_duplicate_count,
            records=list(self._records),
            duplicate_checks=list(self._duplicate_checks),
            warnings=list(set(warnings)),
            keeper_safety={
                "promotion_rule": "BestModelKeeper only",
                "can_train_models": False,
                "can_promote_model": False,
                "can_export_model": False,
                "can_mutate_scores": False,
                "can_mutate_best_model_keeper": False,
            },
        )

    def save(self, output_dir: str | Path, run_id: str = "unknown") -> Path:
        p = Path(output_dir)
        p.mkdir(parents=True, exist_ok=True)

        report = self.to_report(run_id)

        reg_path = p / CANDIDATE_SIGNATURE_REGISTRY_ARTIFACT
        with open(reg_path, "w", encoding="utf-8") as f:
            json.dump(report.to_dict(), f, indent=2)

        trace_path = p / CANDIDATE_SIGNATURE_TRACE_ARTIFACT
        with open(trace_path, "w", encoding="utf-8") as f:
            for rec in self._records:
                f.write(json.dumps(rec.to_dict()) + "\n")

        return reg_path

    def load(self, path: str | Path) -> None:
        p = Path(path)
        if not p.exists():
            return

        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f)

        self._records = []
        self._duplicate_checks = []

        for rd in data.get("records", []):
            rec = CandidateSignatureRecord(
                candidate_signature_id=rd["candidate_signature_id"],
                signature_hash=rd["signature_hash"],
                hypothesis_id=rd["hypothesis_id"],
                hypothesis_name=rd["hypothesis_name"],
                stage=rd["stage"],
                tier=rd["tier"],
                task_type=rd["task_type"],
                model_family=rd["model_family"],
                model_type=rd["model_type"],
                preprocessing_signature=rd["preprocessing_signature"],
                feature_signature=rd["feature_signature"],
                hpo_space_id=rd["hpo_space_id"],
                validation_strategy_id=rd["validation_strategy_id"],
                prepared_data_contract_version=rd["prepared_data_contract_version"],
                feature_contract_hash=rd["feature_contract_hash"],
                source=rd["source"],
                status=rd["status"],
                created_at=rd["created_at"],
                metadata=rd["metadata"],
            )
            self._records.append(rec)

        for cd in data.get("duplicate_checks", []):
            check = CandidateDuplicateCheck(
                candidate_signature_id=cd["candidate_signature_id"],
                signature_hash=cd["signature_hash"],
                decision=cd["decision"],
                is_duplicate=cd["is_duplicate"],
                is_near_duplicate=cd["is_near_duplicate"],
                matched_signature_ids=cd["matched_signature_ids"],
                matched_hypothesis_ids=cd["matched_hypothesis_ids"],
                reasons=cd["reasons"],
                warnings=cd["warnings"],
            )
            self._duplicate_checks.append(check)


def create_candidate_signature_record(
    template: HypothesisTemplate,
    task_type: str,
    prepared_data_contract_version: str,
    feature_contract_hash: str,
    validation_strategy_id: str,
    source: str = "hypothesis_selector",
    metadata: Mapping[str, Any] | None = None,
) -> CandidateSignatureRecord:
    sig = build_candidate_signature(
        template=template,
        contract_version=prepared_data_contract_version,
        feature_contract_hash=feature_contract_hash,
        validation_strategy_id=validation_strategy_id,
    )

    t_type = task_type or sig.task_type
    created_at = datetime.datetime.utcnow().isoformat() + "Z"

    meta_dict = dict(metadata) if metadata else {}
    meta_dict = _redact_dict_privacy(meta_dict)

    return CandidateSignatureRecord(
        candidate_signature_id=sig.candidate_signature_id,
        signature_hash=sig.signature_hash,
        hypothesis_id=sig.hypothesis_id,
        hypothesis_name=template.name,
        stage=sig.stage,
        tier=sig.tier,
        task_type=t_type,
        model_family=sig.model_family,
        model_type=sig.model_type,
        preprocessing_signature=sig.preprocessing_signature,
        feature_signature=sig.feature_signature,
        hpo_space_id=sig.hpo_space_id,
        validation_strategy_id=sig.validation_strategy_id,
        prepared_data_contract_version=sig.prepared_data_contract_version,
        feature_contract_hash=sig.feature_contract_hash,
        source=source,
        status="active",
        created_at=created_at,
        metadata=meta_dict,
    )


def build_candidate_signature_registry(
    templates: list[HypothesisTemplate],
    task_type: str,
    prepared_data_contract_version: str,
    feature_contract_hash: str,
    validation_strategy_id: str,
    run_id: str = "unknown",
) -> CandidateSignatureRegistryReport:
    reg = CandidateSignatureRegistry()
    return reg.add_many(
        templates=templates,
        task_type=task_type,
        prepared_data_contract_version=prepared_data_contract_version,
        feature_contract_hash=feature_contract_hash,
        validation_strategy_id=validation_strategy_id,
        source="hypothesis_selector",
    )


def run_tool(context: Mapping[str, Any] | None = None, output_dir: str | Path | None = None) -> dict[str, Any]:
    ctx = context or {}
    run_id = ctx.get("run_id") or "unknown"
    task_type = ctx.get("task_type") or "binary_classification"
    prepared_data_contract_version = ctx.get("prepared_data_contract_version") or "contract_v1"
    feature_contract_hash = ctx.get("feature_contract_hash") or "feature_hash_v1"
    validation_strategy_id = ctx.get("validation_strategy_id") or "stratified_cv_5"
    duplicate_policy = ctx.get("duplicate_policy") or "block_exact"

    config = CandidateSignatureRegistryConfig(
        duplicate_policy=duplicate_policy,
    )
    reg = CandidateSignatureRegistry(config)

    templates_list = []

    ctx_templates = ctx.get("templates")
    if ctx_templates:
        for t in ctx_templates:
            if isinstance(t, HypothesisTemplate):
                templates_list.append(t)
            elif isinstance(t, dict):
                t_id = t.get("hypothesis_id")
                if t_id:
                    from .catalog_registry import HypothesisCatalogRegistry
                    catalog = HypothesisCatalogRegistry()
                    found = catalog.get(t_id)
                    if found:
                        templates_list.append(found)

    if not templates_list:
        scored = ctx.get("top_hypotheses") or ctx.get("scored_hypotheses") or []
        if scored:
            from .catalog_registry import HypothesisCatalogRegistry
            catalog = HypothesisCatalogRegistry()
            for item in scored:
                h_id = item.get("hypothesis_id") if isinstance(item, dict) else getattr(item, "hypothesis_id", None)
                if h_id:
                    found = catalog.get(h_id)
                    if found:
                        templates_list.append(found)

    prev_sigs = ctx.get("previous_candidate_signatures") or []
    for sig in prev_sigs:
        if isinstance(sig, str):
            stub_record = CandidateSignatureRecord(
                candidate_signature_id=f"sig_prev_{sig[:16]}",
                signature_hash=sig,
                hypothesis_id=sig,
                hypothesis_name="Previous Evaluated Candidate",
                stage="stage_2_modeling",
                tier="tier_1_strong_classical",
                task_type=task_type,
                model_family="stub",
                model_type="stub",
                preprocessing_signature="stub",
                feature_signature="stub",
                hpo_space_id="stub",
                validation_strategy_id=validation_strategy_id,
                prepared_data_contract_version=prepared_data_contract_version,
                feature_contract_hash=feature_contract_hash,
                source="previous_history",
                status="active",
                created_at="",
                metadata={},
            )
            reg._records.append(stub_record)

    report = reg.add_many(
        templates=templates_list,
        task_type=task_type,
        prepared_data_contract_version=prepared_data_contract_version,
        feature_contract_hash=feature_contract_hash,
        validation_strategy_id=validation_strategy_id,
        source="hypothesis_selector",
    )

    if output_dir:
        reg.save(output_dir, run_id)

    return report.to_dict()
