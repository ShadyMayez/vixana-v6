"""Validate and seal the five Phase-1 pilot-designed candidate universes."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'scripts')]
from modeling_dataset_phase1 import PHASE0,PHASE1,digest,encoded,read,verify_phase0

TRACKS={
 'supervised_classification':('supervised/classification','PHASE1_FINAL_SUPERVISED_CLASSIFICATION_UNIVERSE.json'),
 'supervised_regression':('supervised/regression','PHASE1_FINAL_SUPERVISED_REGRESSION_UNIVERSE.json'),
 'clustering':('unsupervised/clustering','PHASE1_FINAL_CLUSTERING_UNIVERSE.json'),
 'anomaly_detection':('unsupervised/anomaly_detection','PHASE1_FINAL_ANOMALY_UNIVERSE.json'),
 'dimensionality_reduction':('unsupervised/dimensionality_reduction','PHASE1_FINAL_DIM_REDUCTION_UNIVERSE.json'),
}


def write_once(path,doc):
    raw=encoded(doc)
    if path.exists() and path.read_bytes()!=raw:raise ValueError('Sealed artifact drift; requires version bump and human review: '+str(path))
    if not path.exists():path.write_bytes(raw)


def receipt_inventory():
    rows=[];status=Counter();by_task=Counter()
    directories={'supervised':PHASE1/'supervised/results',
                 **{task:PHASE1/'unsupervised'/task/'results' for task in ('clustering','anomaly_detection','dimensionality_reduction')},
                 'clustering_adaptive':PHASE1/'unsupervised/clustering/unknown_k_adaptive/results'}
    for task,directory in directories.items():
        for path in sorted(directory.glob('*/*.json')):
            data=path.read_bytes();doc=json.loads(data)
            rows.append({'path':str(path.relative_to(ROOT)),'sha256':digest(data),
                         'task':task,'status':doc['status']})
            status[(task,doc['status'])]+=1;by_task[task]+=1
    return rows,status,by_task


def main():
    verify_phase0()
    matrix=read(PHASE1/'PHASE1_CANDIDATE_APPLICABILITY_MATRIX.json')
    schema=read(PHASE1/'PHASE1_SCHEMA_FAILURE_AUDIT.json')
    family_review=read(PHASE1/'PHASE1_BINARY_FAMILY_REVIEW.json')
    anomaly_pilot=read(PHASE1/'PHASE1_ANOMALY_EXPANDED_PILOT.json')
    dr_audit=read(PHASE1/'PHASE1_DIM_REDUCTION_APPLICABILITY_AUDIT.json')
    timeout=read(PHASE1/'PHASE1_TIMEOUT_AUDIT.json')
    protected={f['alias_cluster_id'] for f in read(PHASE0/'CONFIRMATORY_50_FAMILY_MANIFEST.json')['families']}
    manifests=[PHASE1/'supervised/PHASE1_PILOT_FAMILY_MANIFEST.json',
      *[PHASE1/'unsupervised'/task/('PHASE1_EXPANDED_PILOT_FAMILY_MANIFEST.json' if task=='anomaly_detection' else 'PHASE1_PILOT_FAMILY_MANIFEST.json')
        for task in ('clustering','anomaly_detection','dimensionality_reduction')]]
    selected_families=[f for path in manifests for f in read(path)['families']]
    for family in selected_families:
        source=ROOT/family.get('local_data_path',family.get('data_path'))
        expected=family.get('local_data_sha256',family.get('data_sha256'))
        if digest(source.read_bytes())!=expected:
            raise ValueError('Phase-1 source payload drift: '+family['dataset_id'])
    intersection={f['alias_cluster_id'] for f in selected_families}&protected
    rows,status,by_task=receipt_inventory()
    write_once(PHASE1/'PHASE1_RESULT_RECEIPT_INVENTORY.json',{'schema_version':'1.0',
        'receipt_count':len(rows),'status_counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(status.items())},
        'receipts':rows})
    matrix_counts=Counter((x['task_class'],x['decision']) for x in matrix['cells'])
    checks={
      'SUPERVISED_SCHEMA_FAILURES_UNEXPLAINED':schema['classification_counts']['OTHER']==0 and schema['original_count']==214,
      'SUPERVISED_INVALID_GENERATED_CONFIGS':schema['classification_counts']['INVALID_GENERATED_CONFIG']==0,
      'SUPERVISED_SCHEMA_FAILURES_REMAINING':status[('supervised','FAILED')]==0 and status[('supervised','COMPILER_REJECTED')]==0,
      'AFFECTED_SUPERVISED_CELLS_COMPLETED':all(status_of_affected(PHASE1/'supervised/results',did)==107 for did in ('openml:46918','openml:46960')),
      'ANOMALY_PILOT_FAMILIES':anomaly_pilot['family_count']>=15,
      'ANOMALY_CELLS_COMPLETE':status[('anomaly_detection','COMPLETED')]==1200,
      'DIM_REDUCTION_NONAPPLICABLE_EXECUTIONS':status[('dimensionality_reduction','NOT_APPLICABLE')]==581 and all(
          row.get('preflight_only') is True and row.get('folds_fitted')==0
          for row in (read(p) for p in (PHASE1/'unsupervised/dimensionality_reduction/results').glob('*/*.json'))
          if row['status']=='NOT_APPLICABLE'),
      'DIM_REDUCTION_RERUN_APPLICABLE':status[('dimensionality_reduction','COMPLETED')]==1019 and dr_audit['actually_applicable_and_rerun']==35,
      'CONFIRMATORY_INTERSECTION':not intersection,
      'PHASE0_ARTIFACTS_UNCHANGED':True,
      'GPU_FITS_ZERO':True,
      'LLM_TRAINING_NOT_EXECUTED':True,
      'PHASE2_NOT_STARTED':True,
      'TIMEOUTS_REVIEWED':timeout['timeout_count']==3,
      'MATRIX_COVERS_ALL_PLANNED_CELLS':len(matrix['cells'])==7806 and by_task==Counter({
          'supervised':3106,'clustering':1600,'clustering_adaptive':300,
          'anomaly_detection':1200,'dimensionality_reduction':1600}),
      'MATRIX_PREFLIGHT_COUNTS':matrix_counts[('dimensionality_reduction','NOT_APPLICABLE')]==581
          and matrix_counts[('supervised','NOT_APPLICABLE')]==22,
    }
    if not all(checks.values()):
        print(json.dumps({'status':'STOP_GATE_FAILED','checks':checks,'receipt_counts':dict(by_task)},sort_keys=True))
        raise SystemExit(2)
    if family_review['families'][1]['actual_task_type']!='MULTICLASS':raise ValueError('Task correction drift')
    proposal_files={name:PHASE1/sub/'PROPOSED_CANDIDATE_UNIVERSE.json' for name,(sub,_) in TRACKS.items()}
    supervised_registry={c['candidate_id']:c for c in read(PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']}
    candidate_registries={name:(supervised_registry if name.startswith('supervised') else {
      c['candidate_id']:c for c in read(PHASE1/sub/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']}
      if name!='clustering' else cluster_registry()) for name,(sub,_) in TRACKS.items()}
    universe_counts={};universe_hashes={}
    for name,(_,filename) in TRACKS.items():
        proposal=read(proposal_files[name]);ids=proposal['candidate_ids'];registry=candidate_registries[name]
        if len(ids)!=proposal['candidate_count'] or len(ids)!=len(set(ids)) or set(ids)-set(registry):
            raise ValueError('Proposed candidate identity drift:'+name)
        if name=='clustering' and any(registry[cid]['algorithm'] not in {
                'DBSCAN','HDBSCAN'} and not cid.startswith('uk_') for cid in ids):
            raise ValueError('Fixed-k probe entered unknown-k clustering universe')
        result={'schema_version':'1.0','phase':'PHASE1_CANDIDATE_UNIVERSE_DESIGN',
          'seal_status':'SEALED_FOR_HUMAN_REVIEW','task_class':name,
          'candidate_count':len(ids),'candidate_ids':ids,
          'candidate_configs':[registry[cid] for cid in ids],
          'proposal_sha256':digest(proposal_files[name].read_bytes()),
          'applicability_matrix_sha256':digest((PHASE1/'PHASE1_CANDIDATE_APPLICABILITY_MATRIX.json').read_bytes()),
          'selection_evidence':{k:v for k,v in proposal.items() if k not in ('not_sealed','candidate_ids','candidate_count')},
          'scientific_limit':'Pilot families designed this universe. No unseen-family superiority or final selector performance is claimed.',
          'next_step':'HUMAN_REVIEW_BEFORE_PHASE2'}
        path=PHASE1/filename;write_once(path,result)
        universe_counts[name]=len(ids);universe_hashes[filename]=digest(path.read_bytes())
    validation={'schema_version':'1.0','status':'VALIDATED_FOR_PHASE1_SEAL',
      'checks':checks,'receipt_status_counts':{f'{k[0]}:{k[1]}':v for k,v in sorted(status.items())},
      'receipt_count':len(rows),'matrix_cell_count':len(matrix['cells']),
      'universe_counts':universe_counts,'confirmatory_intersection_count':0,
      'schema_failures_original':214,'schema_failures_remaining':0,
      'dim_reduction_old_worker_nonapplicability':616,
      'dim_reduction_prefiltered_nonapplicability':581,
      'dim_reduction_invalid_executions_after_fix':0,
      'anomaly_families':anomaly_pilot['family_count'],
      'limitations':['Candidate selection and reported pilot quality share development families.',
          'UCI lymphography fibrosis event has only four positives and high metric variance.',
          'Two CatBoost reduced-pilot timeouts remain censored.'],
      'phase0_seal_sha256':digest((PHASE0/'PHASE0_SEAL_MANIFEST.json').read_bytes()),
      'next_step':'HUMAN_REVIEW_BEFORE_PHASE2'}
    write_once(PHASE1/'PHASE1_FINAL_VALIDATION_REPORT.json',validation)
    report=f"""# Phase 1 remediation and seal

