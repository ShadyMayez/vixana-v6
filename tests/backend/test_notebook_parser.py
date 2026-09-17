"""
Tests for Metadata Document & Notebook Parser (Section 7).
"""

import json
from pathlib import Path
import pytest

from backend.ingestion.metadata_notebook_parser import parse_metadata_doc, parse_notebook_static


def test_absent_files_regression():
    """Ensure absent or empty file parameters result in clean no-ops."""
    assert parse_metadata_doc("") == ""
    assert parse_metadata_doc(None) == ""

    nb_res = parse_notebook_static("")
    assert nb_res["user_reported_attempts"] == []
    assert nb_res["extracted_text_summary"] == ""


def test_valid_notebook_parsing(tmp_path: Path):
    """Test parsing a valid .ipynb file statically without execution."""
    nb_content = {
        "cells": [
            {
                "cell_type": "markdown",
                "source": ["# Baseline Experiments\n", "Testing XGBoost and RandomForest models."],
            },
            {
                "cell_type": "code",
                "source": ["import xgboost as xgb\n", "model = xgb.XGBClassifier()\n", "model.fit(X, y)\n"],
                "outputs": [
                    {
                        "output_type": "stream",
                        "name": "stdout",
                        "text": ["Validation Accuracy: 0.8750\n"],
                    }
                ],
            },
        ]
    }

    nb_file = tmp_path / "experiment.ipynb"
    nb_file.write_text(json.dumps(nb_content), encoding="utf-8")

    res = parse_notebook_static(nb_file)

    assert len(res["user_reported_attempts"]) > 0
    attempt = res["user_reported_attempts"][0]

    assert attempt["source"] == "user_reported"
    assert attempt["verified"] is False
    assert attempt["score"] == 0.875


def test_malformed_notebook_handling(tmp_path: Path):
    """Test that a malformed, invalid JSON, or non-notebook file is handled gracefully without crashing."""
    malformed_file = tmp_path / "corrupted.ipynb"
    malformed_file.write_text("{ this is broken non-JSON content ... ", encoding="utf-8")

    res = parse_notebook_static(malformed_file)

    assert res["user_reported_attempts"] == []
    assert res["extracted_text_summary"] == ""


def test_metadata_text_doc_extraction(tmp_path: Path):
    """Test extracting text from a plain text or metadata document."""
    doc_file = tmp_path / "description.txt"
    doc_file.write_text("Patient health record dataset. Target column is readmission.", encoding="utf-8")

    extracted = parse_metadata_doc(doc_file)
    assert "Patient health record" in extracted
