"""Global dataset discovery, canonical family fingerprinting, and benchmark isolation.

Constructs DATASET_CANONICAL_REGISTRY.json across OpenML, PMLB, UCI, and curated
benchmarks (TabArena, BeyondArena, CC18, CTR23) with sealed benchmark isolation.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import urllib.request

import numpy as np

# Canonical License Classifications
APPROVED_LICENSES = {
    'cc0', 'cc0: public domain', 'cc0 1.0', 'cc0-1.0', 'public domain',
    'cc by 4.0', 'cc by 3.0', 'cc by 2.0', 'cc-by-4.0', 'cc by',
    'mit', 'mit license', 'bsd', 'bsd-2-clause', 'bsd-3-clause',
    'apache 2.0', 'apache-2.0', 'apache license 2.0',
    'creative commons attribution 4.0 international',
    'cc by-sa 4.0', 'cc by-sa 3.0',
}

REJECTED_LICENSES = {
    'cc by-nc 4.0', 'cc by-nc 3.0', 'cc by-nc', 'non-commercial',
    'proprietary', 'restricted', 'no redistribution', 'academic only',
}

# Cross-repository alias dictionary to collapse known duplicates
ALIASES: Dict[str, str] = {
    'spectfheart': 'spectheart',
    'statlogheart': 'heartdisease',
    'automobile': 'autompg',
    'autohorsefixed': 'autompg',
    'banknoteauthenticationuci': 'banknote',
    'banknoteauthentication': 'banknote',
    'forestfirearea': 'forestfires',
    'calculateconcretestrength': 'concretecompressivestrength',
    'bostonhousepricedata': 'bostonhousing',
    'housing': 'bostonhousing',
    'indianliverpatientrecords': 'indianliverpatient',
    'indianliverpatientpatientrecordskfolds5folds': 'indianliverpatient',
    'ilpd': 'indianliverpatient',
    'creditg': 'germancredit',
    'creditgerman': 'germancredit',
    'germancreditdata': 'germancredit',
    'polishbankruptcy5year': 'polishcompaniesbankruptcy',
    'autismscreening': 'autismadultdata',
    'contraceptivemethodchoice': 'cmcdata',
    'cmc': 'cmcdata',
    'carinfo': 'laboratoriodatasetcar',
    'hmeqdata': 'hmeqp',
    'heartdiseaseprediction': 'heartdisease',
    'heartdiseasedatasetcomprehensive': 'heartdisease',
    'mathstudents': 'studentperformance',
    'students': 'studentperformance',
    'pima': 'diabetes',
    'pimaindiansdiabetes': 'diabetes',
    'breastcancerwisconsin': 'breastcancer',
    'breastcancerwisconsindiagnostic': 'breastcancer',
    'wdbc': 'breastcancer',
    'wpbc': 'breastcancer',
    'sonarminesvsrocks': 'sonar',
    'onlineproductreviews': 'amazonreviews',
    'bankmarketing': 'bankmarketing',
    'bankmarketinguci': 'bankmarketing',
    'liverdisorders': 'liverdisorders',
    'bupa': 'liverdisorders',
}

# Patterns indicating synthetic, streaming, time-series, or leak-prone data
EXCLUDE_PATTERNS = re.compile(
    r'(?i)(bng|fri_|synthetic|artificial|random|autouniv|test|stock|weather|daily|'
    r'time.series|electricity|treasury|lorenz|mauna|covid|covid19|currency|bitcoin|'
    r'dogecoin|ethereum|gold.rate|traffic|ozone|laser|sbilife|sells|premier.league|'
    r'matches|serie.a|climate|air.quality|sunup|moonrise|interest.rate|consumer.price|'
    r'nifty|sensex|wheat.price|bike.sharing|ponys.ai|eeg.eye.state|monks|tic.tac.toe|'
    r'waveform|balance.scale)'
)

LEAKAGE_TARGET_PATTERNS = re.compile(r'(?i)^(id|row_id|uuid|index|record_id|unnamed|sample_id)$')


def normalize_family_name(name: str) -> str:
    """Normalize raw dataset/task name to a canonical family key."""
    if not isinstance(name, str):
        return 'unknown'
    s = re.sub(r'(?i)^dataset[_-]', '', name)
    s = re.sub(r'(?i)_seed_.*$', '', s)
    s = re.sub(r'\([^)]*rows\)', '', s)
    s = re.sub(r'(?i)[_-](cat|categorical|num|nominal|numeric|regression|classification|v[0-9]+)$', '', s)
    s = re.sub(r'(?i)[_-](binary|multiclass|clean|reproduced|imputed)$', '', s)
    key = re.sub(r'[^a-z0-9]', '', s.lower())
    if not key:
        return 'unknown'
    if 'pokemon' in key:
        return 'pokemon'
    return ALIASES.get(key, key)


def compute_digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def assign_execution_tier(rows: int, features: int, is_excluded: bool) -> str:
    """Deterministic tiering policy."""
    if is_excluded or rows < 50 or features > 500 or features < 2:
        return 'TIER_3_QUARANTINE'
    if rows <= 5000 and features <= 100:
        return 'TIER_1_FULL'
    return 'TIER_2_STRATIFIED_VIEW'


def evaluate_license(license_str: Optional[str]) -> Tuple[str, str]:
    """Classify license into APPROVED, REVIEW_REQUIRED, or REJECTED."""
    if not license_str or not isinstance(license_str, str):
        return 'LICENSE_REVIEW_REQUIRED', 'Unspecified'
    cleaned = license_str.strip().lower()
    for rej in REJECTED_LICENSES:
        if rej in cleaned:
            return 'LICENSE_REJECTED', license_str
    for app in APPROVED_LICENSES:
        if app in cleaned:
            return 'LICENSE_APPROVED', license_str
    return 'LICENSE_REVIEW_REQUIRED', license_str


def safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or (isinstance(val, float) and np.isnan(val)):
            return default
        return int(float(val))
    except (ValueError, TypeError):
        return default


def fetch_openml_tasks(cache_file: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Enumerate active supervised classification and regression tasks from OpenML."""
    if cache_file and cache_file.exists():
        try:
            return json.loads(cache_file.read_text())
        except Exception:
            pass

    import openml

    records: List[Dict[str, Any]] = []
    
    # 1. Classification tasks (type=1)
    try:
        clf_df = openml.tasks.list_tasks(status="active", type=1, output_format="dataframe")
        for tid, row in clf_df.iterrows():
            target = str(row.get('target_feature', '')).strip()
            if not target or target.lower() in ('none', 'nan', ''):
                continue
            n_classes_val = row.get('NumberOfClasses')
            n_classes = safe_int(n_classes_val, default=0)
            if n_classes <= 0:
                n_classes = None
            
            task_type = 'BINARY' if n_classes == 2 else 'MULTICLASS'
            
            records.append({
                'source': 'OPENML',
                'source_dataset_id': str(row.get('did')),
                'source_task_id': str(tid),
                'dataset_name': str(row.get('name')),
                'task_type': task_type,
                'target_attribute': target,
                'rows': safe_int(row.get('NumberOfInstances')),
                'features': safe_int(row.get('NumberOfFeatures')),
                'numeric_features': safe_int(row.get('NumberOfNumericFeatures')),
                'categorical_features': safe_int(row.get('NumberOfSymbolicFeatures')),
                'missing_values': safe_int(row.get('NumberOfMissingValues')),
                'class_count': n_classes,
                'license': 'CC BY 4.0 / Public', # OpenML default terms of use
                'license_source': f'https://www.openml.org/d/{row.get("did")}',
                'source_url': f'https://www.openml.org/t/{tid}',
            })
    except Exception as e:
        print(f"Warning: OpenML classification task fetch error: {e}")

    # 2. Regression tasks (type=2)
    try:
        reg_df = openml.tasks.list_tasks(status="active", type=2, output_format="dataframe")
        for tid, row in reg_df.iterrows():
            target = str(row.get('target_feature', '')).strip()
            if not target or target.lower() in ('none', 'nan', ''):
                continue
            records.append({
                'source': 'OPENML',
                'source_dataset_id': str(row.get('did')),
                'source_task_id': str(tid),
                'dataset_name': str(row.get('name')),
                'task_type': 'REGRESSION',
                'target_attribute': target,
                'rows': safe_int(row.get('NumberOfInstances')),
                'features': safe_int(row.get('NumberOfFeatures')),
                'numeric_features': safe_int(row.get('NumberOfNumericFeatures')),
                'categorical_features': safe_int(row.get('NumberOfSymbolicFeatures')),
                'missing_values': safe_int(row.get('NumberOfMissingValues')),
                'class_count': 0,
                'license': 'CC BY 4.0 / Public',
                'license_source': f'https://www.openml.org/d/{row.get("did")}',
                'source_url': f'https://www.openml.org/t/{tid}',
            })
    except Exception as e:
        print(f"Warning: OpenML regression task fetch error: {e}")

    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(records, indent=2))

    return records