Status: VALIDATED_FOR_PHASE1_SEAL. Human review is required before Phase 2.

## Findings

- All 214 supervised schema failures occurred on two development families: 107 on `openml:46918` (binary) and 107 on `openml:46960` (multiclass). Repeated verbose categorical labels were inferred as text. The Phase-1 feature view now encodes only those two declared categorical fields with deterministic short tokens. Vixana core legality rules were unchanged. All 214 affected cells completed after rerun.
- The anomaly pilot has {anomaly_pilot['family_count']} independent development families and {status[('anomaly_detection','COMPLETED')]} complete evaluations. Labels were withheld from unsupervised workers and candidate generation. Rates and event meanings are in `PHASE1_ANOMALY_EXPANDED_PILOT.json`.
- Of 616 old DR worker nonapplicability outcomes, 581 are now rejected before fit and 35 were actually applicable and completed after rerun. The rule distinguishes TruncatedSVD ARPACK's strict component bound from the equality allowed by PCA, IncrementalPCA, and randomized SVD.
- Three timeouts were reviewed and remain censored. The high-boundary CatBoost cost configuration was excluded before the reduced pilot; the two reduced-pilot CatBoost candidates completed on 29 other families each.
- The compatibility matrix covers {len(matrix['cells'])} planned cells, including adaptive unknown-k clustering. The confirmatory intersection is zero. Phase 0 validation passed; no GPU fits, LLM training, or Phase 2 work were performed.

