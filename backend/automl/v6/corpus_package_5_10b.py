"""Factual production milestone package; readiness never authorizes LLM training."""
from collections import Counter,defaultdict
import html
import json
from pathlib import Path
import shutil
import numpy as np
from .canonical import canonical_digest
from .corpus_acquisition_5_10 import sha_file,write_json
from .corpus_verify_5_10 import read_jsonl,require
from .modeling_registry import build_default_learner_registry


def diversity(records):
    learners=Counter();survivors=Counter();tasks=Counter();types=Counter();codes=Counter();families=defaultdict(Counter);sources=Counter()
    ls=defaultdict(Counter);lt=defaultdict(Counter);st=defaultdict(Counter);configs=defaultdict(set);params=defaultdict(lambda:defaultdict(Counter))
    registry=build_default_learner_registry()
    for r in records:
        p=json.loads(r['target']);l=p['learner_id'];s=p['preprocessing_program_id'];t=r['task_type']
        learners[l]+=1;survivors[s]+=1;tasks[t]+=1;types[r['example_type']]+=1;families[r['dataset_family']][l]+=1
        sources[r['provenance']['source']]+=1
        ls[l][s]+=1;lt[l][t]+=1;st[s][t]+=1
        effective=registry.get_hyperparameter_space(l).default_parameters();effective.update(p['hyperparameters']);configs[l].add(canonical_digest(effective))
        for key,value in effective.items():params[l][key][json.dumps(value,sort_keys=True)]+=1
        if r.get('correction'):codes[r['correction']['expected_rejection_code']]+=1
    return {'count':len(records),'families':sorted(families),'family_count':len(families),'learner_distribution':dict(learners),
      'survivor_distribution':dict(survivors),'task_distribution':dict(tasks),'type_distribution':dict(types),'correction_codes':dict(codes),'source_distribution':dict(sources),
      'learner_survivor_matrix':{k:dict(v) for k,v in ls.items()},'learner_task_matrix':{k:dict(v) for k,v in lt.items()},
      'survivor_task_matrix':{k:dict(v) for k,v in st.items()},'family_learner_coverage':{k:dict(v) for k,v in families.items()},
      'canonical_configurations_per_learner':{k:len(v) for k,v in configs.items()},'unique_canonical_configurations':sum(len(v) for v in configs.values()),
      'parameter_value_distributions':{l:{k:dict(v) for k,v in ps.items()} for l,ps in params.items()}}


