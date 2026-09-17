import pytest
from pathlib import Path
from docx import Document
from backend.ingestion.metadata_notebook_parser import audit_context_files_relevance

def test_context_relevance_auditor(tmp_path):
    # 1. Create a dataset schema
    columns = ["age", "income", "credit_score", "churn_target"]

    # 2. Create a related file (shares column names & ML terms)
    related_file = tmp_path / "domain_context.docx"
    document = Document()
    document.add_paragraph("This document explains credit_score and income features for churn_target prediction.")
    document.save(related_file)

    # 3. Create an unrelated file (recipe text with zero schema overlap)
    unrelated_file = tmp_path / "pizza_recipe.txt"
    unrelated_file.write_text("Bake at 450 degrees for 15 minutes. Add mozzarella and tomato sauce.")

    # 4. Audit
    res = audit_context_files_relevance([related_file, unrelated_file], columns)

    assert len(res["related_files"]) == 1
    assert res["related_files"][0] == related_file
    assert len(res["unrelated_files"]) == 1
    assert res["unrelated_files"][0] == unrelated_file
    assert len(res["audit_messages"]) == 1
    assert "Context Audit Warning" in res["audit_messages"][0]
    assert "pizza_recipe.txt" in res["audit_messages"][0]
