# G6-S24C-PRE5 parity forensics and remediation report

## A. Status

- Step: `G6-S24C-PRE5`; complete, stopped before Q1 restart.
- Final classification: `MATERIALIZATION_SEMANTICS_REMEDIATED`.
- Primary cause: `NUMERIC_PRECISION_OR_DTYPE_BUG` in the materializer's CSV decimal parser.

## B. Failed Q1-R3 baseline

Q1-R3 runtime: `211272f3d0da1fbb68b032769109904c07c4a6f8b6685130a02a7f2ad8377727`. Task 146606, dataset 23512, custody ARFF SHA-256 `66f2054c7182d72471a5f6e10fd5e3acc0582a5043516905905ff55d2d705151`, snapshot digest `7ded383a4c876d7549cd380b7f8716cad565cf15f287678710ddf010e8568eb2`, task manifest digest `9ae513ad118477adc9c1a0eb818133a2c4c8a0ab243a3be1e90387bb0e54bd0a`, split digest `77b082e4dbf1292b1a3bc390906e56ac06ef4fa49ad1fedca6a4f8beb4c874d7`. Q1-R3 Arrow SHA-256 `96d550690922dc3e93f5d9bbe7cbcbb7a2c08315b2dffe41ca5eb7b491d350d`, materialization manifest digest `fe0150e071d69fba4a7bf364543f0e03d92e738a24283973d576b5f4a2d4e2b0`. Reference reconstruction source SHA-256 `95f5bc421732b624673fd24f8c4872f9a218bf1fff1bce646842bf776174b449`; parity checker source SHA-256 `11e7d72257fb51b5258707a7eb62e48c950c9229cfbd3772f87c1ba5f4a0d25a`.

Failed SEARCH digests: `TRAIN_MATRIX_DIGEST`, `EVAL_MATRIX_DIGEST`, `LEARNER_INPUT_BUNDLE_DIGEST`. Target and row digests matched. No task-146606 Q1-R3 attestation was sealed.

## C. Reproduction

Three consecutive read-only calls to `verify_materialization_parity` against the same custody ARFF, frozen split, and Q1-R3 Arrow each failed with precisely those three SEARCH digest differences. Deterministic: **yes**.

## D. First divergence

The first differing stage is **ARFF numeric text to float64 in the materializer**, before Arrow serialization or split-dependent median imputation. In SEARCH training position 4, custody row ID 10002, source feature `lepton_eta`, the ARFF lexical value and independent SciPy value are `-0.00395003100857139`; Q1-R3 Arrow and the production Arrow worker yield `-0.0039500310085713`. The first SEARCH validation difference is row ID 0, `jet4phi`: source `-0.000819110195152462`, old Arrow `-0.0008191101951524`. A direct `csv.reader` field plus Python `float()` served as a third oracle and matched SciPy at both cells. Pandas' default and `high` float parsers produced the old Arrow value; `float_precision="round_trip"` preserved the source value.

## E. Row and split identity

SEARCH train: 70,596 rows, ordered row digest `4227c3cbc0aa9870126f2343bc2a69acdc61c6dada86e54c3db8ee2e0f3194d8`. SEARCH validation: 17,649 rows, ordered digest `60d28d97a7749f925c73f2cd74ab4730c7bf6278cad5645621434326be4c1646`. Ordered IDs matched across reference and Arrow. No duplicate or overlapping SEARCH rows; their union equals the outer training set. Outer train and evaluation are disjoint and cover all 98,050 source rows. The split digest and natural source row index domain matched the frozen manifests.

## F. Feature identity

There are 28 ordered numeric features on both paths, with equal source names, prompt names, execution IDs, and storage names. Feature identity map digest: `e7ba33b4351ddcdb690a5f7488724eefa23bcedabd15ba93976ab5782b26ef4e`; ordered identity digest: `8f3f785351efc77927a919a3d41034a08e6d0a57abc0f1e59adf52fc23a16b00`. First feature identity difference: none. Names with hyphens retained their frozen mapping; there was no target or index column in the feature matrix.

## G. Numeric and H. Missingness

