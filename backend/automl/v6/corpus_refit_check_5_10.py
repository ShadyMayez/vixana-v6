"""Independent measured-model replay on one training case per task/learner/recipe cell."""
from pathlib import Path
import json

import numpy as np
from threadpoolctl import threadpool_limits

from .canonical import canonical_digest
from .contracts import MetricDirection,MetricSpec,TaskSpec,TaskType
from .corpus_acquisition_5_10 import write_json,sha_file
from .corpus_verify_5_10 import candidate_from_dict,deserialize_program,require
from .modeling_search import ModelingSearchBudget,ModelingSearchEngine
from .preprocessing_search import DevelopmentOOFFold,SurvivorRecipeDescriptor


def refit_checks(root=Path('artifacts/llm_finetune/foundation_5_10')):
    manifest=json.loads((root/'acquisition_manifest.json').read_text())
    checked=set();results=[]
    with threadpool_limits(limits=1):
        for desc in sorted(manifest['datasets'],key=lambda d:int(d['dataset_id'])):
            if desc['split']!='train':continue
            path=root/'evaluations'/f"{desc['dataset_id']}.json"
            if not path.exists():continue
            receipt=json.loads(path.read_text())
            payload=json.loads(Path(desc['data_path']).read_text())
            dev=receipt['development_indices'];ids=tuple(f'r{i}' for i in dev)
            targets=[payload['targets'][i] for i in dev]
            data={k:[v[i] for i in dev] for k,v in payload['data'].items()}
            task=TaskType(payload['task_type'])
            metric='rmse' if task is TaskType.REGRESSION else 'roc_auc' if task is TaskType.BINARY else 'log_loss'
            direction=MetricDirection.MAXIMIZE if metric=='roc_auc' else MetricDirection.MINIMIZE
            spec=TaskSpec(task_id=f"data_{desc['dataset_id']}",task_type=task,target_column='target',
                metric=MetricSpec(metric_id=metric,direction=direction,objective_id=metric,reporting_name=metric),
                class_labels=tuple(sorted(set(targets))) if task is not TaskType.REGRESSION else ())
            folds=tuple(DevelopmentOOFFold(f['fold_idx'],f['fold_id'],tuple(f['fold_train_row_ids']),tuple(f['fold_val_row_ids']),f['fold_digest']) for f in receipt['inner_folds'])
            survivors=tuple(SurvivorRecipeDescriptor(s['candidate_id'],s['program_digest'],deserialize_program(s['program']),
                      tuple(s['champion_for_probe_families']),s['best_probe_id'],s['best_metric_value'],s['selection_reason']) for s in receipt['preprocessing_survivors'])
            by_digest={s.program_digest:s for s in survivors}
            for old in receipt['all_evaluations']:
                if old['status']!='COMPLETED':continue
                candidate=candidate_from_dict(old['candidate'])
                key=(task.value,candidate.learner_id,by_digest[candidate.preprocessing_recipe_digest].candidate_id)
                if key in checked:continue
                rebuilt=ModelingSearchEngine.search(outer_train_data=data,outer_train_row_ids=ids,
                   outer_train_targets=targets,task_spec=spec,preprocessing_survivors=survivors,
                   dataset_fingerprint=desc['dataset_sha256'],outer_train_fingerprint=receipt['provenance']['outer_train_fingerprint'],
                   inner_folds=folds,custom_candidates=[candidate],seed=510,isolate_worker=False,
                   resource_policy={'thread_limit':1,'memory_limit_bytes':1024**3},
                   budget=ModelingSearchBudget(max_candidates=1,max_fits=3,thread_limit=1))
                new=rebuilt.winning_evaluation
                require(new.evaluation_digest==old['evaluation_digest'],'Refit experiment identity changed')
                require(np.allclose(new.oof_artifact.predictions,old['oof_artifact']['predictions'],rtol=0,atol=1e-12),'Independent predictions differ')
                require(abs(new.primary_oof_metric-old['primary_oof_metric'])<=1e-12,'Independent metric differs')
                checked.add(key);results.append({'cell':key,'dataset_id':desc['dataset_id'],
                  'evaluation_digest':new.evaluation_digest,'source_evidence_sha256':sha_file(path),
                  'metric':new.primary_oof_metric,'prediction_absolute_tolerance':1e-12,'status':'PASS'})
                print('REFIT VERIFIED',key,flush=True)
    write_json(root/'independent_refit_verification.json',{'status':'PASS','complete_oof_refits':len(results),
      'actual_model_fits':3*len(results),'records':results,'selection':'First completed training-only case per task/learner/recipe cell, no performance selection'})


if __name__=='__main__':refit_checks()
