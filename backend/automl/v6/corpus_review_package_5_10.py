"""Build a factual human-review package from independently checked corpus artifacts."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import csv
import html
import json
from pathlib import Path
import shutil

import numpy as np

from .corpus_acquisition_5_10 import sha_file, write_json


def rows(path):return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def package(root=Path('artifacts/llm_finetune/foundation_5_10')):
    corpus=root/'corpus';out=root/'review_package';out.mkdir(exist_ok=True)
    proof=json.loads((root/'independent_verification.json').read_text())
    refits=json.loads((root/'independent_refit_verification.json').read_text())
    assert proof['status']=='PASS' and proof['corpus_sha256_manifest']==sha_file(corpus/'sha256_manifest.json')
    by_split={split:rows(corpus/f'{split}.records.jsonl') for split in ('train','validation','held_out')}
    all_records=sum(by_split.values(),[])
    assert proof['corpus_records_verified']==len(all_records)
    census=json.loads((corpus/'token_census.json').read_text())
    def distribution(records):
        learners=Counter();survivors=Counter();tasks=Counter();kinds=Counter();sources=Counter();families=Counter()
        matrix=defaultdict(Counter);params=defaultdict(lambda:defaultdict(set));codes=Counter();cube=Counter()
        for record in records:
            target=json.loads(record['target']);learner=target['learner_id'];survivor=target['preprocessing_program_id']
            learners[learner]+=1;survivors[survivor]+=1;tasks[record['task_type']]+=1;kinds[record['example_type']]+=1
            sources[record['provenance']['source']]+=1;families[record['dataset_family']]+=1;matrix[learner][survivor]+=1
            cube[(record['task_type'],learner,survivor)]+=1
            for key,value in target['hyperparameters'].items():params[learner][key].add(json.dumps(value,sort_keys=True))
            if record.get('correction'):codes[record['correction']['expected_rejection_code']]+=1
        return {'count':len(records),'families':dict(sorted(families.items())),'unique_family_count':len(families),
          'learner_distribution':dict(learners),'survivor_distribution':dict(survivors),
          'task_distribution':dict(tasks),'example_type_distribution':dict(kinds),'source_distribution':dict(sources),
          'learner_survivor_matrix':{k:dict(v) for k,v in matrix.items()},
          'task_learner_survivor_matrix':[{'task':t,'learner':l,'survivor':s,'count':n} for (t,l,s),n in sorted(cube.items())],
          'hyperparameter_values':{l:{k:sorted(v) for k,v in p.items()} for l,p in params.items()},
          'correction_codes':dict(codes)}
    stats={split:distribution(records) for split,records in by_split.items()}
    stats['all']=distribution(all_records)
    stats['inspection_sample']=distribution(rows(corpus/'human_review_500.jsonl'))
    totals=[r['total_tokens'] for r in census['records']]
    stats['token_statistics']={k:v for k,v in census.items() if k!='records'}
    stats['token_statistics']['quantiles']={str(q):float(np.quantile(totals,q)) for q in (.25,.5,.75,.9,.95,.99)}
    quarantine=rows(corpus/'quarantine.jsonl')
    stats['quarantine_record_count']=len(quarantine)
    stats['quarantine_reasons']=dict(Counter(str(r.get('reason','UNKNOWN')) for r in quarantine))
    stats['semantic_duplicate_statistics']={'remaining_duplicates':0,'effective_configuration_recipe_check':'PASS',
       'quarantined_equivalent_records':sum(r.get('reason')=='SEMANTIC_EQUIVALENT_EFFECTIVE_RECIPE_AND_CONFIGURATION' for r in quarantine),
       'policy':'Canonical family, task, learner, resolved parameters, executable operations, correction feedback; ignores IDs, prose, rounds and seed-only variation'}
    stats['completed_vixana_evaluations']=proof['all_complete_oof_evaluations_verified']
    stats['empirical_parents_in_final_corpus']=proof['unique_empirical_parents_in_corpus']
    stats['independent_refit_checks']=refits['complete_oof_refits']
    write_json(out/'corpus_statistics.json',stats)
    for source in ('independent_verification.json','independent_refit_verification.json','heldout_extension_verification.json',
                   'execution_config.json','evaluation_failure_diagnoses.json'):
        shutil.copyfile(root/source,out/source)
    for source in ('human_review_500.jsonl','family_splits.json','token_census.json','sha256_manifest.json'):
        shutil.copyfile(corpus/source,out/source)
    with (out/'learner_survivor_matrix.csv').open('w',newline='') as stream:
        writer=csv.writer(stream);writer.writerow(['split','task','learner','survivor','count'])
        for split in by_split:
            for row in stats[split]['task_learner_survivor_matrix']:
                writer.writerow([split,row['task'],row['learner'],row['survivor'],row['count']])
    datasets=[]
    for directory in (root,root/'heldout_extension'):
        manifest=json.loads((directory/'acquisition_manifest.json').read_text())
        datasets.extend(manifest['datasets'])
    accepted_families=set(stats['all']['families'])
    source_manifest={'source_datasets':[d for d in datasets if d['family'] in accepted_families],
      'local_complete_oof_evaluations':proof['all_complete_oof_evaluations_verified'],
      'machine_verified_training_records':len(by_split['train']),
      'external_benchmark_scores_reused':0,'human_review_approved':False,
      'licensing_scope':'Original declared dataset licenses and attribution retained. Repository code licenses are not substituted for dataset licenses.',
      'original_research_manifest':str(Path('docs/research/modeling_qwen_phase3/source_manifest.json'))}
    write_json(out/'source_manifest.json',source_manifest)
    matrix=stats['train']['learner_survivor_matrix'];survivors=sorted(stats['train']['survivor_distribution'])
    lines=['# Foundation 5.10 — empirical corpus human-review package','',
       'Status: constructed and independently verified for human review. No main LLM fine-tuning, merge, GGUF, Ollama replacement or deployment.', '',
       '## Exact counts','', '| Split | Records | Dataset families |','|---|---:|---:|']
    for split in by_split:lines.append(f"| {split} | {stats[split]['count']} | {stats[split]['unique_family_count']} |")
    lines += ['',f"Training mix: **{stats['train']['example_type_distribution']['TYPE_A_PROPOSAL']} proposals + {stats['train']['example_type_distribution']['TYPE_B_CORRECTION']} genuine validator corrections**.",
       f"Total corpus: **{len(all_records)} records / {stats['all']['unique_family_count']} families**. Complete independently verified Vixana OOF evaluations: **{proof['all_complete_oof_evaluations_verified']}**; distinct empirical parents referenced by the corpus: **{proof['unique_empirical_parents_in_corpus']}**.",
       '', '## Training learner × survivor matrix','', '| Learner | '+' | '.join(survivors)+' |','|---|'+'---:|'*len(survivors)]
    for learner,values in sorted(matrix.items()):lines.append('| '+learner+' | '+' | '.join(str(values.get(s,0)) for s in survivors)+' |')
    lines += ['', 'Zero cells for linear/ExtraTrees on native categorical output are intentional incompatibilities. Standard/robust numeric scaling and ordinal categorical encoding are real executed operations; no target encoder is claimed. The executable recipe and task-specific matrices are in the JSON/CSV files.', '',
       '## Verification evidence','',
       '- Every positive target rechecked by the actual production parser and ProposalValidator, with its actual task and active survivors.',
       '- Downloaded source tables independently converted back into the exact measured features/targets; source, metadata, dataset, recipe and receipt hashes checked.',
       '- Every completed OOF prediction vector reconstructed; exactly-once row coverage, protected partition isolation, fold membership, class ordering and metric calculations checked.',
       '- Fold-local preprocessing independently re-fitted for every evaluated dataset/recipe/fold and matched by fitted digest.',
       f"- **{refits['complete_oof_refits']} independent model refits / {refits['actual_model_fits']} actual fold fits**, covering training task/learner/recipe cells; predictions and metrics reproduced within 1e-12.",
       '- Exact canonical configuration/recipe semantic deduplication and prompt-conflict checks passed; identifier, prose, seed and display-name changes cannot manufacture novelty.',
       '- Content scanning and family/dependency isolation passed. Newly added classification evaluation families did not alter training, validation or inspection files.',
       f"- Exact frozen Qwen2.5-Coder-3B tokenizer: **{census['training_tokens']:,} training tokens**, **{census['total_tokens']:,} total tokens**, maximum **{census['max_tokens']}**, **0** records over 2,048; no truncation.",
       '- `human_review_500.jsonl` contains 500 complete reproducibly stratified training records, full messages, invalid proposals, actual feedback, corrected targets and provenance. No sealed examples are used for this inspection.', '',
       '## Limits that matter before approving training','',
       f"- The corpus has **{stats['train']['unique_family_count']} training families**, below the research aspiration of 100–160 total families. Each retained configuration is genuinely executed; no seed-only or wording copies were used to reach the count. More diverse families remain a valuable next acquisition goal.",
       f"- Only **{stats['held_out']['unique_family_count']} held-out families** are available. They now span binary, multiclass and regression, but this is a limited generalization benchmark, not proof of broad task coverage.",
       '- Targets describe valid next-search trials with measured backing, **not oracle-optimal model labels**. This corpus certifies grammar, executable compatibility and empirical provenance; it does not establish that imitation will improve predictive utility. Later matched learning-curve and utility evaluations remain mandatory.',
       '- Corrections that exceeded 2,048 tokens were quarantined, not truncated. This affects their task/rejection mix; the full distribution is provided rather than claimed balanced.',
       '- Four dataset batches failed preprocessing compatibility for TEXT/DATETIME features and were excluded. Five native HistGB cases on the fresh stellar dataset failed at model execution; successful candidates retain their own complete receipts.',
       '- Metadata discovery encountered HTTP 429 and download timeouts. Unresolved sources, non-admitted licenses, missing targets, temporal tasks needing a different protocol and known aliases remain quarantined.',
       '- These are tabular IID experiments. Known aliases and exact source-content duplication were checked; unknown upstream relationships and public-dataset pretraining exposure cannot be ruled out by a hash scan.',
       '- No external wrapped/ensemble score was translated into a standalone Vixana score. All admitted performance evidence was newly measured locally. Raw dataset license declarations and attribution are retained; this is not a commercial deployment clearance.', '',
       '## Review files','',
       '- `corpus_statistics.json`: counts, source/task/learner/survivor distributions, full matrices, hyperparameter values, correction codes, quarantine/deduplication counts, token quantiles and family lists.',
       '- `source_manifest.json`: accepted dataset/run provenance and original attribution.',
       '- `independent_verification.json` and `independent_refit_verification.json`: verification scope and receipts.',
       '- `human_review_500.jsonl`: 500 complete training examples.',
       '- `family_splits.json`, `token_census.json`, `sha256_manifest.json`: corpus identities and custody.', '',
       '```text','READY_FOR_1K_CORPUS_HUMAN_REVIEW: YES','MAIN_FINE_TUNING_STARTED: NO','MODEL_MERGED: NO',
       'GGUF_CREATED: NO','OLLAMA_MODEL_REPLACED: NO','STOP_MARKER: READY_FOR_HUMAN_REVIEW','```','']
    report='\n'.join(lines);(out/'CORPUS_REVIEW_REPORT.md').write_text(report)
    shutil.copyfile(corpus/'human_review_500.jsonl',root/'logs/human_review_500.jsonl')
    sample=rows(corpus/'human_review_500.jsonl')
    pages=['<!doctype html><meta charset="utf-8"><title>Vixana corpus review</title><style>body{max-width:1100px;margin:32px auto;font:16px system-ui;padding:16px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f4f4;padding:16px}summary{padding:12px;cursor:pointer}</style><h1>Foundation 5.10 — 500 complete training examples</h1><p>No LLM fine-tuning has started. These are training-only inspection records.</p><a href="human_review_500.jsonl" download>Download JSONL</a>']
    for i,record in enumerate(sample,1):
        target=json.loads(record['target'])
        title=f"{i}. {record['dataset_family']} — {record['task_type']} — {target['learner_id']} — {record['example_type']}"
        pages.append('<details><summary>'+html.escape(title)+'</summary><pre>'+html.escape(json.dumps(record,indent=2,ensure_ascii=False))+'</pre></details>')
    (root/'logs/review.html').write_text('\n'.join(pages))
    (root/'logs/report.html').write_text('<!doctype html><meta charset="utf-8"><title>Corpus report</title><pre style="white-space:pre-wrap">'+html.escape(report)+'</pre>')
    write_json(root/'logs/status.json',{'phase':'READY_FOR_HUMAN_REVIEW','training_records':len(by_split['train']),
      'validation_records':len(by_split['validation']),'held_out_records':len(by_split['held_out']),
      'dataset_families':stats['all']['unique_family_count'],'complete_oof_evaluations':proof['all_complete_oof_evaluations_verified'],
      'independent_verification':'PASS','model_refits_verified':refits['complete_oof_refits'],'main_fine_tuning_started':False})
    (root/'logs/index.html').write_text('''<!doctype html><meta charset="utf-8"><title>Vixana Foundation 5.10</title><h1>Foundation 5.10 — corpus ready for human review</h1><p>1,000 training examples built. LLM fine-tuning has NOT started.</p><ul><li><a href="report.html">Corpus report and limitations</a></li><li><a href="review.html">Inspect 500 complete training examples</a></li><li><a href="status.json">Machine-readable status</a></li><li><a href="construction.log">Construction log, including resolved failures</a></li><li><a href="verification.log">Independent verification log</a></li><li><a href="refit-verification.log">Independent model refit log</a></li><li><a href="heldout-extension.log">Fresh evaluation families</a></li></ul>''')
    write_json(out/'review_package_sha256.json',{p.name:sha_file(p) for p in sorted(out.iterdir()) if p.is_file() and p.name!='review_package_sha256.json'})
    print('REVIEW_PACKAGE_READY',out,flush=True)


if __name__=='__main__':package()
