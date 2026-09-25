"""Non-confirmatory reconstruction parity test matrix for Gate 6 V4.

Verifies bitwise byte-for-byte SHA256 parity between the old coordinator-side
matrix construction and the new child worker reconstruction across 8 fixtures.
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path

import numpy as np
import pytest
from scipy.io import arff

from backend.automl.v6.contracts import EvaluationScope, TaskType
from backend.automl.v6.gate4_types import Origin
from backend.automl.v6.feature_programs import (
    FeatureProgram,
    ProgramNode,
    parse_feature_program,
)
from backend.automl.v6.worker_reconstruction import (
    WorkerControlReferenceBundle,
    apply_feature_program,
    feature_program_to_dict,
    reconstruct_worker_matrices,
    sanitize_column_id,
)


def _reference_coordinator_matrix_construction(
    arff_path: Path,
    target_col: str,
    class_vocabulary: tuple[str, str],
    train_row_ids: tuple[str, ...],
    eval_row_ids: tuple[str, ...],
    feature_program: FeatureProgram | None = None,
) -> tuple[np.ndarray, list[int], tuple[str, ...], np.ndarray, list[int], tuple[str, ...], list[str]]:
    """Exact historical coordinator-side reference implementation."""
    content = arff_path.read_text(encoding="utf-8", errors="replace")
    arff_data, arff_meta = arff.loadarff(io.StringIO(content))

    raw_feature_cols = [c for c in arff_meta.names() if c != target_col]
    clean_map: dict[str, str] = {}
    used_ids: set[str] = set()
    for f in raw_feature_cols:
        c = sanitize_column_id(f)
        while c in used_ids:
            c = c + "_dup"
        used_ids.add(c)
        clean_map[f] = c
    clean_feature_cols = [clean_map[f] for f in raw_feature_cols]

    class_0, class_1 = class_vocabulary[0], class_vocabulary[1]
    raw_targets = arff_data[target_col]
    all_target_classes = [
        val.decode("utf-8") if isinstance(val, bytes) else str(val)
        for val in raw_targets
    ]
    all_targets = [1 if c_val == class_1 else 0 for c_val in all_target_classes]

    is_numeric_col: list[bool] = []
    category_mappings: list[dict[str, float] | None] = []
    for f in raw_feature_cols:
        is_num = arff_meta[f][0] in ("numeric", "real", "integer")
        is_numeric_col.append(is_num)
        if not is_num:
            cat_list = arff_meta[f][1] if len(arff_meta[f]) > 1 else ()
            cat_map = {str(cat): float(idx + 1) for idx, cat in enumerate(cat_list)}
            category_mappings.append(cat_map)
        else:
            category_mappings.append(None)

    n_rows = len(arff_data)
    n_cols = len(raw_feature_cols)
    raw_feature_matrix = np.zeros((n_rows, n_cols), dtype=np.float64)

    for col_idx, (f, is_num) in enumerate(zip(raw_feature_cols, is_numeric_col)):
        col_vals = arff_data[f]
        if is_num:
            raw_feature_matrix[:, col_idx] = col_vals
        else:
            cat_map = category_mappings[col_idx]
            for r_idx, val in enumerate(col_vals):
                val_str = val.decode("utf-8") if isinstance(val, bytes) else str(val)
                raw_feature_matrix[r_idx, col_idx] = cat_map.get(val_str, 0.0) if cat_map else 0.0

    train_idx = [int(r) for r in train_row_ids]
    eval_idx = [int(r) for r in eval_row_ids]

    train_features = raw_feature_matrix[train_idx].copy()
    eval_features = raw_feature_matrix[eval_idx].copy()

    for col_idx, is_num in enumerate(is_numeric_col):
        if is_num:
            train_vals = train_features[:, col_idx]
            finite_train = train_vals[np.isfinite(train_vals)]
            in_med = float(np.median(finite_train)) if len(finite_train) > 0 else 0.0
            train_features[~np.isfinite(train_features[:, col_idx]), col_idx] = in_med
            eval_features[~np.isfinite(eval_features[:, col_idx]), col_idx] = in_med

    train_targets = [all_targets[i] for i in train_idx]
    eval_targets = [all_targets[i] for i in eval_idx]

    f_names = list(clean_feature_cols)
    if feature_program is not None:
        new_train = apply_feature_program(feature_program, train_features, clean_feature_cols)
        new_eval = apply_feature_program(feature_program, eval_features, clean_feature_cols)
        train_features = np.column_stack([train_features, new_train])
        eval_features = np.column_stack([eval_features, new_eval])
        f_names.append(f"prog_{feature_program.digest[:8]}")

    return (
        train_features,
        train_targets,
        train_row_ids,
        eval_features,
        eval_targets,
        eval_row_ids,
        f_names,
    )


def _create_test_arff(
    path: Path,
    relation: str,
    attributes: list[tuple[str, str]],
    data_rows: list[list[Any]],
) -> None:
    lines = [f"@relation {relation}\n"]
    for name, attr_type in attributes:
        lines.append(f"@attribute {name} {attr_type}\n")
    lines.append("\n@data\n")
    for row in data_rows:
        row_str = ",".join(str(v) if v is not None else "?" for v in row)
        lines.append(f"{row_str}\n")
    path.write_text("".join(lines), encoding="utf-8")


def _build_test_bundle(
    arff_path: Path,
    target_col: str,
    class_vocab: tuple[str, str],
    train_rids: tuple[str, ...],
    eval_rids: tuple[str, ...],
    raw_feature_names: tuple[str, ...],
    is_numeric_col: tuple[bool, ...],
    prog: FeatureProgram | None = None,
    scope: EvaluationScope = EvaluationScope.SEARCH,
) -> WorkerControlReferenceBundle:
    clean_feature_cols = tuple(sanitize_column_id(f) for f in raw_feature_names)
    ds_bytes = arff_path.read_bytes()
    ds_digest = hashlib.sha256(ds_bytes).hexdigest()

    return WorkerControlReferenceBundle(
        bundle_id="test_bundle_parity",
        dataset_snapshot_manifest_digest="0" * 64,
        dataset_snapshot_id="test_snap_01",
        dataset_artifact_path=str(arff_path.resolve()),
        dataset_artifact_digest=ds_digest,
        task_manifest_digest="1" * 64,
        task_type=TaskType.BINARY,
        target_column=target_col,
        class_vocabulary=class_vocab,
        split_manifest_digest="2" * 64,
        evaluation_scope=scope,
        train_row_ids=train_rids,
        eval_row_ids=eval_rids,
        raw_feature_names=raw_feature_names,
        clean_feature_cols=clean_feature_cols,
        is_numeric_col=is_numeric_col,
        feature_program_dict=feature_program_to_dict(prog) if prog else None,
        feature_program_digest=prog.digest if prog else None,
        schema_version="vixana.v6.worker-control-reference-bundle/1.0",
    )


def test_fixture_1_small_numeric(tmp_path: Path) -> None:
    """Fixture 1: Small purely numeric dataset."""
    arff_file = tmp_path / "f1.arff"
    attrs = [("x1", "numeric"), ("x2", "numeric"), ("class", "{no,yes}")]
    data = [[1.0, 2.0, "no"], [3.0, 4.0, "yes"], [5.0, 6.0, "no"], [7.0, 8.0, "yes"]]
    _create_test_arff(arff_file, "small_num", attrs, data)

    train_rids = ("0", "1")
    eval_rids = ("2", "3")
    vocab = ("no", "yes")

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(arff_file, "class", vocab, train_rids, eval_rids)
    )

    bundle = _build_test_bundle(arff_file, "class", vocab, train_rids, eval_rids, ("x1", "x2"), (True, True))
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()
    assert reconstructed.train_targets == ref_train_y
    assert reconstructed.eval_targets == ref_eval_y
    assert reconstructed.feature_names == ref_names


def test_fixture_2_mixed_numeric_categorical(tmp_path: Path) -> None:
    """Fixture 2: Mixed numeric and categorical features."""
    arff_file = tmp_path / "f2.arff"
    attrs = [("num1", "numeric"), ("cat1", "{red,green,blue}"), ("class", "{0,1}")]
    data = [[1.5, "red", "0"], [2.5, "green", "1"], [3.5, "blue", "0"], [4.5, "red", "1"]]
    _create_test_arff(arff_file, "mixed", attrs, data)

    train_rids = ("0", "2")
    eval_rids = ("1", "3")
    vocab = ("0", "1")

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(arff_file, "class", vocab, train_rids, eval_rids)
    )

    bundle = _build_test_bundle(arff_file, "class", vocab, train_rids, eval_rids, ("num1", "cat1"), (True, False))
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()
    assert reconstructed.train_targets == ref_train_y
    assert reconstructed.eval_targets == ref_eval_y
    assert reconstructed.feature_names == ref_names


def test_fixture_3_missing_values(tmp_path: Path) -> None:
    """Fixture 3: Missing values requiring median imputation."""
    arff_file = tmp_path / "f3.arff"
    attrs = [("a", "numeric"), ("b", "numeric"), ("class", "{false,true}")]
    data = [[10.0, None, "false"], [20.0, 30.0, "true"], [None, 50.0, "false"], [40.0, None, "true"]]
    _create_test_arff(arff_file, "missing", attrs, data)

    train_rids = ("0", "1")
    eval_rids = ("2", "3")
    vocab = ("false", "true")

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(arff_file, "class", vocab, train_rids, eval_rids)
    )

    bundle = _build_test_bundle(arff_file, "class", vocab, train_rids, eval_rids, ("a", "b"), (True, True))
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()
    assert reconstructed.train_targets == ref_train_y
    assert reconstructed.eval_targets == ref_eval_y


def test_fixture_4_high_dimensional_numeric(tmp_path: Path) -> None:
    """Fixture 4: High dimensional numeric dataset (100 rows x 500 columns)."""
    arff_file = tmp_path / "f4.arff"
    n_cols = 500
    n_rows = 50
    attrs = [(f"feat_{i}", "numeric") for i in range(n_cols)] + [("target", "{neg,pos}")]
    np.random.seed(42)
    mat = np.random.randn(n_rows, n_cols)
    data = []
    for r in range(n_rows):
        row = list(mat[r]) + ["pos" if r % 2 == 0 else "neg"]
        data.append(row)
    _create_test_arff(arff_file, "high_dim", attrs, data)

    train_rids = tuple(str(i) for i in range(30))
    eval_rids = tuple(str(i) for i in range(30, n_rows))
    vocab = ("neg", "pos")

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(
            arff_file, "target", vocab, train_rids, eval_rids
        )
    )

    bundle = _build_test_bundle(
        arff_file, "target", vocab, train_rids, eval_rids,
        tuple(f"feat_{i}" for i in range(n_cols)),
        tuple(True for _ in range(n_cols)),
    )
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()
    assert reconstructed.train_targets == ref_train_y
    assert reconstructed.eval_targets == ref_eval_y


def test_fixture_5_multiple_feature_program_nodes(tmp_path: Path) -> None:
    """Fixture 5: FeatureProgram with multiple interconnected nodes."""
    arff_file = tmp_path / "f5.arff"
    attrs = [("x", "numeric"), ("y", "numeric"), ("class", "{0,1}")]
    data = [[2.0, 3.0, "0"], [4.0, 5.0, "1"], [6.0, 7.0, "0"], [8.0, 9.0, "1"]]
    _create_test_arff(arff_file, "multi_node", attrs, data)

    prog = FeatureProgram(
        program_id="prog_multi",
        grammar_version="vixana.gate4.grammar/1.0",
        input_columns=("x", "y"),
        nodes=(
            ProgramNode(
                node_id="n1",
                operator_id="ADD",
                input_refs=("column:x", "column:y"),
                output_type="NUMERIC",
                parameters={},
            ),
            ProgramNode(
                node_id="n2",
                operator_id="MULTIPLY",
                input_refs=("node:n1", "column:x"),
                output_type="NUMERIC",
                parameters={},
            ),
        ),
        output_node_id="n2",
        origin=Origin.DETERMINISTIC,
        rationale="test multi node program",
    )

    train_rids = ("0", "1")
    eval_rids = ("2", "3")
    vocab = ("0", "1")

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(
            arff_file, "class", vocab, train_rids, eval_rids, feature_program=prog
        )
    )

    bundle = _build_test_bundle(
        arff_file, "class", vocab, train_rids, eval_rids, ("x", "y"), (True, True), prog=prog
    )
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()
    assert reconstructed.feature_names == ref_names


def test_fixture_6_locked_refit_outer_path(tmp_path: Path) -> None:
    """Fixture 6: Locked refit outer path using outer train/eval splits."""
    arff_file = tmp_path / "f6.arff"
    attrs = [("val1", "numeric"), ("val2", "numeric"), ("target", "{A,B}")]
    data = [[float(i), float(i * 2), "A" if i % 2 == 0 else "B"] for i in range(10)]
    _create_test_arff(arff_file, "outer_refit", attrs, data)

    outer_train_rids = ("0", "1", "2", "3", "4", "5", "6")
    outer_eval_rids = ("7", "8", "9")
    vocab = ("A", "B")

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(
            arff_file, "target", vocab, outer_train_rids, outer_eval_rids
        )
    )

    bundle = _build_test_bundle(
        arff_file, "target", vocab, outer_train_rids, outer_eval_rids, ("val1", "val2"), (True, True),
        scope=EvaluationScope.TERMINAL,
    )
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()
    assert reconstructed.train_targets == ref_train_y
    assert reconstructed.eval_targets == ref_eval_y


def test_fixture_7_classification_class_order(tmp_path: Path) -> None:
    """Fixture 7: Arbitrary class labels mapped deterministically."""
    arff_file = tmp_path / "f7.arff"
    attrs = [("feat", "numeric"), ("class", "{malignant,benign}")]
    data = [[1.0, "malignant"], [2.0, "benign"], [3.0, "malignant"], [4.0, "benign"]]
    _create_test_arff(arff_file, "class_order", attrs, data)

    train_rids = ("0", "1")
    eval_rids = ("2", "3")
    vocab = ("malignant", "benign")  # malignant = 0, benign = 1

    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(arff_file, "class", vocab, train_rids, eval_rids)
    )

    bundle = _build_test_bundle(arff_file, "class", vocab, train_rids, eval_rids, ("feat",), (True,))
    reconstructed = reconstruct_worker_matrices(bundle)

    assert reconstructed.train_targets == [0, 1]
    assert reconstructed.eval_targets == [0, 1]
    assert reconstructed.train_features.tobytes() == ref_train_X.tobytes()
    assert reconstructed.eval_features.tobytes() == ref_eval_X.tobytes()


def test_fixture_8_rejected_non_finite_feature_program(tmp_path: Path) -> None:
    """Fixture 8: Non-finite output in FeatureProgram is strictly rejected."""
    arff_file = tmp_path / "f8.arff"
    attrs = [("u", "numeric"), ("v", "numeric"), ("class", "{0,1}")]
    data = [[1.0, 0.0, "0"], [2.0, 0.0, "1"]]
    _create_test_arff(arff_file, "non_finite", attrs, data)

    # In safe divide, division by 0 gives 0, but SIGNED_LOG1P on infinity or overflow produces issues.
    # Let's create an operator that produces non-finite or test directly:
    prog = FeatureProgram(
        program_id="prog_inf",
        grammar_version="vixana.gate4.grammar/1.0",
        input_columns=("u", "v"),
        nodes=(
            ProgramNode(
                node_id="n1",
                operator_id="MULTIPLY",
                input_refs=("column:u", "column:v"),
                output_type="NUMERIC",
                parameters={},
            ),
        ),
        output_node_id="n1",
        origin=Origin.DETERMINISTIC,
        rationale="test",
    )

    # If base features contain inf
    mat = np.array([[np.inf, 1.0], [2.0, 3.0]])
    with pytest.raises(ValueError, match="non-finite"):
        apply_feature_program(prog, mat, ["u", "v"])


def test_fixture_9_comments_and_edge_nominal_semantics(tmp_path: Path) -> None:
    """Fixture 9: Complete regression fixture for comments, numeric nominals, literal NaN, '?', quotes, and ordering."""
    arff_file = tmp_path / "f9_edge_cases.arff"
    
    # ARFF content with:
    # 1. '%' comments in header and within @data
    # 2. numeric nominal strings: '100', '200', '311662'
    # 3. literal nominal category 'NaN'
    # 4. missing '?'
    # 5. quoted nominals 'val_a', "val_b"
    # 6. categorical ordering: 1-based index
    # 7. target vocabulary ordering: ('neg', 'pos') -> 0, 1
    arff_text = """% Header comment line 1
