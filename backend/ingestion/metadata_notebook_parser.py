"""
Metadata and Notebook Ingestion Module for Vixana.
Extracts grounded domain context and user-reported prior attempt metrics.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def parse_metadata_doc(file_path: str | Path) -> str:
    """
    Extract text content from an optional metadata document (.docx or .pdf).
    Returns clean extracted text or an empty string if unparseable/absent.
    """
    if not file_path:
        return ""

    path = Path(file_path)
    if not path.is_file():
        logger.warning("[MetadataParser] Document file not found: %s", file_path)
        return ""

    suffix = path.suffix.lower()
    text_content = ""

    try:
        if suffix == ".docx":
            try:
                import docx
                doc = docx.Document(path)
                text_content = "\n".join([p.text for p in doc.paragraphs if p.text])
            except ImportError:
                logger.warning("[MetadataParser] python-docx not installed. Reading docx as plain text fallback.")
                text_content = path.read_text(errors="ignore")
        elif suffix == ".pdf":
            try:
                import pypdf
                reader = pypdf.PdfReader(path)
                pages_text = [page.extract_text() for page in reader.pages if page.extract_text()]
                text_content = "\n".join(pages_text)
            except ImportError:
                logger.warning("[MetadataParser] pypdf not installed. Reading pdf text fallback.")
                text_content = path.read_text(errors="ignore")
        else:
            text_content = path.read_text(errors="ignore")
    except Exception as exc:
        logger.warning("[MetadataParser] Failed to extract text from %s: %s", file_path, exc)
        return ""

    # Truncate to safe character limit to protect context window
    return text_content[:4000].strip()


def parse_notebook_static(file_path: str | Path) -> dict[str, Any]:
    """
    Statically parses a Jupyter Notebook (.ipynb) as JSON without executing code.
    Extracts detected models, preprocessing steps, and reported metric claims.

    Returns:
        dict containing:
          - user_reported_attempts: list of dicts tagged source='user_reported', verified=False
          - extracted_text_summary: str
    """
    if not file_path:
        return {"user_reported_attempts": [], "extracted_text_summary": ""}

    path = Path(file_path)
    if not path.is_file():
        logger.warning("[NotebookParser] Notebook file not found: %s", file_path)
        return {"user_reported_attempts": [], "extracted_text_summary": ""}

    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
        data = json.loads(content)
    except Exception as exc:
        logger.warning("[NotebookParser] Failed to parse notebook JSON at %s: %s", file_path, exc)
        return {"user_reported_attempts": [], "extracted_text_summary": ""}

    if not isinstance(data, dict) or "cells" not in data:
        logger.warning("[NotebookParser] Invalid notebook format (missing 'cells') at %s", file_path)
        return {"user_reported_attempts": [], "extracted_text_summary": ""}

    cells = data.get("cells", [])
    if not isinstance(cells, list):
        return {"user_reported_attempts": [], "extracted_text_summary": ""}

    cell_texts: list[str] = []
    output_texts: list[str] = []

    for cell in cells:
        if not isinstance(cell, dict):
            continue

        # Extract cell source text
        source = cell.get("source", [])
        if isinstance(source, list):
            cell_text = "".join(source)
        elif isinstance(source, str):
            cell_text = source
        else:
            cell_text = ""

        if cell_text.strip():
            cell_texts.append(cell_text.strip())

        # Extract cell output text
        outputs = cell.get("outputs", [])
        if isinstance(outputs, list):
            for out in outputs:
                if isinstance(out, dict):
                    # Check text output
                    txt = out.get("text", [])
                    if isinstance(txt, list):
                        output_texts.append("".join(txt))
                    elif isinstance(txt, str):
                        output_texts.append(txt)

                    # Check data text/plain output
                    data_obj = out.get("data", {})
                    if isinstance(data_obj, dict):
                        plain = data_obj.get("text/plain", [])
                        if isinstance(plain, list):
                            output_texts.append("".join(plain))
                        elif isinstance(plain, str):
                            output_texts.append(plain)

    combined_text = "\n".join(cell_texts + output_texts)
    combined_lower = combined_text.lower()

    # Model keyword search
    model_patterns = {
        "xgboost": ["xgboost", "xgb"],
        "lightgbm": ["lightgbm", "lgb"],
        "catboost": ["catboost"],
        "random_forest": ["randomforest", "randomforestclassifier", "randomforestregressor"],
        "logistic_regression": ["logisticregression"],
        "svm": ["svc", "svr", "supportvector"],
        "neural_net": ["mlpclassifier", "mlpregressor", "keras", "torch"],
    }

    found_models: list[str] = []
    for model_key, patterns in model_patterns.items():
        if any(pat in combined_lower for pat in patterns):
            found_models.append(model_key)

    if not found_models:
        found_models = ["user_notebook_model"]

    # Metric extraction regex pattern
    metric_pattern = re.compile(
        r"(?:accuracy|r2|f1|auc|score|val_loss)\s*[:=]\s*([0-9]\.[0-9]{2,6})",
        re.IGNORECASE,
    )
    metric_matches = metric_pattern.findall(combined_text)

    user_reported_attempts: list[dict[str, Any]] = []
    for idx, match in enumerate(metric_matches[:5]): # cap at 5
        try:
            val = float(match)
            model_name = found_models[idx % len(found_models)]
            user_reported_attempts.append({
                "iteration": 0,
                "model": model_name,
                "score": val,
                "failure_mode": f"User reported attempt from notebook ({model_name}, score={val})",
                "source": "user_reported",
                "verified": False,
            })
        except ValueError:
            continue

    summary = f"Notebook analysis found {len(found_models)} model types ({', '.join(found_models)}) and {len(user_reported_attempts)} user-reported metric claims."

    return {
        "user_reported_attempts": user_reported_attempts,
        "extracted_text_summary": summary[:2000],
    }


def audit_context_files_relevance(file_paths: list[Path], dataset_columns: list[str]) -> dict[str, Any]:
    """
    Audits uploaded supplementary files to determine if they are related to the primary dataset schema.
    Returns dict with related_files, unrelated_files, and human-readable audit messages.
    """
    if not file_paths:
        return {"related_files": [], "unrelated_files": [], "audit_messages": []}

    # Normalize dataset column tokens
    col_tokens = {col.lower().strip() for col in dataset_columns if len(col) > 1}
    generic_ml_tokens = {
        "dataset", "data", "feature", "features", "target", "train", "test",
        "predict", "prediction", "column", "columns", "model", "notebook",
        "analysis", "accuracy", "score", "sample", "rows", "csv"
    }
    schema_keywords = col_tokens.union(generic_ml_tokens)

    related_files: list[Path] = []
    unrelated_files: list[Path] = []
    audit_messages: list[str] = []

    for path in file_paths:
        if not path.exists():
            continue

        filename = path.name
        suffix = path.suffix.lower()
        extracted_text = ""

        if suffix == ".ipynb":
            parsed_nb = parse_notebook_static(path)
            extracted_text = parsed_nb.get("extracted_text_summary", "")
        else:
            extracted_text = parse_metadata_doc(path)

        file_words = set(re.findall(r"\b[a-zA-Z0-9_-]{2,}\b", extracted_text.lower()))

        # Check keyword intersection
        overlap = file_words.intersection(schema_keywords)
        
        # If file has meaningful text and shares tokens with columns/ML context
        if len(extracted_text.strip()) > 10 and len(overlap) > 0:
            related_files.append(path)
        else:
            unrelated_files.append(path)

    if related_files and not unrelated_files:
        audit_messages.append(
            f"Context Audit: All {len(related_files)} supplementary file(s) ({', '.join([p.name for p in related_files])}) verified related to dataset schema. Context ingested successfully."
        )
    elif related_files and unrelated_files:
        unrelated_names = ", ".join([f"'{p.name}'" for p in unrelated_files])
        related_names = ", ".join([f"'{p.name}'" for p in related_files])
        audit_messages.append(
            f"Context Audit Warning: File(s) {unrelated_names} do not appear related to dataset columns {dataset_columns[:5]}. Ignoring unrelated file(s) and continuing pipeline with related context from {related_names}."
        )
    elif unrelated_files and not related_files:
        unrelated_names = ", ".join([f"'{p.name}'" for p in unrelated_files])
        audit_messages.append(
            f"Context Audit Notice: Uploaded supplementary file(s) {unrelated_names} appear unrelated to dataset schema {dataset_columns[:5]}. Continuing pipeline run without extra context."
        )

    return {
        "related_files": related_files,
        "unrelated_files": unrelated_files,
        "audit_messages": audit_messages,
    }

