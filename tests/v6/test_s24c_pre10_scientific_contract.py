"""Synthetic PRE10 contract tests; no real S24C identity or execution."""

import copy
import json

import pytest

from backend.automl.v6.final_scientific_specification import (
    SCIENTIFIC_SPEC_SCHEMA, FREEZE_RECORD_SCHEMA, parse_scientific_spec,
    parse_scientific_spec_json, scientific_spec_digest, scientific_treatment_digest,
    parse_freeze_record, verify_scientific_bindings, verify_freeze_record_bindings,
)

D = lambda c: c * 64
TASKS = [11, 12]


def ref(schema, c):
    return {"schema_version": schema, "path": f"sealed/{c}.json", "canonical_digest": D(c), "raw_sha256": D(c)}


def fixture():
    entries = [{"task_id": t, "snapshot_manifest_digest": D('1'), "task_manifest_digest": D('2'),
                "role_assignment_digest": D('3'), "split_manifest_digest": D('4'),
                "source_arff_sha256": D('5')} for t in TASKS]
    return {
        "schema_version": SCIENTIFIC_SPEC_SCHEMA, "artifact_classification": "DEVELOPMENT_TEST",
        "experiment": {"experiment_id": "synthetic_pre10", "tier": "TIER_C", "domain": "CONFIRMATORY_SUCCESSOR",
                       "protocol_version": "synthetic_v1", "primary_comparison_id": "ARM3_MINUS_ARM2"},
        "population": {"roster_id": "SYNTHETIC_ROSTER", "roster_digest": D('a'),
                       "roster_artifact": ref("vixana.v6.tier-c-roster/2.0", 'a'),
                       "ordered_task_ids": TASKS, "planned_task_count": 2},
        "custody": {"source_kind": "CUSTODY_ARFF", "split_protocol_id": "TIER_C_NESTED_OPENML_SPLIT_V1",
                    "outer_repeat": 0, "outer_fold": 0, "inner_train_fraction": 0.8,
                    "inner_test_fraction": 0.2, "inner_split_method": "HASH", "inner_seed": 20260917,
                    "entries": entries},
        "arms": {"control_arm_identity": "CPU_PLUS_DETERMINISTIC_TYPED_FEATURE_SEARCH",
                 "treatment_arm_identity": "CPU_PLUS_BOUNDED_MODEL_AUTHORED_FEATURE_SEARCH",
                 "primary_comparison": "ARM3_MINUS_ARM2"},
        "lifecycle": {"stages": ["SEARCH", "FROZEN_SHORTLIST", "PROMOTION", "RECIPE",
                                  "LOCKED_REFIT_SEARCH_PLUS_PROMOTION", "FROZEN_ARTIFACT", "TERMINAL_REPORTING"],
                      "promotion_forbidden_inventions": ["CANDIDATES", "FEATURES", "TUNING", "MODEL_REQUESTS"]},
        "search": {"evaluated_program_k": 8, "logical_request_max": 6, "physical_send_max": 6,
                   "repair_request_max": 0, "context_budget_tokens": 6144,
                   "unused_authority_nontransferable": True, "authority_nonreclaimable_after_send": True},
        "routing": {"context_projection": ref("vixana.v6.successor-context-projection/1.0", 'b'),
                    "routing_identity": D('c'), "model_admissible_task_ids": [11],
                    "context_fallback_task_ids": [12], "prompt_payload_graph_identity": D('d')},
        "feature_identity": {"schema_version": "vixana.v6.feature-identity/1.0",
                             "attestation": ref("vixana.v6.q1_r8-feature-identity-attestation/1.0", 'e'),
                             "tasks_checked": 2, "features_checked": 20,
                             "collision_counts": {"source": 0, "display": 0, "execution": 0,
                                                  "storage": 0, "ambiguous_reference": 0}},
        "model": {"name": "synthetic_model", "digest": D('f'), "metadata_identity": D('0'),
                  "runtime_bundle_identity": D('1'), "server_version": "0.24.0",
                  "external_attestor_identity": D('2'), "readiness_policy_identity": D('3'),
                  "generation_semantics_schema": "vixana.v6.model-generation-semantics/1.0",
                  "generation_semantics_identity": D('4'), "generation_options": {
                      "seed": 20260922, "num_ctx": 8192, "num_predict": 2048,
                      "temperature": 0.0, "top_p": 1.0, "top_k": 1, "stream": False,
                      "format_schema_digest": D('5')},
                  "generation_semantics_artifact": ref("vixana.v6.model-generation-semantics/1.0", '4'),
                  "identity_bound_omitted_behavior_count": 22, "unbound_behaviors": []},
        "fallback": {"arm2": "DETERMINISTIC_CAP", "arm3": ["FALLBACK_MODEL_CONTEXT_BUDGET",
                                                                  "FALLBACK_MODEL_VALID_YIELD"],
                     "operational_failure": "STOP_NOT_SCIENTIFIC_FALLBACK",
                     "feature_collision": "STOP_REVIEW", "unknown_reference": "INVALIDATE_BEFORE_AST"},
        "materialization": {"inventory": ref("vixana.v6.n58-materialization-inventory/2.0", '6'),
                            "classification": "FINAL_SUCCESSOR_MATERIALIZATION",
                            "parity_attestation_inventory_digest": D('7'), "parity_checker_identity": D('8'),
                            "source_kind": "CUSTODY_ARFF", "execution_representation": "DERIVED_ARROW",
                            "materializer_identity": "vixana.v6.materializer.arrow_ipc/1.0"},
        "pre_registration": {"request": ref("vixana.v6.pre-registration-qualification-request/2.0", '9'),
                             "result": ref("vixana.v6.pre-registration-qualification-result/2.0", 'a'),
                             "result_status": "READ_ONLY_VALIDATION_PASS"},
        "runtime": {"source_manifest_schema": "vixana.v6.runtime-source-identity-manifest/2.0",
                    "source_identity": D('b'), "source_file_count": 77,
                    "qualification": ref("vixana.v6.final-successor-runtime-qualification/1.0", 'c')},
        "contracts": {"execution_spec_schema": "vixana.v6.successor-execution-spec/3.0",
                      "authorization_schema": "vixana.v6.successor-workload-authorization/2.0"},
        "resource": {"binding": ref("vixana.v6.successor-prospective-resource-binding/1.0", 'd'),
                     "worker_policy_digest": D('e'), "input_materialization_ceiling_bytes": 734003200,
                     "control_bundle_ceiling_bytes": 33554432, "worker_residual_ceiling_bytes": 524288000,
                     "model_artifact_ceiling_bytes": 104857600, "worker_memory_ceiling_bytes": 8589934592,
                     "worker_watchdog_seconds": 120, "model_request_timeout_seconds": 300},
        "statistics": {"statistical_plan_digest": D('f'), "evaluator": "PAIRED_TASK_MEAN_T",
                       "evaluator_version": "v1.1.0", "evaluator_identity": D('0'),
                       "aggregation": "UNWEIGHTED_TASK_MEAN", "aggregation_identity": D('1'),
                       "effect_scale": "SYMMETRIC_RELATIVE_EFFECT/v1", "effect_scale_identity": D('2'),
                       "null_direction": "MEAN_TASK_EFFECT_LE_ZERO", "alternative": "ONE_SIDED_SUPERIORITY",
                       "null_threshold": 0.0, "alpha": 0.05, "practical_threshold": 0.05,
                       "power": 0.8, "planning_standard_deviation": 0.15,
                       "planning_target_effect": 0.05, "planned_n": 2,
                       "metric_scorer_identity": D('3'), "task_effect_builder_identity": D('4'),
                       "aggregation_implementation_identity": D('5'), "power_planner_identity": D('6')},
        "missingness": {"missing_preregistered_task": "INCOMPLETE", "complete_case_rescue": "FORBIDDEN",
                        "n57_rescue": "FORBIDDEN", "zero_between_task_variance": "METHOD_ASSUMPTIONS_UNSATISFIED",
                        "alternate_confirmatory_test": "FORBIDDEN"},
    }