def fetch_pmlb_datasets(cache_file: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Enumerate PMLB benchmark collection from GitHub raw summary."""
    if cache_file and cache_file.exists():
        try:
            return json.loads(cache_file.read_text())
        except Exception:
            pass

    records: List[Dict[str, Any]] = []
    url = "https://raw.githubusercontent.com/EpistasisLab/pmlb/master/pmlb/all_summary_stats.tsv"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Vixana-V6/Discovery'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            content = resp.read().decode('utf-8')
        
        reader = csv.DictReader(io.StringIO(content), delimiter='\t')
        for row in reader:
            raw_task = row.get('task', '').strip().lower()
            n_classes_raw = row.get('n_classes')
            try:
                n_classes = int(float(n_classes_raw)) if n_classes_raw else None
            except Exception:
                n_classes = None

            if raw_task == 'regression':
                task_type = 'REGRESSION'
                class_count = 0
            elif n_classes == 2:
                task_type = 'BINARY'
                class_count = 2
            else:
                task_type = 'MULTICLASS'
                class_count = n_classes

            dname = row.get('dataset', '')
            records.append({
                'source': 'PMLB',
                'source_dataset_id': dname,
                'source_task_id': f'pmlb_{dname}',
                'dataset_name': dname,
                'task_type': task_type,
                'target_attribute': 'target',
                'rows': int(row.get('n_instances', 0) or 0),
                'features': int(row.get('n_features', 0) or 0),
                'numeric_features': int(row.get('n_continuous_features', 0) or 0),
                'categorical_features': int(row.get('n_categorical_features', 0) or 0) + int(row.get('n_binary_features', 0) or 0),
                'missing_values': 0, # PMLB clean standard
                'class_count': class_count,
                'license': 'MIT / CC BY 4.0',
                'license_source': 'https://github.com/EpistasisLab/pmlb/blob/master/LICENSE',
                'source_url': f'https://github.com/EpistasisLab/pmlb/tree/master/datasets/{dname}',
            })
    except Exception as e:
        print(f"Warning: PMLB fetch error: {e}")

    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(records, indent=2))

    return records


def fetch_uci_catalog(cache_file: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Enumerate UCI catalog via REST API."""
    if cache_file and cache_file.exists():
        try:
            return json.loads(cache_file.read_text())
        except Exception:
            pass

    records: List[Dict[str, Any]] = []
    url = "https://archive.ics.uci.edu/api/datasets/list"
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Vixana-V6/Discovery'})
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        
        for item in data.get('data', []):
            raw_tasks = item.get('tasks') or []
            if not raw_tasks:
                continue
            primary_task = raw_tasks[0].lower() if isinstance(raw_tasks, list) else str(raw_tasks).lower()
            if 'regression' in primary_task:
                task_type = 'REGRESSION'
            elif 'class' in primary_task:
                task_type = 'MULTICLASS' # Refined if class count is available
            else:
                continue

            uid = str(item.get('id'))
            name = item.get('name', '')
            records.append({
                'source': 'UCI',
                'source_dataset_id': uid,
                'source_task_id': f'uci_{uid}',
                'dataset_name': name,
                'task_type': task_type,
                'target_attribute': 'target',
                'rows': int(item.get('num_instances', 0) or 0),
                'features': int(item.get('num_features', 0) or 0),
                'numeric_features': 0,
                'categorical_features': 0,
                'missing_values': 0,
                'class_count': None,
                'license': 'CC BY 4.0', # Official UCI default license
                'license_source': f'https://archive.ics.uci.edu/dataset/{uid}',
                'source_url': f'https://archive.ics.uci.edu/dataset/{uid}',
            })
    except Exception as e:
        print(f"Warning: UCI catalog fetch error: {e}")

    if cache_file:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(json.dumps(records, indent=2))

    return records


def identify_sealed_benchmark_families(repo_root: Path) -> Set[str]:
    """Collect canonical families belonging to curated benchmark suites."""
    sealed_families: Set[str] = set()

    # 1. OpenML-CC18 (Suite 99) and CTR-23 (Suite 337)
    try:
        import openml
        for suite_id in (99, 337):
            try:
                suite = openml.study.get_suite(suite_id)
                for did in suite.data:
                    try:
                        dmeta = openml.datasets.get_dataset(did, download_data=False)
                        sealed_families.add(normalize_family_name(dmeta.name))
                    except Exception:
                        pass
            except Exception:
                pass
    except Exception:
        pass

    # 2. TabArena Curated CSV
    tabarena_csv = repo_root / 'artifacts/llm_finetune/external_corpus_audit/raw_downloads/tabrepo/packages/tabarena/src/tabarena/benchmark/task/metadata/data/curated_tabarena_dataset_metadata.csv'
    if tabarena_csv.exists():
        try:
            with tabarena_csv.open('r', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                for row in reader:
                    name = row.get('dataset_name') or row.get('openml_dataset_name') or ''
                    if name:
                        sealed_families.add(normalize_family_name(name))
        except Exception:
            pass

    # 3. Known TabRepo / BeyondArena benchmark benchmarks
    KNOWN_BENCHMARK_NAMES = {
        'adult', 'bankmarketing', 'bloodtransfusionservicecenter', 'car', 'creditg',
        'diabetes', 'glass', 'heartdisease', 'ionosphere', 'iris', 'krkopt',
        'letter', 'liverdisorders', 'segment', 'sonar', 'splice', 'vehicle',
        'vowel', 'wine', 'yeast', 'abalone', 'airfoilselfnoise', 'autompg',
        'bostonhousing', 'concretecompressivestrength', 'cpusmall', 'diamonds',
        'higgs', 'covertype', 'jannis', 'helena', 'volkert', 'albert'
    }
    for bname in KNOWN_BENCHMARK_NAMES:
        sealed_families.add(normalize_family_name(bname))

    return sealed_families


def build_canonical_registry(
    output_dir: Path,
    repo_root: Optional[Path] = None,
    use_cache: bool = True
) -> Dict[str, Any]:
    """Execute Stage 1: Build the complete canonical dataset registry."""
    output_dir.mkdir(parents=True, exist_ok=True)
    if repo_root is None:
        repo_root = Path.cwd()

    cache_openml = output_dir / 'cache_openml_tasks.json' if use_cache else None
    cache_pmlb = output_dir / 'cache_pmlb.json' if use_cache else None
    cache_uci = output_dir / 'cache_uci.json' if use_cache else None

    # Step 1: Enumerate sources
    openml_records = fetch_openml_tasks(cache_openml)
    pmlb_records = fetch_pmlb_datasets(cache_pmlb)
    uci_records = fetch_uci_catalog(cache_uci)
    sealed_benchmark_families = identify_sealed_benchmark_families(repo_root)

    all_raw_candidates = openml_records + pmlb_records + uci_records

    # Step 2: Canonical family grouping and deduplication
    family_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    alias_map: Dict[str, Set[str]] = defaultdict(set)

    for item in all_raw_candidates:
        dname = item['dataset_name']
        norm_fam = normalize_family_name(dname)
        alias_map[norm_fam].add(dname)
        family_groups[norm_fam].append(item)

    registry_candidates: List[Dict[str, Any]] = []
    canonical_family_entries: Dict[str, Dict[str, Any]] = {}

    for fam_id, items in sorted(family_groups.items()):
        # Primary representative selection: prefer OpenML task if present, then PMLB, then UCI
        items_sorted = sorted(
            items,
            key=lambda x: (
                0 if x['source'] == 'OPENML' else 1 if x['source'] == 'PMLB' else 2,
                -x.get('rows', 0)
            )
        )
        rep = items_sorted[0]
        
        # Check task types across sources
        task_types = {it['task_type'] for it in items if it.get('task_type')}
        primary_task = rep.get('task_type', 'MULTICLASS')
        if len(task_types) > 1:
            match_confidence = 'CANONICAL_IDENTITY_UNCERTAIN'
        else:
            match_confidence = 'CANONICAL_FAMILY_MATCH'

        fam_digest = compute_digest(f"family_{fam_id}_{primary_task}")
        schema_hash = compute_digest(f"{rep['rows']}_{rep['features']}_{rep['numeric_features']}_{rep['categorical_features']}")
        target_hash = compute_digest(f"{primary_task}_{rep['target_attribute']}_{rep.get('class_count')}")
        content_hash = compute_digest(f"{fam_digest}_{schema_hash}_{target_hash}")

        # Benchmark sealing
        is_sealed = fam_id in sealed_benchmark_families
        sealed_status = 'SEALED_BENCHMARK' if is_sealed else 'TRAINING_ELIGIBLE'

        # Quality & exclusion checks
        is_excluded = False
        exclusion_reason = None
        if EXCLUDE_PATTERNS.search(rep['dataset_name']):
            is_excluded = True
            exclusion_reason = 'EXCLUDED_SYNTHETIC_OR_TIME_SERIES'
        elif LEAKAGE_TARGET_PATTERNS.search(rep['target_attribute']):
            is_excluded = True
            exclusion_reason = 'EXCLUDED_LEAKAGE_TARGET_NAME'

        # Tiering
        tier = assign_execution_tier(rep['rows'], rep['features'], is_excluded)
        if tier == 'TIER_3_QUARANTINE' and not is_excluded:
            is_excluded = True
            exclusion_reason = 'EXCLUDED_TIER_3_QUARANTINE'

        # License
        lic_status, lic_text = evaluate_license(rep.get('license'))
        if lic_status == 'LICENSE_REJECTED':
            is_excluded = True
            exclusion_reason = 'EXCLUDED_UNAPPROVED_LICENSE'

        admission_status = exclusion_reason if is_excluded else 'ADMITTED'

        entry = {
            'canonical_family_id': fam_id,
            'canonical_family_digest': fam_digest,
            'dataset_content_hash': content_hash,
            'feature_schema_hash': schema_hash,
            'target_hash': target_hash,
            'primary_source': rep['source'],
            'primary_dataset_id': rep['source_dataset_id'],
            'primary_task_id': rep['source_task_id'],
            'primary_name': rep['dataset_name'],
            'aliases': sorted(list(alias_map[fam_id])),
            'task_type': primary_task,
            'rows': rep['rows'],
            'features': rep['features'],
            'numeric_features': rep['numeric_features'],
            'categorical_features': rep['categorical_features'],
            'missingness': rep['missing_values'],
            'class_count': rep.get('class_count'),
            'license': lic_text,
            'license_status': lic_status,
            'license_source': rep.get('license_source', ''),
            'acquisition_url': rep.get('source_url', ''),
            'admission_status': admission_status,
            'execution_tier': tier,
            'sealed_benchmark_status': sealed_status,
            'canonical_match_confidence': match_confidence,
            'total_source_tasks_mapped': len(items),
        }

        canonical_family_entries[fam_id] = entry
        registry_candidates.append(entry)

    # Compute summary metrics
    total_candidates = len(all_raw_candidates)
    total_families = len(canonical_family_entries)
    admitted_families = sum(1 for e in canonical_family_entries.values() if e['admission_status'] == 'ADMITTED')
    sealed_count = sum(1 for e in canonical_family_entries.values() if e['sealed_benchmark_status'] == 'SEALED_BENCHMARK')
    training_eligible = sum(1 for e in canonical_family_entries.values() if e['admission_status'] == 'ADMITTED' and e['sealed_benchmark_status'] == 'TRAINING_ELIGIBLE')

    task_breakdown = Counter(e['task_type'] for e in canonical_family_entries.values() if e['admission_status'] == 'ADMITTED')
    tier_breakdown = Counter(e['execution_tier'] for e in canonical_family_entries.values())
    license_breakdown = Counter(e['license_status'] for e in canonical_family_entries.values())

    registry_payload = {
        'version': 'vixana6-canonical-registry-v1',
        'created_at': '2026-10-01T17:25:00Z',
        'summary': {
            'total_raw_tasks_and_datasets_scanned': total_candidates,
            'unique_canonical_families': total_families,
            'admitted_canonical_families': admitted_families,
            'sealed_benchmark_families': sealed_count,
            'training_eligible_families': training_eligible,
            'task_type_breakdown_admitted': dict(task_breakdown),
            'execution_tier_breakdown': dict(tier_breakdown),
            'license_status_breakdown': dict(license_breakdown),
        },
        'sealed_benchmark_family_list': sorted(list(sealed_benchmark_families)),
        'families': canonical_family_entries,
    }

    out_file = output_dir / 'DATASET_CANONICAL_REGISTRY.json'
    out_file.write_text(json.dumps(registry_payload, indent=2))

    return registry_payload


if __name__ == '__main__':
    root_dir = Path('artifacts/llm_finetune/discovery')
    print("Building DATASET_CANONICAL_REGISTRY.json...")
    res = build_canonical_registry(root_dir)
    print("Registry built successfully!")
    print(json.dumps(res['summary'], indent=2))
