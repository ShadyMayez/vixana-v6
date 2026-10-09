"""Merge a fresh sealed evaluation extension; keep train/validation/sample byte-identical."""
from pathlib import Path
import json
from transformers import AutoTokenizer
from backend.automl.v6.corpus_render_5_10 import base_records,write_jsonl
from backend.automl.v6.corpus_acquisition_5_10 import sha_file,write_json
from backend.automl.v6.modeling_corpus_preflight import training_messages,chat_token_ids,audit_records,token_census

def merge():
    root=Path('artifacts/llm_finetune/foundation_5_10');corpus=root/'corpus';extension=root/'heldout_extension'
    if (root/'heldout_extension_verification.json').exists():raise FileExistsError('Held-out extension already merged')
    before={f:sha_file(corpus/f) for f in ['train.jsonl','train.records.jsonl','validation.jsonl','validation.records.jsonl','human_review_500.jsonl']}
    extra,failures=base_records(extension)
    tokenizer=AutoTokenizer.from_pretrained('artifacts/llm_finetune/foundation_5_9',local_files_only=True)
    assert all(r['split']=='held_out' and not r.get('correction') for r in extra)
    assert all(len(chat_token_ids(tokenizer,training_messages(r)))<=2048 for r in extra)
    records=[]
    for split in ['train','validation','held_out']:
     records += [json.loads(line) for line in (corpus/f'{split}.records.jsonl').read_text().splitlines()]
    assert not {r['example_id'] for r in records}&{r['example_id'] for r in extra}
    records+=extra
    families=json.loads((corpus/'family_splits.json').read_text())
    new=json.loads((extension/'acquisition_manifest.json').read_text())['split_assignments']
    assert not set(families)&set(new)
    families.update(new)
    heldout=[r for r in records if r['split']=='held_out']
    write_jsonl(corpus/'held_out.records.jsonl',heldout)
    write_jsonl(corpus/'held_out.jsonl',[{'example_id':r['example_id'],'conversations':training_messages(r)} for r in heldout])
    write_json(corpus/'family_splits.json',families)
    quarantine=[json.loads(line) for line in (corpus/'quarantine.jsonl').read_text().splitlines()]+failures
    write_jsonl(corpus/'quarantine.jsonl',quarantine)
    audit=audit_records(records,family_splits=families);assert audit['preflight_status']=='PASS'
    write_json(corpus/'preflight.json',audit)
    old=json.loads((corpus/'token_census.json').read_text());census=token_census(records,tokenizer=tokenizer)
    for key in ['exact_tokenizer','tokenizer_files','tokenizer_identity_certification']:census[key]=old[key]
    write_json(corpus/'token_census.json',census)
    write_json(corpus/'sha256_manifest.json',{p.name:sha_file(p) for p in sorted(corpus.iterdir()) if p.is_file() and p.name!='sha256_manifest.json'})
    after={f:sha_file(corpus/f) for f in before};assert before==after
    write_json(root/'heldout_extension_verification.json',{'new_families':new,'added_held_out_records':len(extra),
     'training_validation_and_inspection_unchanged':True,'sha256_before':before,'sha256_after':after,
     'training_semantic_duplicate_repair_preceded_this_extension':True})
    print('MERGED fresh heldout records',len(extra),'total',len(records))

if __name__=='__main__':merge()
