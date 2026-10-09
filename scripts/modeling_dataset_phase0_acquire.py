"""Acquire dataset identity metadata only; no raw data or model-result endpoints."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "artifacts/modeling_dataset_v2/phase0/inputs"
UCI_FIELDS = {
    "uci_id", "name", "repository_url", "data_url", "area", "tasks",
    "characteristics", "num_instances", "num_features", "feature_types",
    "target_col", "index_col", "has_missing_values", "year_of_dataset_creation",
    "last_updated", "dataset_doi", "creators", "intro_paper", "variables",
}
OPENML_FIELDS = {
    "id", "name", "version", "licence", "url", "file_id", "default_target_attribute",
    "original_data_url", "paper_url", "citation", "creator", "md5_checksum", "status",
}


def request(url: str) -> tuple[dict, str]:
    if not (url.startswith("https://archive.ics.uci.edu/api/dataset") or
            url.startswith("https://www.openml.org/api/v1/json/data/")):
        raise ValueError("Only dataset identity metadata endpoints are permitted")
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Vixana-Phase0-Metadata/1.0"}), timeout=30) as response:
        raw = response.read()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def acquire_one(source: str, dataset_id: int, output: Path) -> dict:
    path = output / f"{source}_{dataset_id}_identity.json"
    if path.exists():
        cached = json.loads(path.read_text())
        if source != 'openml' or 'source_reference_urls' in cached['metadata']:
            return {"source": source, "dataset_id": dataset_id, "status": "cached"}
    url = (f"https://archive.ics.uci.edu/api/dataset?id={dataset_id}" if source == "uci"
           else f"https://www.openml.org/api/v1/json/data/{dataset_id}")
    try:
        response, sha = request(url)
        obj = response["data"] if source == "uci" else response["data_set_description"]
        projection = {key: obj[key] for key in (UCI_FIELDS if source == "uci" else OPENML_FIELDS) if key in obj}
        if source == 'openml':
            projection['source_reference_urls'] = sorted(set(re.findall(r'https?://[^\s<>\]\"]+', obj.get('description', ''))))
        payload = {"source_url": url, "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
                   "raw_response_sha256": sha, "metadata": projection}
        path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n")
        return {"source": source, "dataset_id": dataset_id, "status": "acquired"}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"source": source, "dataset_id": dataset_id, "status": "error", "error": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--uci-catalog", action="store_true")
    parser.add_argument('--uci-ids', type=int, nargs='*', default=[])
    parser.add_argument("--openml-ids", type=int, nargs="*", default=[])
    parser.add_argument("--openml-schema-ids", type=int, nargs="*", default=[])
    parser.add_argument('--uci-review-ids', type=int, nargs='*', default=[])
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    if (args.output.parent / "PHASE0_SEAL_MANIFEST.json").exists():
        raise SystemExit("A snapshot seal exists: acquire into a new version directory")
    jobs = [("openml", did) for did in args.openml_ids]
    jobs.extend(('uci', did) for did in args.uci_ids)
    if args.uci_catalog:
        catalog_path = args.output / "uci_catalog.json"
        if catalog_path.exists():
            catalog = json.loads(catalog_path.read_text())
        else:
            catalog, _ = request("https://archive.ics.uci.edu/api/datasets/list?filter=python")
            catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")
        jobs.extend(("uci", int(item["id"])) for item in catalog["data"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(lambda job: acquire_one(*job, args.output), jobs))
    for did in args.openml_schema_ids:
        schema_dir = args.output / 'schemas'
        schema_dir.mkdir(exist_ok=True)
        path = schema_dir / f'openml_{did}.json'
        if path.exists():
            continue
        url = f'https://www.openml.org/api/v1/json/data/features/{did}'
        response, digest = request(url)
        features = [{k: f[k] for k in ('index', 'name', 'data_type', 'is_target') if k in f}
                    for f in response['data_features']['feature']]
        path.write_text(json.dumps({'dataset_id': f'openml:{did}', 'source_url': url,
                                    'raw_response_sha256': digest, 'features': features}, sort_keys=True, indent=2) + '\n')
    def review_uci(did):
        review_dir = args.output / 'primary_reviews'
        review_dir.mkdir(exist_ok=True)
        path = review_dir / f'uci_{did}.json'
        if path.exists():
            return {'source': 'uci_review', 'dataset_id': did, 'status': 'cached'}
        try:
            response, api_hash = request(f'https://archive.ics.uci.edu/api/dataset?id={did}')
            data = response['data']
            info = data.get('additional_info') or {}
            url = data['repository_url']
            if not url.startswith('https://archive.ics.uci.edu/dataset/'):
                raise ValueError('Unexpected primary-source URL')
            with urllib.request.urlopen(url, timeout=30) as response:
                raw = response.read()
            html = raw.decode('utf-8', errors='replace')
            urls = sorted(set(re.findall(r'https?://creativecommons.org/licenses/[^\s\"<>]+', html)))
            payload = {'dataset_id': f'uci:{did}', 'source_url': url,
                       'api_response_sha256': api_hash, 'landing_page_sha256': hashlib.sha256(raw).hexdigest(),
                       'license_urls': urls, 'dataset_license_section_present': 'This dataset is licensed under' in html,
                       'variable_info': info.get('variable_info'), 'instances_represent': info.get('instances_represent')}
            path.write_text(json.dumps(payload, sort_keys=True, indent=2) + '\n')
            return {'source': 'uci_review', 'dataset_id': did, 'status': 'acquired'}
        except (OSError, ValueError, KeyError) as exc:
            return {'source': 'uci_review', 'dataset_id': did, 'status': 'error', 'error': str(exc)}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        results.extend(executor.map(review_uci, args.uci_review_ids))
    log = args.output / 'ACQUISITION_LOG.json'
    previous = json.loads(log.read_text()) if log.exists() else []
    log.write_text(json.dumps(previous + results, sort_keys=True, indent=2) + "\n")
    counts = {status: sum(r["status"] == status for r in results) for status in ("acquired", "cached", "error")}
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
