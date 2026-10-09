"""Dependency-free identity, fingerprint, graph, and custody checks for Phase 0."""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path


TASKS = {"BINARY", "MULTICLASS", "REGRESSION"}
JOIN_RELATIONS = {"SAME_FAMILY", "RELATED_FAMILY"}
EXPOSED = {"HISTORICAL_STAGE3_TRAINING", "CONSUMED_DIAGNOSTIC", "PRIOR_VIXANA_DEVELOPMENT", "STAGE2_OUTCOME_ACQUISITION"}


def normalized(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def json_bytes(value) -> bytes:
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def token(value) -> str:
    """Typed values keep 1, '1', null and booleans distinct."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool:" + str(value)
    if isinstance(value, (int, float)):
        if not math.isfinite(value):
            raise ValueError("Non-finite input must be normalized explicitly")
        return "number:" + str(float(value))
    if isinstance(value, str):
        return "string:" + value
    raise ValueError("Fingerprint cells must be JSON scalars")


def fingerprint_table(columns: list[str], dtypes: list[str], rows: list[list], *, protected: bool = False) -> dict:
    """Explicitly authorized development identity hashing; no predictive fitting.

    Sorted named columns and row multisets tolerate row/column permutations.
    The separate column multiset detects renamed/permuted copies as a *signal*,
    never proof of equality because it discards row associations.
    """
    if protected:
        raise ValueError("Protected reserve raw-data profiling is forbidden")
    if len(columns) != len(dtypes) or len(set(columns)) != len(columns):
        raise ValueError("Schema names must be unique and match dtypes")
    if any(len(row) != len(columns) for row in rows):
        raise ValueError("Ragged rows")
    order = sorted(range(len(columns)), key=lambda i: columns[i])
    row_hashes = Counter(sha256(json_bytes([token(row[i]) for i in order])) for row in rows)
    per_column = {columns[i]: sha256(json_bytes(sorted(token(row[i]) for row in rows))) for i in range(len(columns))}
    # Bottom-k sketch supports bounded Jaccard/containment triage, not exact proof.
    return {
        "algorithm": "typed-json-row-multiset-v1", "rows": len(rows), "columns": len(columns),
        "schema_ordered_sha256": sha256(json_bytes(list(zip(columns, dtypes)))),
        "schema_unordered_sha256": sha256(json_bytes(sorted(zip(columns, dtypes)))),
        "content_multiset_sha256": sha256(json_bytes(sorted(row_hashes.items()))),
        "row_hash_counts": dict(sorted(row_hashes.items())),
        "row_bottom_k": sorted(row_hashes)[:128],
        "column_value_sha256": per_column,
        "unnamed_column_multiset_sha256": sha256(json_bytes(sorted(per_column.values()))),
    }


def overlap(a: dict, b: dict) -> dict:
    ra, rb = Counter(a["row_hash_counts"]), Counter(b["row_hash_counts"])
    common, total = sum((ra & rb).values()), sum((ra | rb).values())
    return {"row_jaccard": common / total if total else 1.0,
            "smaller_table_containment": common / min(sum(ra.values()), sum(rb.values())) if ra and rb else 0.0}


def components(records: list[dict], edges: list[dict]) -> dict[str, str]:
    parents = {r["canonical_dataset_id"]: r["canonical_dataset_id"] for r in records}

    def find(x):
        while parents[x] != x:
            parents[x] = parents[parents[x]]
            x = parents[x]
        return x

    for edge in edges:
        a, b = edge["dataset_A"], edge["dataset_B"]
        if a not in parents or b not in parents:
            raise ValueError("Edge references missing dataset")
        if edge["relationship"] in JOIN_RELATIONS:
            a, b = find(a), find(b)
            parents[max(a, b)] = min(a, b)
    groups = defaultdict(list)
    for rid in sorted(parents):
        groups[find(rid)].append(rid)
    return {rid: "cluster:" + sha256(json_bytes(members))[:20] for members in groups.values() for rid in members}


def infer_edges(records: list[dict], explicit: list[dict]) -> list[dict]:
    """Generate auditable edges from exact identities and conservative signals."""
    index = {r["canonical_dataset_id"]: r for r in records}
    edges: dict[tuple[str, str], dict] = {}
    priority = {"INDEPENDENT": 0, "UNRESOLVED": 1, "RELATED_FAMILY": 2, "SAME_FAMILY": 3}

    def add(a, b, relation, reason, signal, confidence="HIGH"):
        if a == b:
            return
        a, b = sorted((a, b))
        edge = edges.setdefault((a, b), {
            "dataset_A": a, "dataset_B": b, "relationship": relation,
            "evidence": [], "confidence": confidence, "metadata_signals": [], "content_signals": [],
            "manual_review_required": relation == "UNRESOLVED",
        })
        if priority[relation] > priority[edge["relationship"]]:
            edge.update(relationship=relation, confidence=confidence, manual_review_required=relation == "UNRESOLVED")
        if reason not in edge["evidence"]:
            edge["evidence"].append(reason)
        kind = "content_signals" if signal.startswith("content:") else "metadata_signals"
        if signal not in edge[kind]:
            edge[kind].append(signal)

    buckets = defaultdict(set)
    for r in records:
        rid = r["canonical_dataset_id"]
        for name in r.get("aliases", []) + [r["display_name"]]:
            key = normalized(name)
            if len(key) >= 3 and key not in {"dataset", "data", "test", "train", "default", "classification", "regression"}:
                buckets["name", key].add(rid)
            # PMLB numeric archive prefixes and declared subsample naming patterns.
            base = re.sub(r"^\d+_", "", name) if r["source"] == "PMLB" else name
            base = re.split(r"_seed_\d+_|_nrows_\d+", base, maxsplit=1)[0]
            base = re.sub(r"(?:[_-](?:clean|numeric|categorical|nominal|normalized|normalised))$", "", base, flags=re.I)
            if normalized(base) != key and len(normalized(base)) >= 4:
                buckets["derived_name", normalized(base)].add(rid)
        for key in r.get("lineage_keys", []):
            buckets["lineage", key].add(rid)
            if key in index and key != rid:
                add(rid, key, "RELATED_FAMILY", f"Declared original source references {key}", "source_dataset_reference")
        for key in r.get('lineage_hints', []):
            if key in index and key != rid:
                add(rid, key, 'UNRESOLVED', f'Description references {key}; source role needs verification', 'source_reference_hint', 'LOW')
        for algorithm, value in r.get("content_fingerprints", {}).items():
            if value and len(str(value)) >= 32:
                buckets["content:" + algorithm, str(value)].add(rid)
        shape = (r.get("rows"), r.get("feature_count"))
        if all(isinstance(v, int) and v > 0 for v in shape):
            buckets["shape", shape].add(rid)
        schema = r.get('schema_fingerprints', {}).get('unordered_name_dtype_sha256')
        if schema and r.get('rows') and (r.get('feature_count') or 0) >= 4:
            buckets['schema_rows', (schema, r['rows'])].add(rid)
    # A derived name is meaningful against the unmodified base name as well.
    for (kind, value), members in list(buckets.items()):
        if kind == "derived_name":
            members.update(buckets.get(("name", value), set()))
    for (signal, value), members in sorted(buckets.items(), key=lambda kv: str(kv[0])):
        ids = sorted(members)
        if signal == "shape" and len(ids) > 80:
            continue  # Generic synthetic dimensions are not an identity.
        for a, b in combinations(ids, 2):
            ra, rb = index[a], index[b]
            if signal.startswith("content:"):
                relation = 'RELATED_FAMILY' if 'feature_matrix' in signal and ra.get('target_column') != rb.get('target_column') else 'SAME_FAMILY'
                add(a, b, relation, f"Equal pre-existing {signal} digest ({value})", signal)
            elif signal == "lineage":
                add(a, b, "RELATED_FAMILY", f"Shared original dataset lineage: {value}", signal)
            elif signal == "derived_name":
                add(a, b, "RELATED_FAMILY", f"Explicit variant/subsample base: {value}", signal)
            elif signal == "name":
                # A family-level normalized name joins variants conservatively.
                relation = "SAME_FAMILY" if ra.get("task_type") == rb.get("task_type") and ra.get("rows") == rb.get("rows") else "RELATED_FAMILY"
                add(a, b, relation, f"Shared normalized identity name: {value}", signal, "MEDIUM")
            elif signal == 'schema_rows':
                add(a, b, 'UNRESOLVED', 'Identical declared schema fingerprint and row count; lineage must be resolved', signal, 'MEDIUM')
            elif (a, b) not in edges:
                # Matching shape alone does not prove identity. A second signal
                # makes a pair suspicious enough to require review.
                ta, tb = normalized(ra.get("target_column")), normalized(rb.get("target_column"))
                meaningful_target = ta == tb and ta not in {"", "class", "target", "y", "label", "binaryclass"}
                if meaningful_target:
                    add(a, b, "UNRESOLVED", f"Equal row/feature shape {value} and target {ta}; no established lineage", "shape_and_target", "LOW")
    for edge in explicit:
        add(edge["dataset_A"], edge["dataset_B"], edge["relationship"], edge["evidence"], "documented_alias")
        if edge.get('override'):
            pair = tuple(sorted((edge['dataset_A'], edge['dataset_B'])))
            edges[pair].update(relationship=edge['relationship'], confidence='HIGH',
                               manual_review_required=edge['relationship'] == 'UNRESOLVED',
                               adjudication='Explicit metadata evidence overrides the automatic signal')
    return [edges[pair] for pair in sorted(edges)]


def validate_documents(registry: dict, contamination: dict, manifest: dict, *, require_complete: bool = True) -> list[str]:
    errors = []
    records = registry["datasets"]
    ids = [r["canonical_dataset_id"] for r in records]
    if len(ids) != len(set(ids)):
        errors.append("DUPLICATE_CANONICAL_DATASET_ID")
    index = {r["canonical_dataset_id"]: r for r in records}
    families = manifest["families"]
    dataset_ids = [f["dataset_id"] for f in families]
    family_ids = [f["family_id"] for f in families]
    cluster_ids = [f["alias_cluster_id"] for f in families]
    if any(len(v) != len(set(v)) for v in (dataset_ids, family_ids, cluster_ids)):
        errors.append("DUPLICATE_RESERVED_FAMILY_OR_CLUSTER")
    if require_complete and (len(families) != 50 or manifest["existing_reserved_count"] != 20 or manifest["new_reserved_count"] != 30):
        errors.append("CONFIRMATORY_COUNT_NOT_50")
    if manifest["total_reserved_count"] != len(families) or manifest["existing_reserved_count"] + manifest["new_reserved_count"] != len(families):
        errors.append("MANIFEST_COUNT_MISMATCH")
    try:
        calculated = components(records, contamination["edges"])
    except ValueError:
        errors.append("EDGE_REFERENCES_MISSING_DATASET")
        return errors
    for rid, rec in index.items():
        if rec["alias_cluster_id"] != calculated[rid]:
            errors.append("INVALID_CLUSTER_ASSIGNMENT")
            break
    uncertain = {calculated[e[k]] for e in contamination["edges"] if e["relationship"] == "UNRESOLVED" for k in ("dataset_A", "dataset_B")}
    original_ids = {rid for rid, r in index.items() if 'EXISTING_UNTOUCHED_CONFIRMATORY' in r.get('exposures', [])}
    retained_ids = {f['dataset_id'] for f in families if f.get('reservation_origin') == 'EXISTING_20'}
    if original_ids and retained_ids != original_ids:
        errors.append('ORIGINAL_RESERVE_NOT_PRESERVED')
    family_components = defaultdict(set)
    component_families = defaultdict(set)
    for rid, r in index.items():
        family_components[r['canonical_family_id']].add(calculated[rid])
        component_families[calculated[rid]].add(r['canonical_family_id'])
    if any(len(v) != 1 for v in family_components.values()) or any(len(v) != 1 for v in component_families.values()):
        errors.append('CANONICAL_FAMILY_COMPONENT_MISMATCH')
    exposed = {calculated[rid] for rid, rec in index.items() if set(rec.get("exposures", [])) & EXPOSED}
    dev = set(registry.get("development_pool_cluster_ids", []))
    reserved_clusters = set(cluster_ids)
    if dev & reserved_clusters:
        errors.append("TRAIN_CONFIRM_CLUSTER_INTERSECTION")
    if exposed & reserved_clusters:
        errors.append("HISTORICAL_OR_DIAGNOSTIC_CONFIRM_CLUSTER_INTERSECTION")
    if uncertain & reserved_clusters:
        errors.append("UNRESOLVED_ALIAS_IN_CONFIRMATION")
    for family in families:
        rid = family["dataset_id"]
        rec = index.get(rid)
        if not rec:
            errors.append("RESERVED_DATASET_MISSING")
            continue
        if family.get("task_type") not in TASKS or rec.get("task_type") not in TASKS:
            errors.append("MISSING_TASK_TYPE")
        if not rec.get("target_column"):
            errors.append("MISSING_TARGET")
        if family.get('task_type') != rec.get('task_type') or ('target_column' in family and family['target_column'] != rec['target_column']):
            errors.append('RESERVE_TASK_TARGET_MISMATCH')
        if family["alias_cluster_id"] != calculated[rid] or family["family_id"] != rec["canonical_family_id"]:
            errors.append("RESERVE_IDENTITY_MISMATCH")
        if family.get("contamination_status") != "CLEAR":
            errors.append("UNCLEAR_FAMILY_IN_CONFIRMATION")
    return sorted(set(errors))


def validate_bundle(path: Path, *, require_complete: bool = True, verify_sources: bool = False, root: Path | None = None) -> list[str]:
    errors = []
    read = lambda name: json.loads((path / name).read_text())
    seal = read("PHASE0_SEAL_MANIFEST.json")
    detached = path / 'PHASE0_SEAL_MANIFEST.sha256'
    if not detached.is_file():
        errors.append('MISSING_SEAL_CHECKSUM')
    elif not detached.read_text().split() or detached.read_text().split()[0] != sha256((path/'PHASE0_SEAL_MANIFEST.json').read_bytes()):
        errors.append('INCORRECT_SEAL_SHA256')
    mandatory = {"DATASET_REGISTRY.json", "CONTAMINATION_REGISTRY.json", "CONFIRMATORY_50_FAMILY_MANIFEST.json", "PHASE0_FAMILY_DIVERSITY_REPORT.json", "PHASE0_MANUAL_REVIEW_QUEUE.json", "PHASE0_REPORT.md"}
    if not mandatory <= seal["artifact_sha256"].keys():
        errors.append("MISSING_ARTIFACT_HASH")
    for name, expected in seal["artifact_sha256"].items():
        target = (path / name).resolve()
        if not target.is_relative_to(path.resolve()):
            errors.append("UNSAFE_ARTIFACT_PATH")
        elif not target.is_file() or sha256(target.read_bytes()) != expected:
            errors.append("INCORRECT_SHA256:" + name)
    registry, contamination, manifest = (read(name) for name in ("DATASET_REGISTRY.json", "CONTAMINATION_REGISTRY.json", "CONFIRMATORY_50_FAMILY_MANIFEST.json"))
    semantic = validate_documents(registry, contamination, manifest, require_complete=require_complete)
    if require_complete:
        errors += semantic
        if seal["status"] != "SEALED":
            errors.append("NOT_A_SCIENTIFIC_SEAL")
    else:
        # A blocked snapshot must disclose every scientific failure; those
        # failures are expected but may never be hidden by validation mode.
        if set(semantic) - set(seal.get("scientific_validation_errors", [])):
            errors.append("UNDISCLOSED_SCIENTIFIC_FAILURE")
        allowed_scientific_failures = {'CONFIRMATORY_COUNT_NOT_50', 'UNCLEAR_FAMILY_IN_CONFIRMATION',
                                      'UNRESOLVED_ALIAS_IN_CONFIRMATION', 'TRAIN_CONFIRM_CLUSTER_INTERSECTION',
                                      'HISTORICAL_OR_DIAGNOSTIC_CONFIRM_CLUSTER_INTERSECTION',
                                      'DUPLICATE_RESERVED_FAMILY_OR_CLUSTER'}
        errors += [e for e in semantic if e not in allowed_scientific_failures]
    if seal["number_of_datasets"] != len(registry["datasets"]) or seal["number_of_confirmatory_families"] != len(manifest["families"]):
        errors.append("SEAL_COUNT_MISMATCH")
    if seal.get('number_of_alias_clusters') != len({r['alias_cluster_id'] for r in registry['datasets']}):
        errors.append('SEAL_CLUSTER_COUNT_MISMATCH')
    if seal.get('task_distribution') != dict(Counter(f['task_type'] for f in manifest['families'])):
        errors.append('SEAL_TASK_DISTRIBUTION_MISMATCH')
    for origin, field in [('EXISTING_20', 'existing_20_ids'), ('NEW_PHASE0', 'new_30_ids')]:
        expected = [f['dataset_id'] for f in manifest['families'] if f.get('reservation_origin') == origin]
        if seal.get(field) != expected:
            errors.append('SEAL_RESERVE_ID_MISMATCH:' + field)
    if verify_sources:
        if root is None:
            raise ValueError("Repository root required to verify input hashes")
        for source in registry["source_audit"]:
            target = root / source["path"]
            if not target.is_file() or sha256(target.read_bytes()) != source["sha256"]:
                errors.append("INPUT_CHANGED:" + source["path"])
        for name, expected in seal.get('tool_sha256', {}).items():
            target = root / name
            if not target.is_file() or sha256(target.read_bytes()) != expected:
                errors.append('TOOL_CHANGED:' + name)
    return sorted(set(errors))