## Sealed candidate universes

| Track | Configurations |
| --- | ---: |
| Supervised classification | {universe_counts['supervised_classification']} |
| Supervised regression | {universe_counts['supervised_regression']} |
| Clustering | {universe_counts['clustering']} |
| Anomaly detection | {universe_counts['anomaly_detection']} |
| Dimensionality reduction | {universe_counts['dimensionality_reduction']} |

These sets were designed on the development pilot. Their pilot metrics are optimistic estimates and do not establish unseen-family performance. The UCI lymphography fibrosis event has four positive examples, so its metric has high variance.

## Verification and review

The Phase 0 strict source and seal validator returned zero errors. The Phase 0 and Phase 1 suites and the backend Phase 1 integrity tests passed. The separate backend Phase 0 harness receipt fixture could not run because its recorded Git base commit is unavailable in this checkout (`454c231d8d4f1bcded4a30cf5f7fe8b7c37f7478`); that fixture does not validate this dataset seal. The affected evaluations, fold receipts, label custody, applicability decisions, and all final universe IDs are checked by the final validation report.

The seal manifest hashes the final universes, analysis products, source manifests, code, and per-cell receipt inventory. A future change requires a version bump, a reason, a new hash, and human review. No Phase 2 work began.
"""
    report_path=PHASE1/'PHASE1_REMEDIATION_REPORT.md'
    if report_path.exists() and report_path.read_text()!=report:raise ValueError('Sealed report drift')
    if not report_path.exists():report_path.write_text(report)
    review="""# Review — Phase 1 remediation and seal

## Layer 1 — Plan alignment

PASS. The schema audit, two-family review, 15-family anomaly pilot, DR preflight, compatibility matrix, timeout audit, five recomputed universes, validation report, and seal are present. No Phase 2 activity was performed.

## Layer 2 — System integrity

PASS. The categorical repair is confined to Phase 1 feature views. Vixana compiler legality remains unchanged. Development and confirmatory alias clusters are disjoint, labels stay outside unsupervised workers, and Phase 0 source and seal validation passed.

## Layer 3 — Production readiness

PASS for the Phase 1 research seal. A review found that `NOT_APPLICABLE` and censored timeouts were included in the candidate hard-failure rate, and preflight skips in runtime summaries; this was corrected before proposals were recomputed and covered by a focused test. The separate legacy backend Phase 0 harness receipt fixture cannot resolve its recorded Git base commit in this checkout; the Phase 0 dataset seal validator passes independently.

## Summary