def test_complete_synthetic_spec_and_canonicalization():
    spec = fixture()
    assert parse_scientific_spec(spec) == spec
    assert scientific_spec_digest(spec) == scientific_spec_digest(dict(reversed(list(spec.items()))))
    assert len(scientific_treatment_digest(spec)) == 64


def test_json_strictness():
    raw = json.dumps(fixture())
    assert parse_scientific_spec_json(raw.encode()) == fixture()
    for bad in [raw.replace('"schema_version":', '"schema_version": "duplicate", "schema_version":', 1),
                raw.replace('"alpha": 0.05', '"alpha": NaN')]:
        with pytest.raises(ValueError):
            parse_scientific_spec_json(bad.encode())


def test_missing_unknown_and_cross_field():
    for path, value in [(('population', 'planned_task_count'), 3), (('statistics', 'planned_n'), 3),
                        (('routing', 'context_fallback_task_ids'), [11]),
                        (('experiment', 'primary_comparison_id'), 'OTHER'),
                        (('model', 'generation_options', 'stream'), True)]:
        obj = fixture(); target = obj
        for key in path[:-1]: target = target[key]
        target[path[-1]] = value
        with pytest.raises(ValueError): parse_scientific_spec(obj)
    for op in ('missing', 'extra'):
        obj=fixture()
        if op=='missing': obj['model'].pop('digest')
        else: obj['model']['extra']='x'
        with pytest.raises(ValueError): parse_scientific_spec(obj)