Source, reference, Arrow, and worker numeric values are float64. The old Arrow differs in 4,395 finite SEARCH training cells and 1,151 finite validation cells. Maximum absolute difference is `9.898765834792655e-17` for training and `9.600610237359142e-17` for validation; maximum relative difference is `7.427793942054309e-13` and `4.116501489787246e-13` respectively. Exact finite bit equality fails; this is a genuine value difference, with no tolerance specified by the contract. Endianness and dtype matched. Both raw materializations contain nine NaNs in identical cells, with zero NaN payload differences. Both have zero negative zeros. After train-only imputation, both learner-facing SEARCH matrices contain no NaNs or infinities. Missingness mask differences: zero.

The digest probe showed that a Fortran layout gives the same canonical matrix digest after conversion to C order, while big endian dtype, NaN payload, and signed-zero changes produce different digests. None of those representation-only cases caused task 146606's mismatch.

## I. Categoricals

Task 146606 has no categorical features or vocabularies. Categorical order, string sequence, and code comparisons are vacuously equal. Targets match exactly.

## J. Preprocessing

Both paths use the same 70,596 training rows for per-column finite median imputation. The old parser changed eight of 28 training median values; old median-state canonical digest `3248c1ffd7a8a6a4aa679314c0709427829b1fb10628f7fdc3b193e75436e23b`, corrected digest `9199190701fe16aadd656c7c35500a0a187339564180fd737cb13ae7d2b7cabd`. The first median change is `lepton_eta`, old `-0.0039500310085713`, source-correct `-0.00395003100857139`. The first divergence precedes preprocessing; imputation logic and training-only scope match, but its numeric state was affected by the parsed values.

## K. Learner input and L. Digest semantics

**Would the learner receive different scientific inputs? Yes.** SEARCH matrix shapes are `(70596, 28)` and `(17649, 28)`; dtype float64 and C-contiguous on both paths. The old Arrow SEARCH training and validation raw-byte SHA-256 values are `117496794e70ce54f041abbd3f62226da546bc5ad5189d6f3ced6fa1348fbfa0` and `b0b47899c96858340876b03ec136fa504df9b5e6a6584d275e69da8a865584ad`. Corrected values are `84e41cae05b15b29b885826e52f2d62753e3390cab60595a4e1cdbe53f413637` and `20496786a8897e16eac5a3d5e786ca38d063312a84db115734ac460d56769615f`.

`compute_canonical_array_digest` binds role, shape, dtype and byte order, item size, and SHA-256 of C-contiguous exact bytes. The bundle also binds targets, ordered row IDs, categorical indices, feature names, class vocabulary, and program digest. There is no task-specific checker canonicalization defect. The fixed SEARCH train/eval canonical matrix digests are `9afe2fb60da66da356b2c4d845e86ea4b0f6c2e86f57cf09b1805bce8688bbee` and `aa08cf6187ab0fddd9d64500ee8e8a9855fd0f47986af7ede7109117ccea3022`.

## M. Root cause and N. Blast radius

`pd.read_csv` with the C engine's default float precision rounded some long source decimal strings before Arrow serialization. The SciPy reference and independent Python float oracle retained the source decimals. The 30 preceding tasks did not trigger a checker failure because their numeric data did not yield a mismatching learner matrix under the old parser. This is a materializer numeric precision defect, not a scientific semantics choice.

All 58 roster tasks were rebuilt and compared. Four Arrow payloads changed: **146606, 167120, 168335, 359992**. The other 54 Arrow hashes remained equal to Q1-R3. There were no additional diagnostic parity failures.

## O. Repair and regression

Production change: one `float_precision="round_trip"` argument in `backend/automl/v6/materialization.py`. Regression: `tests/v6/test_s24c_pre5_numeric_roundtrip.py` uses four exact source-derived numeric decimals and checks independent parity across both scopes. RED: one expected SEARCH parity failure with train/eval matrix and bundle digest differences. GREEN: test passed after the one-line fix. No roster, split, feature, prompt, learner, authority, or scientific convention changed. Execution values now follow the existing custody-source precision contract; the learner inputs do change compared with the invalid Q1-R3 Arrow.

Security review: the same C-engine parser, ARFF metadata, missing marker rules, types, and output bounds remain in use. The change neither accepts a new token syntax nor relaxes validation. Existing malformed-input and integrity tests in the full V6 suite passed. No new secret handling or network operation was introduced.

## P–S. Engineering parity