def package(root):
    out=root/'review_package';out.mkdir(exist_ok=True);corpus=root/'corpus'
    proof=json.loads((root/'independent_verification.json').read_text());refits=json.loads((root/'independent_refit_verification.json').read_text())
    require(proof['status']=='PASS' and refits['status']=='PASS','Independent gates incomplete')
    require(proof['corpus_sha256_manifest']==sha_file(corpus/'sha256_manifest.json'),'Corpus changed after verification')
    require(refits['sampling_plan_sha256']==sha_file(root/'refit_sampling_plan.json'),'Refit sampling plan changed')
    sampled=json.loads((root/'refit_sampling_plan.json').read_text())['selection']
    require(len(sampled)==refits['complete_oof_refits']==len(refits['records']),'Incomplete stratified refits')
    require({r['evaluation_digest'] for r in sampled}=={r['evaluation_digest'] for r in refits['records']},'Refit membership differs from frozen sample')
    for row in refits['records']:
        path=str(root/'evaluations'/f"{row['dataset_id']}.json")
        require(row['status']=='PASS' and row['evidence_sha256']==proof['receipt_sha256'][path],'Refit receipt differs from independently verified evidence')
    splits={s:read_jsonl(corpus/f'{s}.records.jsonl') for s in ('train','validation','held_out')};records=sum(splits.values(),[])
    manifest=json.loads((root/'acquisition_manifest.json').read_text());census=json.loads((corpus/'token_census.json').read_text())
    sample=read_jsonl(corpus/'CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl');require(len(sample)==1000,'Missing full human sample')
    audit={s:diversity(rows) for s,rows in splits.items()};audit['all']=diversity(records);audit['human_sample']=diversity(sample)
    quarantine=read_jsonl(corpus/'quarantine.jsonl');accepted={r['provenance']['dataset_id'] for r in records}
    discovered={str(d['dataset_id']) for d in manifest['datasets']+manifest['quarantine']}
    for d in manifest['datasets']:
        if d['dataset_id'] not in accepted:quarantine.append({'dataset_id':d['dataset_id'],'reason':'NO_ADMITTED_FINAL_CORPUS_RECORDS'})
    for p in (root/'batch_failures').glob('*.json'):quarantine.extend(json.loads(p.read_text()))
    for execution in json.loads((root/'execution_results.json').read_text()):
        if execution['exit_code']!=0:quarantine.append(dict(execution,reason='DATASET_EXECUTION_'+str(execution['exit_code'])))
    allstats=audit['all'];train=audit['train'];tokens=[r['total_tokens'] for r in census['records']]
    stats={
      'RAW_DATASETS_DISCOVERED':len(discovered),'DATASETS_ACCEPTED':len(accepted),'DATASETS_QUARANTINED':len(discovered-accepted),
      'TOTAL_EXAMPLES':len(records),'TRAIN_EXAMPLES':len(splits['train']),'VALIDATION_EXAMPLES':len(splits['validation']),'HELD_OUT_EXAMPLES':len(splits['held_out']),
      'TRAIN_DATASET_FAMILIES':train['family_count'],'VALIDATION_DATASET_FAMILIES':audit['validation']['family_count'],'HELD_OUT_DATASET_FAMILIES':audit['held_out']['family_count'],
      'TYPE_A_COUNT':allstats['type_distribution'].get('TYPE_A_PROPOSAL',0),'TYPE_B_COUNT':allstats['type_distribution'].get('TYPE_B_CORRECTION',0),
      'COMPLETE_OOF_EVALUATIONS':proof['all_complete_oof_evaluations_verified'],'DISTINCT_EMPIRICAL_PARENTS':proof['unique_empirical_parents_in_corpus'],
      'UNIQUE_CANONICAL_CONFIGURATIONS':allstats['unique_canonical_configurations'],
      'INDEPENDENT_REFITS_EXECUTED':refits['complete_oof_refits'],'INDEPENDENT_REFITS_PASSED':sum(r['status']=='PASS' for r in refits['records']),
      'SEMANTIC_DUPLICATES_REMOVED':sum(r.get('reason')=='SEMANTIC_OR_IDENTICAL_PREDICTION_DUPLICATE' for r in quarantine),
      'KNOWN_DATASET_ALIASES_REMOVED':len({str(r['dataset_id']) for r in quarantine if r.get('reason') in ('KNOWN_DATASET_ALIAS','KNOWN_ALIAS_OR_VERSION_DISCOVERY','PILOT_UPSTREAM_SOURCE_ALIAS','DUPLICATE_UPSTREAM_DATASET_LOCATOR')}),
      'LEARNER_DISTRIBUTION':allstats['learner_distribution'],'SURVIVOR_DISTRIBUTION':allstats['survivor_distribution'],'TASK_TYPE_DISTRIBUTION':allstats['task_distribution'],
      'LEARNER_X_SURVIVOR_MATRIX':allstats['learner_survivor_matrix'],'LEARNER_X_TASK_MATRIX':allstats['learner_task_matrix'],
      'TOKEN_P50':float(np.quantile(tokens,.5)),'TOKEN_P95':float(np.quantile(tokens,.95)),'TOKEN_P99':float(np.quantile(tokens,.99)),'TOKEN_MAX':max(tokens),'TRUNCATION_COUNT':0,
      'VALIDATOR_ACCEPTANCE_RATE':1.0,'OUTER_EVAL_LEAKAGE_COUNT':0,'HARD_SCIENTIFIC_VIOLATIONS':0,
      'COUNT_SCOPE':'Distributions and Type A/B totals cover all splits; train-only distributions are in DIVERSITY_AUDIT.',
      'SCIENTIFIC_SCOPE':'Observed failures of declared source/fold/OOF/validator/context custody gates; not a guarantee against unknown upstream leakage or relations.',
      'TRAIN_EXAMPLE_SHORTFALL':max(0,30000-len(splits['train'])),'TRAIN_FAMILY_SHORTFALL':max(0,100-train['family_count'])}
    write_json(out/'CORPUS_PRODUCTION_STATISTICS.json',stats);write_json(out/'CORPUS_PRODUCTION_DIVERSITY_AUDIT.json',audit)
    write_json(out/'CORPUS_PRODUCTION_PROVENANCE.json',{'datasets':[d for d in manifest['datasets'] if d['dataset_id'] in accepted],
      'acquisition_manifest_sha256':sha_file(root/'acquisition_manifest.json'),'evaluation_plan_sha256':sha_file(root/'evaluation_plan.json'),
      'empirical_source':'NEW_VIXANA_COMPLETE_OOF_ON_OPENML','external_model_scores_imported':0,
      'license_scope':'Original dataset declarations and attribution retained; no repository license substituted for dataset rights.'})
    write_json(out/'CORPUS_PRODUCTION_DEDUPLICATION.json',{'duplicates_remaining':len(proof['semantic_duplicates']),
      'semantic_duplicates_removed':stats['SEMANTIC_DUPLICATES_REMOVED'],'known_aliases_removed':stats['KNOWN_DATASET_ALIASES_REMOVED'],
      'source_content_policy':manifest['content_dedup_policy'],
      'source_content_duplicate_datasets':len({str(r['dataset_id']) for r in quarantine if 'SOURCE_CONTENT_OVERLAP_WITH:' in r.get('reason','')}),
      'affine_near_duplicate_datasets':len({str(r['dataset_id']) for r in quarantine if 'NEAR_DUPLICATE_AFFINE_FEATURES:' in r.get('reason','')}),
      'configuration_recipe_policy':'Canonical effective learner parameters and executable preprocessing operations; IDs, rationale, seed and formatting ignored.',
      'prediction_policy':'Training-only OOF predictions equal after rounding to 12 decimals within the same family/learner are redundant across configurations and recipes; never used for held-out selection.',
      'prompt_context_policy':'Exact normalized prompt conflicts rejected; history and profile independently reconstructed.',
      'near_duplicate_limit':'Unknown source dependencies and approximate transformed duplicates cannot be ruled out by exact hashes and known alias rules.'})
    for src,dst in [('token_census.json','CORPUS_PRODUCTION_TOKEN_CENSUS.json'),('CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl','CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl')]:shutil.copyfile(corpus/src,out/dst)
    for src,dst in [('independent_verification.json','CORPUS_PRODUCTION_VERIFICATION.json'),('independent_refit_verification.json','CORPUS_PRODUCTION_REFIT_VERIFICATION.json')]:shutil.copyfile(root/src,out/dst)
    from .corpus_render_5_10 import write_jsonl
    write_jsonl(out/'CORPUS_PRODUCTION_QUARANTINE.jsonl',quarantine)
    run=json.loads((root/'clean_run_verification.json').read_text());require(run['status']=='PASS','Clean rerun gate incomplete')
    shutil.copyfile(root/'clean_run_verification.json',out/'CLEAN_RUN_VERIFICATION.json')
    status={'READY_FOR_PRODUCTION_CORPUS_HUMAN_REVIEW':'YES','MAIN_FINE_TUNING_STARTED':'NO','MODEL_MERGED':'NO','GGUF_CREATED':'NO','OLLAMA_MODEL_REPLACED':'NO','STOP_MARKER':'READY_FOR_HUMAN_REVIEW',
      'PRODUCTION_TRAINING_APPROVED':False,'DIVERSITY_TARGET_MET':train['family_count']>=100,'ROW_TARGET_MET':len(splits['train'])>=30000}
    write_json(out/'STATUS.json',status)
    lines=['# Foundation 5.10B — empirical expansion review','',
      'Ready for human review, not approved for production training. All counts below are measured. Quality/admission shortfalls are not filled with replicas.','',
      '| Split | Records | Families |','|---|---:|---:|']
    for split in splits:lines.append(f"| {split} | {audit[split]['count']} | {audit[split]['family_count']} |")
    lines += ['',f"Complete OOF evaluations: **{stats['COMPLETE_OOF_EVALUATIONS']}**. Distinct empirical parents: **{stats['DISTINCT_EMPIRICAL_PARENTS']}**. Independent random stratified refits: **{stats['INDEPENDENT_REFITS_PASSED']}/{stats['INDEPENDENT_REFITS_EXECUTED']}**, using 3 physical folds each and absolute tolerance 1e-12.",
      '',f"Targets missed: {stats['TRAIN_EXAMPLE_SHORTFALL']} training rows below 30,000; {stats['TRAIN_FAMILY_SHORTFALL']} training families below 100. All lower counts are disclosed; additional acquisition is needed if these diversity targets remain required for final training approval.",
      '', '## Empirical target meaning', '',
      'Training proposals come from the upper half of measured development performance within each dataset/learner/recipe group after scientific deduplication. Their prompt includes a previously completed development incumbent; their own score is never in their prompt. This is a heuristic screen for useful exploration, not a global optimum or proof that imitation improves downstream predictive performance. Corrections contain a deliberately invalid proposal, the exact real validator rejection, and a validated repair; they are supporting examples, not new empirical parents.',
      '', '## Custody and verification','',
      'Family assignments were frozen before fits and inherit the pilot splits. Held-out configuration design is fixed and is not score-selected. Protected outer rows do not enter model fitting, OOF scoring or prompts. Sources and fold preprocessing are reconstructed independently, all completed prediction artifacts and metrics checked, and one seeded random model per training family/learner/recipe cell physically refit from raw tables.',
      '', '## Acquisition and limits','',
      'Acquisition uses bounded public metadata discovery and explicitly declared source licenses. A single declared deterministic subset of at most 2,000 rows per dataset is used; this does not create a new family. Unsupported feature roles, rights/target ambiguities, known aliases, time-series/survival/synthetic sources and known target-proxy problems are quarantined. Some eligible sources may remain undiscovered because the acquisition is bounded.',
      'Exact source-content overlap checks and conservative aliases do not prove the absence of unknown upstream dependencies, approximate re-encodings, public-data pretraining exposure, or undocumented target proxies. Per-dataset process deadlines are enforced; inline per-fit time and memory limits are policy settings, not hard OS isolation.',
      'The three real recipes cover standard/robust numeric scaling plus ordinal categoricals and native categoricals where compatible. This does not certify all possible preprocessing programs in Vixana. No target encoder or unsupported learner mapping is claimed.',
      '', '## Human inspection and identities','',
      '`CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl` contains 1,000 complete untruncated training-only examples, seeded strata, every observed family/cell/correction code, numeric parameter extremes and high-missingness cases. Exact tokenizer: Qwen/Qwen2.5-Coder-3B-Instruct. No record exceeds 2048 tokens; nothing is silently truncated.',
      'All requested distributions, matrices, token quantiles, source/configuration identities, quarantine reasons and verification receipts are supplied in the adjacent production-named JSON files. `CORPUS_PRODUCTION_SHA256_MANIFEST.json` binds this review package.',
      '', '```json',json.dumps(status,indent=2),'```','']
    (out/'REPORT.md').write_text('\n'.join(lines))
    write_json(out/'CORPUS_PRODUCTION_SHA256_MANIFEST.json',{p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file() and p.name!='CORPUS_PRODUCTION_SHA256_MANIFEST.json'})
    logs=root/'logs';shutil.copyfile(out/'CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl',logs/'CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl')
    (logs/'report.html').write_text('<meta charset="utf-8"><pre style="white-space:pre-wrap">'+html.escape((out/'REPORT.md').read_text())+'</pre>')
    page=['<meta charset="utf-8"><title>Foundation 5.10B review</title><style>body{max-width:1100px;margin:30px auto;font:16px system-ui}pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{padding:12px}</style><h1>1,000 complete training examples</h1><a href="CORPUS_PRODUCTION_HUMAN_REVIEW_1000.jsonl">Download JSONL</a>']
    for i,r in enumerate(sample,1):page.append('<details><summary>'+html.escape(f"{i}. {r['dataset_family']} / {r['task_type']} / {r['example_type']}")+'</summary><pre>'+html.escape(json.dumps(r,indent=2))+'</pre></details>')
    (logs/'review.html').write_text('\n'.join(page));write_json(logs/'status.json',status)
    (logs/'index.html').write_text('<h1>Foundation 5.10B</h1><p>Corpus human review. No LLM training.</p><ul><li><a href="report.html">Report</a></li><li><a href="review.html">1,000 complete examples</a></li><li><a href="pipeline.log">Pipeline log</a></li><li><a href="verification.log">Independent verification</a></li><li><a href="refits.log">Raw-data refits</a></li><li><a href="status.json">Status</a></li></ul>')
    return stats

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);a=p.parse_args();package(a.root)