def test_freeze_record_synthetic():
    obj={"schema_version": FREEZE_RECORD_SCHEMA, "artifact_classification": "DEVELOPMENT_TEST",
         "experiment_id": "synthetic_pre10", "scientific_specification": ref(SCIENTIFIC_SPEC_SCHEMA, 'a'),
         "treatment_digest": D('b'), "runtime_source_identity": D('c'),
         "runtime_qualification": ref("vixana.v6.final-successor-runtime-qualification/1.0", 'd'),
         "pre_registration_request": ref("vixana.v6.pre-registration-qualification-request/2.0", 'e'),
         "pre_registration_result": ref("vixana.v6.pre-registration-qualification-result/2.0", 'f'),
         "freeze_timestamp_utc": "2026-01-01T00:00:00Z", "historical_transition_chain": [
             {"step_id": f"SYNTHETIC_STEP_{i}", "canonical_digest": D(str(i)), "raw_sha256": D(str(i))}
             for i in range(1, 6)],
         "s24c_frozen": False, "real_workload_authorization_created": False,
         "scientific_execution_commitment_created": False, "canary_started": False,
         "confirmatory_execution_started": False}
    assert parse_freeze_record(obj)==obj
    obj['canary_started']=True
    with pytest.raises(ValueError): parse_freeze_record(obj)

MUTATIONS = [
    ("experiment ID", ("experiment", "experiment_id"), "synthetic_other"),
    ("tier", ("experiment", "tier"), "TIER_E"),
    ("roster ID", ("population", "roster_id"), "OTHER_ROSTER"),
    ("roster digest", ("population", "roster_digest"), D('b')),
    ("task order", ("population", "ordered_task_ids"), [12, 11]),
    ("split protocol", ("custody", "split_protocol_id"), "OTHER_SPLIT"),
    ("custody", ("custody", "entries", 0, "snapshot_manifest_digest"), D('9')),
    ("control arm", ("arms", "control_arm_identity"), "OTHER_CONTROL"),
    ("treatment arm", ("arms", "treatment_arm_identity"), "OTHER_TREATMENT"),
    ("comparison", ("arms", "primary_comparison"), "ARM2_MINUS_ARM3"),
    ("lifecycle", ("lifecycle", "stages", 0), "PROMOTION"),
    ("K", ("search", "evaluated_program_k"), 9),
    ("logical", ("search", "logical_request_max"), 7),
    ("physical", ("search", "physical_send_max"), 5),
    ("repair", ("search", "repair_request_max"), 1),
    ("context budget", ("search", "context_budget_tokens"), 6145),
    ("context", ("routing", "context_projection", "canonical_digest"), D('7')),
    ("routing", ("routing", "routing_identity"), D('7')),
    ("feature", ("feature_identity", "attestation", "canonical_digest"), D('7')),
    ("model digest", ("model", "digest"), D('7')),
    ("metadata", ("model", "metadata_identity"), D('7')),
    ("bundle", ("model", "runtime_bundle_identity"), D('7')),
    ("generation", ("model", "generation_semantics_identity"), D('7')),
    ("generation artifact", ("model", "generation_semantics_artifact", "raw_sha256"), D('7')),
    ("attestor", ("model", "external_attestor_identity"), D('7')),
    ("readiness", ("model", "readiness_policy_identity"), D('7')),
    ("fallback", ("fallback", "arm3", 0), "FALLBACK_MODEL_SYNTAX_SEMANTICS"),
    ("inventory", ("materialization", "inventory", "canonical_digest"), D('7')),
    ("parity", ("materialization", "parity_attestation_inventory_digest"), D('9')),
    ("pre-registration request", ("pre_registration", "request", "canonical_digest"), D('8')),
    ("pre-registration result", ("pre_registration", "result", "canonical_digest"), D('8')),
    ("runtime", ("runtime", "source_identity"), D('7')),
    ("runtime file count", ("runtime", "source_file_count"), 78),
    ("runtime qualification", ("runtime", "qualification", "canonical_digest"), D('7')),
    ("execution schema", ("contracts", "execution_spec_schema"), "vixana.v6.successor-execution-spec/2.0"),
    ("authority schema", ("contracts", "authorization_schema"), "vixana.v6.successor-workload-authorization/1.0"),
    ("resource", ("resource", "binding", "canonical_digest"), D('7')),
    ("evaluator", ("statistics", "evaluator"), "WILCOXON"),
    ("aggregation", ("statistics", "aggregation"), "WEIGHTED_TASK_MEAN"),
    ("effect scale", ("statistics", "effect_scale"), "RAW_LOGLOSS"),
    ("null direction", ("statistics", "null_direction"), "MEAN_TASK_EFFECT_GE_ZERO"),
    ("alternative", ("statistics", "alternative"), "TWO_SIDED"),
    ("alpha", ("statistics", "alpha"), 0.01),
    ("practical threshold", ("statistics", "practical_threshold"), 0.06),
    ("power", ("statistics", "power"), 0.9),
    ("planning SD", ("statistics", "planning_standard_deviation"), 0.16),
    ("planning effect", ("statistics", "planning_target_effect"), 0.06),
    ("planned N", ("statistics", "planned_n"), 3),
    ("metric scorer", ("statistics", "metric_scorer_identity"), D('7')),
    ("TaskEffectBuilder", ("statistics", "task_effect_builder_identity"), D('7')),
    ("aggregation implementation", ("statistics", "aggregation_implementation_identity"), D('7')),
    ("power planner", ("statistics", "power_planner_identity"), D('7')),
    ("missingness", ("missingness", "missing_preregistered_task"), "DROP_TASK"),
    ("complete case", ("missingness", "complete_case_rescue"), "ALLOWED"),
    ("zero variance", ("missingness", "zero_between_task_variance"), "ALTERNATE_TEST"),
]