Task 146606 passes all eight parity digest fields in SEARCH and outer evaluation, including train/eval rows, matrices, targets, categorical indices, and bundle. SEARCH bundle digest `54f6ac0c0eb4d6f7fbbf9d1b789d5e4fb5f3957fd8b0218130d6a959474db3b5`; outer bundle digest `0d7e765fa3112e5a406e3ac458f1678d18349083a2852473cd3358749cc0d63b`. Its separate PRE5 engineering attestation is at `backend/outputs/successor_preparation/pre5_forensics_task146606/engineering_parity_attestation.json` (canonical digest `ff4493370c936d50ea7f59c3e1d39fa01c45a9c72e9ca1b11af8a4b495dc7b24`). Previous 30: **30/30 pass**. Remaining 27: **27/27 pass**. Total: **58/58 engineering parity**. These are temporary diagnostics, not Q1 attestations.

For task 189356, SciPy's tuple membership in a nominal vocabulary of more than 1.17 million entries made the unmodified reference parser impractical. The diagnostic process used a local set membership cache in `NominalAttribute.parse_data`, retaining the same strings, missing marker behavior, metadata vocabulary order, reconstruction code, and production parity checker. A categorical control task (43) produced identical complete SEARCH and outer parity digest dictionaries with and without the cache. The cache was not written to production source. Tasks 45–58 were checked with this equivalent diagnostic acceleration; tasks 1–44 used the unmodified SciPy parser. This distinction limits the claim about an entirely unmodified dependency invocation, while preserving exact value comparison.

## T. Rebuild determinism

Three fresh task-146606 rebuilds in a new PRE5 namespace all passed both scopes and produced the same Arrow SHA-256 `03ce372ce965ddfeb5f086868e3b2d376d87c5e1460a0dea2978eb80c665022a`, the same SEARCH and outer learner bundle digests, and the same feature mapping. Their full manifest digests differ because creation timestamp and artifact path are bound; these fields are not claimed byte deterministic.

## U. Verification

- Targeted materialization, worker reconstruction, feature identity, PRE2 isolation, PRE3 runner, and reconstruction parity tests: **108 passed**.
- Full `tests/v6` Gate 6 suite: **1,367 passed** in 381.90 seconds.
- `python -m compileall -q backend/automl/v6 tests/v6`: passed.
- `git diff --check`: passed.
- Ruff and mypy: unavailable in this environment; no lint or typecheck result claimed.
- Security: manual review above; no separate security scanner result claimed.

## V. Failed Q1-R3 evidence disposition

The Q1-R3 context candidate, all 58 candidate materializations, prompt archive, 30 partial passing attestations, and isolation receipt remain untouched and bound to runtime `211272f3…`. They are unqualified forensic evidence and ineligible for successor freeze. The context file's raw SHA-256 remains `ffff2a84f66c10f1dfac9a46d6901315925fd9be98c5c28e5c1b22bb26b6c738`. A separate immutable disposition record is at `backend/outputs/successor_preparation/pre5_failed_q1_r3_disposition.json`, canonical digest `cbeeb19f37afdc727e583f83be7c0371087448a900bd4393dff2eedc0a987684`.

## W. Runtime identity

Production source changed. `RuntimeSourceIdentityManifest/v2` now binds 72 files and yields `0dbc7cac275407a82eec1f5c902d5479f3fc018fd2c4f042005a563656c6aab1`. The changed materializer is in the bound set (raw file SHA-256 `702eb490fdf84a0d49655a2ec45d4c7b9182f463e27d0f86e75921f037c85153`). No production source was edited after computing this identity.

## X. Scientific side effects

For real roster data, excluding synthetic test fixtures: 138 forensic ARFF reconstruction attempts (including two deliberately interrupted expensive reference reads), 61 temporary materializations, 71 parity calls (including three intentional pre-fix failures and two interrupted diagnostics), zero development learner fits. Confirmatory fits, live model sends, confirmatory evaluator calls, new confirmatory metric/task-effect/comparison evidence, and V4 artifact modifications: **all zero**.

## Y–AA. Stop and readiness

Remaining blocker: human review of this PRE5 result, followed by a new Q1 qualification namespace and complete final artifacts. The SciPy dependency acceleration caveat above is part of the review evidence. `READY_TO_RESTART_FINAL_RUNTIME_QUALIFICATION = YES` after review. `READY_FOR_FINAL_SCIENTIFIC_PROTOCOL_REVIEW = NO`; `READY_FOR_S24C_FREEZE = NO`. `NEXT_STEP_STARTED = NO`. Stop marker: `READY_FOR_HUMAN_REVIEW`.
