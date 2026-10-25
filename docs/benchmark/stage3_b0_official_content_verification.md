# Stage 3 B0 official content and fold correspondence

Status: `SOURCE_BYTES_VERIFIED`, `SOURCE_ROWS_MATCH_OFFICIAL_FOLD_INDICES`, `NOT_ADMITTED`, `RUNTIME_PREDICTION_CUSTODY_NOT_VERIFIED`, `SCIENTIFIC_EXECUTION_NOT_PERFORMED`. These findings concern only the three authorized OpenML B0 source files and their pinned task split files. The B0 protocol, metric policy, comparator eligibility, and scientific admission remain unapproved.

## Read-only retrieval and byte identity

The official task and dataset JSON bytes were fetched from the metadata URLs pinned by the B0 protocol. Each of the six response SHA-256 values matched its existing pin. The following data URLs came from the corresponding dataset metadata `url` field; none was inferred from a dataset ID. Each returned HTTP 200 after one OpenML 301 redirect from `openml.org` to the same path on `www.openml.org`. The recorded response content length equals the stored bytes. The metadata-declared MD5 matches each ARFF file; the new SHA-256 is the stronger local content identity. The full retrieval records and original bytes are in ignored `artifacts/stage3_b0_dataset_content/`, outside Git and protected scientific custody.

| Task / dataset version | Metadata-declared ARFF source URL | Bytes | Source SHA-256 | Declared and observed MD5 |
|---|---|---:|---|---|
| 168757 / credit-g 31 v1 | https://openml.org/data/v1/download/31/credit-g.arff | 162,291 | `768be84ef749110d5fcac109a6541f2df190e8c6987e1dc432c0a4f29d0642f5` | `9a475053fed0c26ee95cd4525e50074c` |
| 7593 / covertype 1596 v4 | https://openml.org/data/v1/download/1601911/covertype.arff | 75,171,052 | `689d65323b4c24659de6116bb3d6f2250c9c1dfcfe4f348f07688583dea75edf` | `521cdee1fd153f0b4e912435633e7ff5` |
| 362423 / california_housing 43939 v1 | https://openml.org/data/v1/download/22102987/california_housing.arff | 1,224,343 | `c4d895f661384b4030fb560ad031bb82f3e826af3c64907217bb633c0db65386` | `38cc9f7060e510f2f9f8072e250c5c35` |

The official split source URLs were read from the existing pinned split manifest. Their retrieved bytes still match the existing SHA-256 values `71a9403433b9461501ecddd9388889c519d423fbaf33a4f5832484ed8dece7b5`, `3658598c9b144e6c237a4734c7ffb53dcc3642105f8ea86a0c670614f09c2088`, and `9f9c96fc2e1c16e4431bd7660aafbf011a791af6caaedead5e7d84f842f048f2`, respectively. The pinned manifest was not modified.

## Source structure and row-index correspondence

The streaming ARFF verifier reads each row once, assigns its original zero-based position, validates dense field width and declared numeric/nominal domains, and computes a byte-order digest without building a model-ready table. `?` is the source missing-value marker; it is counted and never imputed. Target values are not used to choose features, metrics, configurations, or thresholds.

| Task | Original rows | Columns | Target and source type | Source class domain in declared order | Missing source values | Canonical schema digest |
|---|---:|---:|---|---|---|---|
| credit-g | 1,000 | 21 | `class`, nominal | `good`, `bad` | 0 | `34e4046db730817ce2724ea1ade55696901fc5f1298e88c67a4502fed200eae7` |
| covertype | 581,012 | 55 | `class`, nominal | `1` through `7` as strings | 0 | `01d2ec92d87ea2decd596d9f777ff636b342c7e0122e1377b7690e0f360c5198` |
| california_housing | 20,640 | 10 | `median_house_value`, numeric | not applicable | 207 in feature `total_bedrooms`; 0 in target | `d27da55d1e7737d1ace84e049ef6df44c15e5d658e8fea68923bd71bd7bbd031` |

The raw source row count and zero-based row-index population digest equal those in each independently pinned official split. The existing split parser reverified each complete TRAIN/TEST membership file, including disjoint coverage and one TEST assignment per row. Each source row position is therefore in the exact indexed population used by each of the ten official folds. The [content manifest](stage3_b0_official_content_correspondence.json) records the complete column names, ARFF attribute types, original row-order digest, row-population digest, each fold's TRAIN/TEST counts and membership digests, canonical dataset-to-fold binding digests, and bindings to the existing comparison slots. It is a source-level structural match, not proof of runtime dataset loading or leakage freedom.

The credit-g ARFF order is `good`, `bad`, but the source and task metadata do not designate a scientifically approved ROC-AUC positive class. No positive class or model label encoding is inferred here. For covertype, the ARFF declares seven string labels; no model label encoding is asserted. The pinned AMLB v2.1.7 source uses OpenML `get_data` followed by official train/test indices; its dataframe branch selects with `iloc` and the array branch with positional indexing. This is source inspection only. A future runtime must verify that its actual loader retains these rows and their order.

## Research access and rights boundary

[OpenML's terms](https://www.openml.org/terms) provide a research-purpose access/use basis and require respect for dataset-specific conditions and attribution. The metadata's `Public`/`public` value is recorded, but is not used as a complete license determination. The OpenML metadata cites UCI for credit-g and covertype; the [German Credit](https://archive.ics.uci.edu/dataset/144/statlog%2Bgerman%2Bcredit%2Bdata) and [Covertype](https://archive.ics.uci.edu/dataset/31/covertype%2A) upstream pages identify CC BY 4.0 and attribution obligations. The OpenML California Housing metadata cites the [Kaggle California Housing source](https://www.kaggle.com/datasets/camnugent/california-housing-prices), which identifies CC0. This review supports the owner's bounded read-only research retrieval. Formal dataset rights review, attribution plan, and admission authority remain pending.

`VerifiedSourceContent` cannot produce an admitted dataset record; `VerifiedFoldCorrespondence` likewise fixes `formal_admission_status` to `NOT_ADMITTED` and physical fit authority to zero. The existing synthetic dataset and prediction contracts and v1/v2 benchmark receipts remain unchanged. A source-content match cannot be inserted as a synthetic execution score or an authenticated prediction receipt.

## Reproduction and limits

With the ignored evidence bytes already present, regenerate the committed manifest without network access:

```bash
python -m tools.release_engineering.stage3_b0_dataset_content \
  --evidence-root artifacts/stage3_b0_dataset_content \
  --output docs/benchmark/stage3_b0_official_content_correspondence.json
```

The verifier enforces a 250 MB source-file bound, a 150 MB split-file bound, a 1 MB line bound, exact pinned metadata and split identities, original source order, target/domain checks, and exact retrieval digests. It stores only small schema and binding records in Git. It does not run OpenML/AMLB loading, preprocessing, fitting, prediction, scoring, or statistical comparison. Formal scientific dataset admission, runtime custody, comparator verification, metric and protocol approval, and resource and failure policies remain separate gates.