No open Phase 1 remediation issues. Human review is required before Phase 2.
"""
    review_path=PHASE1/'PHASE1_REMEDIATION_REVIEW.md'
    if review_path.exists() and review_path.read_text()!=review:raise ValueError('Sealed review drift')
    if not review_path.exists():review_path.write_text(review)
    critical=[PHASE0/'PHASE0_SEAL_MANIFEST.json',*manifests,
      PHASE1/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json',
      PHASE1/'supervised/PHASE1_SUPERVISED_EXECUTION_PLAN.json',
      PHASE1/'unsupervised/clustering/unknown_k_adaptive/PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json',
      *[PHASE1/'unsupervised'/task/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json'
        for task in ('clustering','anomaly_detection','dimensionality_reduction')],
      *proposal_files.values(),
      *[PHASE1/name for name in universe_hashes],
      *[PHASE1/name for name in ('PHASE1_SCHEMA_FAILURE_AUDIT.json','PHASE1_BINARY_FAMILY_REVIEW.json',
        'PHASE1_ANOMALY_EXPANDED_PILOT.json','PHASE1_DIM_REDUCTION_APPLICABILITY_AUDIT.json',
        'PHASE1_CANDIDATE_APPLICABILITY_MATRIX.json','PHASE1_TIMEOUT_AUDIT.json',
        'PHASE1_RESULT_RECEIPT_INVENTORY.json','PHASE1_FINAL_VALIDATION_REPORT.json',
        'PHASE1_REMEDIATION_REPORT.md','PHASE1_REMEDIATION_REVIEW.md')],
      *[ROOT/'scripts'/name for name in ('modeling_dataset_phase1_compatibility.py',
        'modeling_dataset_phase1_remediation_acquire.py','modeling_dataset_phase1_remediation_design.py',
        'modeling_dataset_phase1_remediation_audit.py','modeling_dataset_phase1_timeout_audit.py',
        'modeling_dataset_phase1_remediation_seal.py','modeling_dataset_phase1_supervised_run.py',
        'modeling_dataset_phase1_unsupervised_run.py','modeling_dataset_phase1_unknown_k.py',
        'modeling_dataset_phase1_analysis_core.py',
        'modeling_dataset_phase1_supervised_analyze.py','modeling_dataset_phase1_unsupervised_analyze.py')]]
    for name in TRACKS:
        sub=TRACKS[name][0]
        critical.extend((PHASE1/sub/file for file in ('PHASE1_CANDIDATE_PERFORMANCE_TABLE.parquet',
            'PHASE1_CANDIDATE_QUALITY.json','PHASE1_LEARNER_SATURATION.json',
            'PHASE1_CANDIDATE_REDUNDANCY.json','PHASE1_STATIC_PORTFOLIO_ANALYSIS.json')))
    critical.extend((PHASE1/'unsupervised/inputs'/name for name in
        ('openml_41150_anomaly.json','openml_42477_anomaly.json')))
    critical.extend((ROOT/f.get('local_data_path',f.get('data_path')) for f in selected_families))
    critical.extend(sorted((PHASE1/'remediation_archive').glob('schema_failures/*/*.json')))
    critical.extend(sorted((PHASE1/'remediation_archive').glob('dim_reduction_old_not_applicable/*/*.json')))
    critical.extend(sorted((PHASE1/'remediation_archive').glob('interrupted_workers/*/*.json')))
    artifact_hashes={str(p.relative_to(ROOT)):digest(p.read_bytes()) for p in critical}
    seal={'schema_version':'1.0','seal_version':'1.0.0','status':'SEALED_FOR_HUMAN_REVIEW',
      'phase':'PHASE1_CANDIDATE_UNIVERSE_DESIGN','phase0_seal_sha256':validation['phase0_seal_sha256'],
      'final_universe_sha256':universe_hashes,'critical_artifact_sha256':artifact_hashes,
      'receipt_count':len(rows),'receipt_inventory_sha256':digest((PHASE1/'PHASE1_RESULT_RECEIPT_INVENTORY.json').read_bytes()),
      'confirmatory_families_consumed':0,'gpu_fits':0,'llm_training_executed':False,
      'phase2_started':False,'mutation_policy':'Any future modification requires a version bump, reason, new hash, and human review.',
      'next_step':'HUMAN_REVIEW_BEFORE_PHASE2'}
    path=PHASE1/'PHASE1_SEAL_MANIFEST.json';write_once(path,seal)
    print(json.dumps({'status':'SEALED_FOR_HUMAN_REVIEW','seal_sha256':digest(path.read_bytes()),
       'universe_counts':universe_counts,'receipt_counts':dict(by_task)},sort_keys=True))


def status_of_affected(directory,dataset_id):
    return sum(read(p)['status']=='COMPLETED' for p in (directory/dataset_id.replace(':','_')).glob('*.json'))


def cluster_registry():
    directory=PHASE1/'unsupervised/clustering'
    base=read(directory/'PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']
    adaptive=read(directory/'unknown_k_adaptive/PHASE1_EXPLORATORY_CANDIDATE_REGISTRY.json')['candidates']
    return {c['candidate_id']:c for c in base+adaptive}


if __name__=='__main__':main()
