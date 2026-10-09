"""Explicit, non-destructive adapter evaluation using the production proposal boundary.

Foundation-5.9 artifacts are immutable historical evidence. New evaluations require
an explicit output directory and case contexts, and never overwrite the adapter.
Nothing here certifies OOF quality, split custody, or scientific correctness.
"""
from __future__ import annotations

import gc
import hashlib
import json
import platform
from importlib.metadata import version
from pathlib import Path
from typing import Any

from backend.automl.v6 import modeling_agent_boundary, modeling_registry, modeling_evaluation_evidence
from backend.automl.v6.contracts import TaskType
from backend.automl.v6.modeling_evaluation_evidence import (
    compare_evaluations, digest, evaluate_case, summarize_cases,
)

EXPECTED_BASE_MODEL = 'Qwen/Qwen2.5-Coder-3B-Instruct'
FOUNDATION_5_9_EVAL_SCHEMA_VERSION = 'vixana.v6.modeling-qwen-evaluation-5-9/2.0'


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def run_standalone_reload_and_eval(
    adapter_dir: str | Path = 'artifacts/llm_finetune/foundation_5_9',
    test_path: str | Path = 'artifacts/llm_finetune/dataset_v4/held_out_test.jsonl',
    baseline_path: str | Path = 'artifacts/llm_finetune/baseline/BASELINE_METRICS.json',
    f57_smoke_path: str | Path = 'artifacts/llm_finetune/modeling_qwen_5_7_smoke/EVALUATION_METRICS.json',
    base_model_name: str = EXPECTED_BASE_MODEL,
    device: str = 'cuda:0',
    *, output_dir: str | Path | None = None,
    case_context_path: str | Path | None = None,
    max_corrections: int = 0,
) -> dict[str, Any]:
    """Live evaluation must be explicitly authorized; ordinary tests use scripted callbacks.

    Context JSON maps example IDs to task_type, active_survivor_ids and prompt_sha256.
    Context is supplied by the evaluation owner, never inferred from generated proposals.
    The caller must independently verify its survivor descriptors and execution evidence.
    """
    if output_dir is None or case_context_path is None:
        raise ValueError('Explicit output_dir and case_context_path are required; historical artifacts are frozen')
    if base_model_name != EXPECTED_BASE_MODEL or device != 'cuda:0':
        raise ValueError('Foundation-5.9 evaluation requires the frozen base identity and cuda:0')
    if type(max_corrections) is not int or not 0 <= max_corrections <= 3:
        raise ValueError('max_corrections must be an integer in [0, 3]')
    adapter, test_file, output = Path(adapter_dir).resolve(), Path(test_path).resolve(), Path(output_dir).resolve()
    frozen_roots = (adapter, test_file.parent,
                    Path('artifacts/llm_finetune/dataset_v4').resolve(),
                    Path('artifacts/llm_finetune/foundation_5_9').resolve())
    if any(output == root or root in output.parents for root in frozen_roots):
        raise ValueError('Output directory must be outside all frozen inputs')
    if output.exists():
        raise FileExistsError('Use a new evaluation output directory')
    contexts = json.loads(Path(case_context_path).read_text())
    records = [json.loads(line) for line in test_file.read_text().splitlines() if line.strip()]
    ids = [r['example_id'] for r in records]
    if not records or len(set(ids)) != len(ids) or set(contexts) != set(ids):
        raise ValueError('Nonempty unique test IDs and exactly matching case contexts are required')
    prepared = []
    for record in records:
        ctx = contexts[record['example_id']]
        TaskType(ctx['task_type'])
        messages = record['conversations']
        if not messages or messages[0]['role'] != 'user':
            raise ValueError('Expected the original user prompt as the first message')
        prompt = messages[0]['content']
        if ctx['prompt_sha256'] != digest(prompt):
            raise ValueError('Case context does not match the prompt')
        survivors = ctx['active_survivor_ids']
        if not isinstance(survivors, list) or not survivors or any(not isinstance(s, str) or not s for s in survivors):
            raise ValueError('Explicit active survivors are required for every case')
        prepared.append((record['example_id'], prompt, ctx))
    weights = adapter / 'adapter_model.safetensors'
    adapter_sha = file_sha256(weights)
    manifest = json.loads((adapter / 'selected_checkpoint_manifest.json').read_text())
    if manifest.get('adapter_sha256') != adapter_sha:
        raise ValueError('ADAPTER_HASH_MISMATCH or missing frozen identity')
    config = json.loads((adapter / 'adapter_config.json').read_text())
    if config.get('base_model_name_or_path') != base_model_name:
        raise ValueError('Adapter base model identity mismatch')
    protocol = {
        'test_sha256': file_sha256(test_file), 'case_context_sha256': digest(contexts),
        'tokenizer_sha256': digest({name: file_sha256(adapter / name)
                                   for name in ('tokenizer.json', 'tokenizer_config.json', 'chat_template.jinja')}),
        'prompt_template_sha256': file_sha256(adapter / 'chat_template.jinja'),
        'validator_sha256': digest({m.__name__: file_sha256(Path(m.__file__))
                                   for m in (modeling_agent_boundary, modeling_registry)}),
        'decoding': {'do_sample': False, 'max_new_tokens': 512},
        'quantization': 'bnb-nf4-double-fp16', 'max_corrections': max_corrections,
        'evaluation_engine_sha256': digest({
            'runner': file_sha256(Path(__file__)),
            'evidence': file_sha256(Path(modeling_evaluation_evidence.__file__)),
        }),
        'runtime': {'python': platform.python_version(),
                    **{name: version(name) for name in ('torch', 'transformers', 'peft', 'bitsandbytes')}},
    }
    # Dependencies and GPU allocation are intentionally below all input/custody checks.
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

    tokenizer = AutoTokenizer.from_pretrained(str(adapter), local_files_only=True, padding_side='right')
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    base_model = model = None
    try:
        base_model = AutoModelForCausalLM.from_pretrained(
            base_model_name, local_files_only=True,
            quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type='nf4',
                                                  bnb_4bit_use_double_quant=True, bnb_4bit_compute_dtype=torch.float16),
            device_map={'': 0}, dtype=torch.float16)
        protocol['base_model_revision'] = getattr(base_model.config, '_commit_hash', None)
        if not protocol['base_model_revision']:
            raise ValueError('Base model revision could not be verified')
        model = PeftModel.from_pretrained(base_model, str(adapter))
        model.eval()
        if any(p.device.type != 'cuda' for p in model.parameters()):
            raise RuntimeError('ZERO_CPU_OFFLOAD_VIOLATION')

        def generate(messages):
            prompt = tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
            ids = tokenizer(prompt, return_tensors='pt', add_special_tokens=False).input_ids.to(device)
            with torch.no_grad():
                tokens = model.generate(input_ids=ids, **protocol['decoding'], pad_token_id=tokenizer.eos_token_id)
            return tokenizer.decode(tokens[0][len(ids[0]):], skip_special_tokens=True).strip()

        cases = [evaluate_case(example_id=case_id, prompt=prompt, task_type=ctx['task_type'],
                               survivor_ids=ctx['active_survivor_ids'], generate=generate,
                               max_corrections=max_corrections) for case_id, prompt, ctx in prepared]
        result = {**summarize_cases(cases), 'schema_version': FOUNDATION_5_9_EVAL_SCHEMA_VERSION,
                  'adapter_sha256': adapter_sha, 'evaluation_protocol': protocol, 'cases': cases}
        result['baseline_comparison'] = {
            'base_model': compare_evaluations(result, baseline_path),
            'f5_7_smoke': compare_evaluations(result, f57_smoke_path)}
        output.mkdir(parents=True, exist_ok=False)
        (output / 'held_out_evaluation.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
        return result
    finally:
        del model, base_model
        gc.collect()
        torch.cuda.empty_cache()


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--case-context-path', required=True)
    parser.add_argument('--max-corrections', type=int, default=0)
    args = parser.parse_args()
    result = run_standalone_reload_and_eval(**vars(args))
    print(json.dumps({k: v for k, v in result.items() if k != 'cases'}, indent=2))