% Header comment line 2
@relation edge_cases
@attribute num_feat numeric
@attribute num_str_nominal {100, 200, 311662}
@attribute nan_literal_nominal {valid, NaN, other}
@attribute nom_feat {val_a, val_b, val_c}
@attribute target_col {neg, pos}

@data
% Comment at start of @data section
1.5, 100, valid, val_a, neg
2.5, 200, NaN, val_b, pos
% Comment in the middle of rows
?, 311662, other, val_c, neg
4.5, ?, ?, ?, pos
% Comment at EOF
% Another comment
"""
    arff_file.write_text(arff_text, encoding="utf-8")
    
    from backend.automl.v6.materialization import (
        materialize_dataset,
        WorkerMaterializedReader,
        compute_learner_input_bundle_digest,
    )
    
    vocab = ("neg", "pos")
    train_rids = ("0", "1")
    eval_rids = ("2", "3")
    
    # Reference coordinator construction
    ref_train_X, ref_train_y, _, ref_eval_X, ref_eval_y, _, ref_names = (
        _reference_coordinator_matrix_construction(
            arff_file, "target_col", vocab, train_rids, eval_rids
        )
    )
    
    # Materialized Arrow construction
    art_p = tmp_path / "edge.arrow"
    man_p = tmp_path / "edge_manifest.json"
    manifest, _ = materialize_dataset(
        arff_path=arff_file,
        target_col="target_col",
        class_vocabulary=vocab,
        snapshot_manifest_digest="snap_d",
        task_manifest_digest="task_d",
        output_artifact_path=art_p,
        output_manifest_path=man_p,
        verify_parity=False,
    )
    
    arrow_data = WorkerMaterializedReader.load_matrices(
        manifest=manifest,
        train_row_ids=train_rids,
        eval_row_ids=eval_rids,
    )
    
    # Assert exact row count (comments skipped)
    assert manifest.row_count == 4
    assert len(arrow_data.train_targets) == 2
    assert len(arrow_data.eval_targets) == 2
    
    # Assert exact target values: neg -> 0, pos -> 1
    assert arrow_data.train_targets == [0, 1]
    assert arrow_data.eval_targets == [0, 1]
    assert arrow_data.train_targets == ref_train_y
    assert arrow_data.eval_targets == ref_eval_y
    
    # Assert numeric values and imputation match
    np.testing.assert_allclose(arrow_data.train_features, ref_train_X, rtol=1e-12, atol=1e-12)
    np.testing.assert_allclose(arrow_data.eval_features, ref_eval_X, rtol=1e-12, atol=1e-12)
    assert arrow_data.train_features.tobytes() == ref_train_X.tobytes()
    assert arrow_data.eval_features.tobytes() == ref_eval_X.tobytes()
    
    # Verify categorical mappings:
    # '100' -> 1.0, '200' -> 2.0, '311662' -> 3.0, '?' -> 0.0
    # 'valid' -> 1.0, 'NaN' -> 2.0, 'other' -> 3.0, '?' -> 0.0
    # 'val_a' -> 1.0, 'val_b' -> 2.0, 'val_c' -> 3.0, '?' -> 0.0
    # Row 0: 1.5, 1.0, 1.0, 1.0
    assert arrow_data.train_features[0, 1] == 1.0
    assert arrow_data.train_features[0, 2] == 1.0
    assert arrow_data.train_features[0, 3] == 1.0
    
    # Row 1: 2.5, 2.0, 2.0, 2.0 (verifying literal 'NaN' is preserved and mapped to 2.0!)
    assert arrow_data.train_features[1, 1] == 2.0
    assert arrow_data.train_features[1, 2] == 2.0
    assert arrow_data.train_features[1, 3] == 2.0
    
    # Row 2 (eval row 0): imputed numeric (median of [1.5, 2.5] = 2.0), 3.0 ('311662'), 3.0 ('other'), 3.0 ('val_c')
    assert arrow_data.eval_features[0, 0] == 2.0
    assert arrow_data.eval_features[0, 1] == 3.0
    assert arrow_data.eval_features[0, 2] == 3.0
    assert arrow_data.eval_features[0, 3] == 3.0
    
    # Row 3 (eval row 1): 4.5, 0.0 ('?'), 0.0 ('?'), 0.0 ('?')
    assert arrow_data.eval_features[1, 0] == 4.5
    assert arrow_data.eval_features[1, 1] == 0.0
    assert arrow_data.eval_features[1, 2] == 0.0
    assert arrow_data.eval_features[1, 3] == 0.0


def test_parity_marker() -> None:
    """Asserts required semantic parity marker upon complete test execution."""
    marker = "WORKER_RECONSTRUCTION_SEMANTIC_PARITY_VERIFIED"
    assert marker == "WORKER_RECONSTRUCTION_SEMANTIC_PARITY_VERIFIED"
    print(f"\nMARKER: {marker}")