@pytest.mark.parametrize("label,path,replacement", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_scientific_mutation_changes_or_rejects(label, path, replacement):
    original = fixture()
    obj = copy.deepcopy(original)
    target = obj
    for part in path[:-1]: target = target[part]
    target[path[-1]] = replacement
    try:
        changed = scientific_spec_digest(obj)
    except ValueError:
        return
    assert changed != scientific_spec_digest(original), label
    assert scientific_treatment_digest(obj) != scientific_treatment_digest(original), label


def _sealed(obj):
    """Synthetic artifact digest; mirrors existing embedded-digest convention."""
    from backend.automl.v6.canonical import canonical_digest
    return canonical_digest({k: v for k, v in obj.items() if k != "canonical_digest"})


def _bind(spec, ref_path, obj):
    from backend.automl.v6.canonical import canonical_digest
    target = spec
    for p in ref_path: target = target[p]
    target['canonical_digest'] = _sealed(obj)
    target['raw_sha256'] = D('0')


def evidence_fixture():
    from backend.automl.v6.canonical import canonical_digest
    spec = fixture()
    roster = {'schema_version': 'vixana.v6.tier-c-roster/2.0',
              'roster_id': spec['population']['roster_id'],
              'ordered_task_ids': TASKS,
              'entries': [dict(openml_task_id=r['task_id'], snapshot_manifest_digest=r['snapshot_manifest_digest'],
                               task_manifest_digest=r['task_manifest_digest'],
                               dataset_role_assignment_digest=r['role_assignment_digest'],
                               development_nested_split_manifest_digest=r['split_manifest_digest'],
                               physical_dataset_content_digest=r['source_arff_sha256'])
                          for r in spec['custody']['entries']]}
    spec['population']['roster_digest'] = canonical_digest(roster)
    spec['population']['roster_artifact']['canonical_digest'] = canonical_digest(roster)
    context = {'schema_version': 'vixana.v6.successor-context-projection/1.0',
               'roster_id': spec['population']['roster_id'], 'roster_digest': spec['population']['roster_digest'],
               'task_count': 2, 'token_budget': 6144,
               'tasks': [{'task_id': t, 'routing': 'MODEL_ADMISSIBLE' if t == 11 else 'FALLBACK_MODEL_CONTEXT_BUDGET',
                          'prompt_payload_sha256': D(str(t)[0])} for t in TASKS]}
    _bind(spec, ('routing', 'context_projection'), context)
    spec['routing']['routing_identity'] = canonical_digest([{'task_id': r['task_id'], 'routing': r['routing']} for r in context['tasks']])
    spec['routing']['prompt_payload_graph_identity'] = canonical_digest([{'task_id': r['task_id'], 'prompt_payload_sha256': r['prompt_payload_sha256']} for r in context['tasks']])
    inventory = {'schema_version': 'vixana.v6.n58-materialization-inventory/2.0',
                 'roster_id': spec['population']['roster_id'], 'roster_digest': spec['population']['roster_digest'],
                 'artifact_classification':'FINAL_SUCCESSOR_MATERIALIZATION',
                 'roster_task_count':2, 'feature_identity_schema':spec['feature_identity']['schema_version'],
                 'materializer':{'identity':spec['materialization']['materializer_identity']},
                 'roster_order': TASKS, 'context_projection_digest': _sealed(context),
                 'runtime_source_identity': spec['runtime']['source_identity'],
                 'tasks': [dict(task_id=r['task_id'], source_snapshot_digest=r['snapshot_manifest_digest'],
                                task_manifest_digest=r['task_manifest_digest'], split_manifest_digest=r['split_manifest_digest'],
                                source_arff_sha256=r['source_arff_sha256'],parity_attestation_digest=D('7'))
                           for r in spec['custody']['entries']]}
    spec['materialization']['parity_attestation_inventory_digest']=canonical_digest([
        {'task_id':r['task_id'],'digest':r['parity_attestation_digest']} for r in inventory['tasks']])
    _bind(spec, ('materialization', 'inventory'), inventory)
    feature = {'schema_version': spec['feature_identity']['attestation']['schema_version'],
               'runtime_source_identity': spec['runtime']['source_identity'], 'tasks_checked': 2, 'features_checked': 20,
               'counts': dict(source_name_collisions=0, prompt_display_collisions=0,
                              execution_id_collisions=0, storage_name_collisions=0,
                              ambiguous_reference_resolutions=0)}
    _bind(spec, ('feature_identity', 'attestation'), feature)
    policy = {'max_input_materialization_bytes': 734003200, 'max_control_bundle_bytes': 33554432,
              'max_cache_bytes': 524288000, 'max_artifact_bytes': 104857600,
              'memory_threshold_bytes': 8589934592, 'per_attempt_wall_seconds': 120}
    resource = {'schema_version': 'vixana.v6.successor-prospective-resource-binding/1.0',
                'worker_policy_digest': spec['resource']['worker_policy_digest'],
                'worker_policy': policy, 'model_request_timeout_seconds': 300}
    spec['resource']['worker_policy_digest'] = canonical_digest(policy)
    resource['worker_policy_digest'] = canonical_digest(policy)
    resource['canonical_digest'] = _sealed(resource)
    _bind(spec, ('resource', 'binding'), resource)
    opts=spec['model']['generation_options']
    generation = {'schema_version': spec['model']['generation_semantics_schema'],
                  'model_name': spec['model']['name'], 'model_digest': spec['model']['digest'],
                  'model_metadata_digest': spec['model']['metadata_identity'],
                  'runtime_bundle_digest': spec['model']['runtime_bundle_identity'],
                  'server_version': spec['model']['server_version'],
                  'explicit_options': {k:opts[k] for k in ('seed','num_ctx','num_predict','temperature','top_p','top_k')},
                  'stream': False, 'format_schema_digest': opts['format_schema_digest'],
                  'expected_environment': {'OLLAMA_*': {}}}
    generation['canonical_digest']=_sealed(generation)
    spec['model']['generation_semantics_identity']=_sealed(generation)
    spec['model']['generation_semantics_artifact']['canonical_digest']=_sealed(generation)
    request = {'schema_version': 'vixana.v6.pre-registration-qualification-request/2.0',
               'roster_id': spec['population']['roster_id'], 'roster_digest': spec['population']['roster_digest'],
               'roster_order': TASKS, 'runtime_source_identity': spec['runtime']['source_identity'],
               'runtime_source_file_count': spec['runtime']['source_file_count'],
               'materialization_inventory': {'canonical_digest': _sealed(inventory)},
               'context_projection': {'canonical_digest': _sealed(context)},
               'parity_attestation_inventory_digest': spec['materialization']['parity_attestation_inventory_digest']}
    _bind(spec, ('pre_registration', 'request'), request)
    result={'schema_version': 'vixana.v6.pre-registration-qualification-result/2.0',
            'qualification_request_digest': _sealed(request), 'result': 'READ_ONLY_VALIDATION_PASS',
            'runtime_source_identity': spec['runtime']['source_identity'],
            'runtime_source_file_count': spec['runtime']['source_file_count'],
            'parity_attestation_inventory_digest':spec['materialization']['parity_attestation_inventory_digest'],
            'inventory_v2_digest': _sealed(inventory), 'context_projection_digest': _sealed(context),
            'model_generation_semantics_identity': spec['model']['generation_semantics_identity'],
            'ollama_runtime_bundle_identity': spec['model']['runtime_bundle_identity'],
            'model_metadata_identity': spec['model']['metadata_identity'],
            'external_attestor_identity': spec['model']['external_attestor_identity'],
            'model_runtime_readiness_policy_identity': spec['model']['readiness_policy_identity'],
            'resource_policy_identity': _sealed(resource),
            'successor_execution_spec_schema': spec['contracts']['execution_spec_schema'],
            'workload_authorization_schema': spec['contracts']['authorization_schema']}
    _bind(spec, ('pre_registration', 'result'), result)
    qualification = {'schema_version': 'vixana.v6.final-successor-runtime-qualification/1.0',
                     'classification': 'FINAL_RUNTIME_QUALIFIED_PRE_S24C',
                     'ready_for_final_s24c_freeze': True, 's24c_frozen': False,
                     'real_experiment_specification_created': False,
                     'real_workload_authorization_created': False,
                     'scientific_execution_commitment_created': False,
                     'final_treatment_digest_created': False,
                     'parity_attestation_inventory_digest':spec['materialization']['parity_attestation_inventory_digest'],
                     'parity_checker_identity':spec['materialization']['parity_checker_identity'],
                     'runtime_source_identity': spec['runtime']['source_identity'],
                     'runtime_source_file_count': spec['runtime']['source_file_count'],
                     'model_generation_semantics_identity': spec['model']['generation_semantics_identity'],
                     'model_metadata_identity': spec['model']['metadata_identity'],
                     'ollama_runtime_bundle_identity': spec['model']['runtime_bundle_identity'],
                     'external_attestor_identity': spec['model']['external_attestor_identity'],
                     'model_runtime_readiness_policy_identity': spec['model']['readiness_policy_identity'],
                     'resource_policy_identity': _sealed(resource),
                     'successor_execution_spec_schema': spec['contracts']['execution_spec_schema'],
                     'workload_authorization_schema': spec['contracts']['authorization_schema'],
                     'evidence': {'pre_registration_request_v2': {'canonical_digest': _sealed(request)},
                                  'pre_registration_result_v2': {'canonical_digest': _sealed(result)},
                                  'context_projection': {'canonical_digest':_sealed(context),'raw_sha256':D('0')},
                                  'inventory_v2': {'canonical_digest':_sealed(inventory),'raw_sha256':D('0')},
                                  'feature_identity': {'canonical_digest':_sealed(feature),'raw_sha256':D('0')}}}
    _bind(spec, ('runtime', 'qualification'), qualification)
    return spec, dict(roster=roster, context=context, inventory=inventory, request=request,
                      result=result, qualification=qualification, resource=resource,
                      feature=feature, generation=generation)


def test_evidence_graph_and_substitutions():
    spec, artifacts=evidence_fixture()
    verify_scientific_bindings(spec, artifacts)
    for name, field, replacement in [('result','qualification_request_digest',D('7')),
                                      ('qualification','runtime_source_identity',D('7')),
                                      ('request','runtime_source_file_count',66),
                                      ('context','token_budget',999),
                                      ('inventory','runtime_source_identity',D('7')),
                                      ('feature','tasks_checked',3),
                                      ('resource','model_request_timeout_seconds',301),
                                      ('generation','model_digest',D('7'))]:
        changed=copy.deepcopy(artifacts)
        changed[name][field]=replacement
        with pytest.raises(ValueError): verify_scientific_bindings(spec,changed)


def test_q1_r8_evidence_shape_compatibility_without_final_spec():
    """Exercise old sealed evidence with a synthetic ID; never seal an artifact."""
    from pathlib import Path
    from backend.automl.v6.canonical import canonical_digest
    from backend.automl.v6.final_scientific_specification import read_scientific_reference
    from backend.automl.v6.final_scientific_specification import verify_scientific_bindings_from_root
    root=Path(__file__).resolve().parents[2]
    qpath=root/'backend/outputs/successor_preparation/q1_r8/final_successor_runtime_qualification_v1.json'
    if not qpath.exists():
        pytest.skip('local Q1-R8 evidence is unavailable')
    qualification=json.loads(qpath.read_bytes())
    refs=qualification['evidence']
    def read(label):
        reference=refs[label]
        obj=json.loads((root/reference['path']).read_bytes())
        selected={**reference, 'schema_version': obj['schema_version']}
        if label == 'resource_policy_binding':
            selected['canonical_digest']=obj['canonical_digest']
        return read_scientific_reference(root, selected)
    roster_path=root/'backend/outputs/protocol/tier_c_binary_logloss_p2_roster_v1.json'
    roster=json.loads(roster_path.read_bytes())
    context=read('context_projection');inventory=read('inventory_v2')
    request=read('pre_registration_request_v2');result=read('pre_registration_result_v2')
    resource=read('resource_policy_binding');feature=read('feature_identity')
    generation_path=root/'backend/outputs/successor_preparation/pre8_r1/model_generation_semantics_identity_candidate.json'
    generation=json.loads(generation_path.read_bytes())
    spec=fixture()
    spec['experiment']['experiment_id']='synthetic_pre10_q1_r8_compat'
    spec['population'].update(roster_id=roster['roster_id'], roster_digest=canonical_digest(roster),
                              ordered_task_ids=roster['ordered_task_ids'], planned_task_count=58,
                              roster_artifact={'schema_version':roster['schema_version'],
                                               'path':str(roster_path.relative_to(root)),
                                               'canonical_digest':canonical_digest(roster),
                                               'raw_sha256':__import__('hashlib').sha256(roster_path.read_bytes()).hexdigest()})
    spec['custody']['entries']=[dict(task_id=r['openml_task_id'], snapshot_manifest_digest=r['snapshot_manifest_digest'],
                                   task_manifest_digest=r['task_manifest_digest'],
                                   role_assignment_digest=r['dataset_role_assignment_digest'],
                                   split_manifest_digest=r['development_nested_split_manifest_digest'],
                                   source_arff_sha256=r['physical_dataset_content_digest']) for r in roster['entries']]
    for section,key,label in [('routing','context_projection','context_projection'),
                              ('materialization','inventory','inventory_v2'),
                              ('feature_identity','attestation','feature_identity'),
                              ('pre_registration','request','pre_registration_request_v2'),
                              ('pre_registration','result','pre_registration_result_v2'),
                              ('runtime','qualification',None),
                              ('resource','binding','resource_policy_binding')]:
        if label:
            original=refs[label]
            obj={'schema_version': {'context_projection':context,'inventory_v2':inventory,
                                    'feature_identity':feature,'pre_registration_request_v2':request,
                                    'pre_registration_result_v2':result,'resource_policy_binding':resource}[label]['schema_version'],**original}
            if label == 'resource_policy_binding':
                obj['canonical_digest']=resource['canonical_digest']
        else:
            obj={'schema_version':qualification['schema_version'], 'path':str(qpath.relative_to(root)),
                 'canonical_digest':canonical_digest(qualification),
                 'raw_sha256':__import__('hashlib').sha256(qpath.read_bytes()).hexdigest()}
        spec[section][key]=obj
    spec['routing']['model_admissible_task_ids']=[r['task_id'] for r in context['tasks'] if r['routing']=='MODEL_ADMISSIBLE']
    spec['routing']['context_fallback_task_ids']=[r['task_id'] for r in context['tasks'] if r['routing']!='MODEL_ADMISSIBLE']
    spec['routing']['routing_identity']=canonical_digest([{'task_id':r['task_id'],'routing':r['routing']} for r in context['tasks']])
    spec['routing']['prompt_payload_graph_identity']=canonical_digest([{'task_id':r['task_id'],'prompt_payload_sha256':r['prompt_payload_sha256']} for r in context['tasks']])
    spec['feature_identity']['tasks_checked']=feature['tasks_checked']
    spec['feature_identity']['features_checked']=feature['features_checked']
    model=spec['model']
    model.update(name=generation['model_name'], digest=generation['model_digest'],
                 metadata_identity=generation['model_metadata_digest'],
                 runtime_bundle_identity=generation['runtime_bundle_digest'],
                 server_version=generation['server_version'],
                 external_attestor_identity=qualification['external_attestor_identity'],
                 readiness_policy_identity=qualification['model_runtime_readiness_policy_identity'],
                 generation_semantics_identity=generation['canonical_digest'],
                 generation_options={**generation['explicit_options'], 'stream':False,
                                     'format_schema_digest':generation['format_schema_digest']})
    model['generation_semantics_artifact']={'schema_version':generation['schema_version'],
        'path':str(generation_path.relative_to(root)), 'canonical_digest':generation['canonical_digest'],
        'raw_sha256':__import__('hashlib').sha256(generation_path.read_bytes()).hexdigest()}
    spec['materialization']['parity_attestation_inventory_digest']=request['parity_attestation_inventory_digest']
    spec['materialization']['parity_checker_identity']=qualification['parity_checker_identity']
    spec['runtime']['source_identity']=qualification['runtime_source_identity']
    spec['runtime']['source_file_count']=qualification['runtime_source_file_count']
    spec['resource'].update(worker_policy_digest=resource['worker_policy_digest'],
        input_materialization_ceiling_bytes=resource['worker_policy']['max_input_materialization_bytes'],
        control_bundle_ceiling_bytes=resource['worker_policy']['max_control_bundle_bytes'],
        worker_residual_ceiling_bytes=resource['worker_policy']['max_cache_bytes'],
        model_artifact_ceiling_bytes=resource['worker_policy']['max_artifact_bytes'],
        worker_memory_ceiling_bytes=resource['worker_policy']['memory_threshold_bytes'],
        worker_watchdog_seconds=resource['worker_policy']['per_attempt_wall_seconds'],
        model_request_timeout_seconds=resource['model_request_timeout_seconds'])
    spec['statistics']['planned_n']=58
    assert parse_scientific_spec(spec) == spec
    verify_scientific_bindings(spec, dict(roster=roster,context=context,inventory=inventory,
        request=request,result=result,qualification=qualification,resource=resource,
        feature=feature,generation=generation))
    verify_scientific_bindings_from_root(spec, root)


def test_freeze_record_binds_complete_synthetic_spec():
    import hashlib
    from backend.automl.v6.final_scientific_specification import scientific_spec_bytes
    spec=fixture(); raw=scientific_spec_bytes(spec)
    record={"schema_version": FREEZE_RECORD_SCHEMA, "artifact_classification": "DEVELOPMENT_TEST",
            "experiment_id":spec['experiment']['experiment_id'],
            "scientific_specification":{"schema_version":SCIENTIFIC_SPEC_SCHEMA,"path":"synthetic/spec.json",
                "canonical_digest":scientific_spec_digest(spec),"raw_sha256":hashlib.sha256(raw).hexdigest()},
            "treatment_digest":scientific_treatment_digest(spec),
            "runtime_source_identity":spec['runtime']['source_identity'],
            "runtime_qualification":copy.deepcopy(spec['runtime']['qualification']),
            "pre_registration_request":copy.deepcopy(spec['pre_registration']['request']),
            "pre_registration_result":copy.deepcopy(spec['pre_registration']['result']),
            "freeze_timestamp_utc":"2026-01-01T00:00:00Z",
            "historical_transition_chain":[{"step_id":f"SYNTHETIC_{i}","canonical_digest":D(str(i)),
                                            "raw_sha256":D(str(i))} for i in range(1,6)],
            "s24c_frozen":False,"real_workload_authorization_created":False,
            "scientific_execution_commitment_created":False,"canary_started":False,
            "confirmatory_execution_started":False}
    verify_freeze_record_bindings(record,spec,hashlib.sha256(raw).hexdigest())
    for path,value in [(('treatment_digest',),D('7')), (('runtime_source_identity',),D('7')),
                       (('scientific_specification','raw_sha256'),D('7')),
                       (('pre_registration_result','canonical_digest'),D('7'))]:
        changed=copy.deepcopy(record);target=changed
        for part in path[:-1]:target=target[part]
        target[path[-1]]=value
        with pytest.raises(ValueError):verify_freeze_record_bindings(changed,spec,hashlib.sha256(raw).hexdigest())


def test_reference_reader_rejects_digest_path_and_json_attacks(tmp_path):
    import hashlib
    from backend.automl.v6.canonical import canonical_digest
    from backend.automl.v6.final_scientific_specification import read_scientific_reference
    root=tmp_path
    p=root/'sealed'/'object.json';p.parent.mkdir()
    obj={'schema_version':'synthetic/1.0','value':1}
    raw=json.dumps(obj).encode();p.write_bytes(raw)
    reference={'schema_version':obj['schema_version'],'path':'sealed/object.json',
               'canonical_digest':canonical_digest(obj),'raw_sha256':hashlib.sha256(raw).hexdigest()}
    assert read_scientific_reference(root,reference)==obj
    for key,value in [('path','../object.json'),('raw_sha256',D('7')),
                      ('canonical_digest',D('7')),('schema_version','synthetic/0.1')]:
        changed={**reference,key:value}
        with pytest.raises((ValueError,FileNotFoundError)):
            read_scientific_reference(root,changed)
    p.write_bytes(b'{"schema_version":"synthetic/1.0","value":1,"value":2}')
    changed={**reference,'raw_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
    with pytest.raises(ValueError):read_scientific_reference(root,changed)


def test_field_classification_complete():
    from backend.automl.v6.final_scientific_specification import scientific_field_classifications
    fields=scientific_field_classifications()
    assert len(fields)>100
    assert fields['statistics.alpha']=='SCIENTIFIC_EVALUATION'
    assert fields['model.generation_semantics_identity']=='SCIENTIFIC_TREATMENT'
    assert fields['population.roster_artifact.canonical_digest']=='SCIENTIFIC_POPULATION'
    assert fields['runtime.source_identity']=='QUALIFIED_RUNTIME_BINDING'
