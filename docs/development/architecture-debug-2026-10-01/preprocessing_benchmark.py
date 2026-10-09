import json,sys,time
from backend.automl.v6.dataset_processing_profile import build_dataset_processing_profile
from backend.automl.v6.preprocessing_search import PreprocessingSearchEngine
from backend.automl.v6.preprocessing_executor import PreprocessingExecutor
n=48
data={'x':[float(i) for i in range(n)],'z':[float(i%7) for i in range(n)],'cat':['a','b','c']*(n//3)}
rows=[f'r{i}' for i in range(n)];y=[i%2 for i in range(n)];profile=build_dataset_processing_profile(data)
original=PreprocessingExecutor.fit;calls=[]
def fit(program,*args,**kwargs):
 calls.append((program.digest,kwargs.get('fold_identity')))
 return original(program,*args,**kwargs)
PreprocessingExecutor.fit=fit
start=time.perf_counter();result=PreprocessingSearchEngine().search(profile,data,rows,y,num_folds=3)
output={'fit_calls':len(calls),'unique_candidate_folds':len(set(calls)),'elapsed_seconds':time.perf_counter()-start,'scientific_digest':result.scientific_digest,'oof_digests':[x.digest for x in result.oof_prediction_artifacts],'survivors':[x.program_digest for x in result.survivors]}
open(sys.argv[1],'w').write(json.dumps(output,indent=2)+'\n');print(json.dumps(output))
