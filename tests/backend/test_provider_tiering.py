"""Unit tests for search_sources.yaml provider mapping & tiering."""

import pytest
import yaml
from pathlib import Path


def test_search_sources_yaml_exists():
    sources_file = Path(__file__).resolve().parents[2] / "backend/brain/v5/search_sources.yaml"
    assert sources_file.is_file()

    with sources_file.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    assert "reason_code_mappings" in data
    mappings = data["reason_code_mappings"]
    assert "domain_formula" in mappings
    assert "external_enrichment" in mappings
    assert "missing_representation" in mappings

    # Check primary tier endpoints
    arxiv_tier = mappings["domain_formula"]["primary_tier"]
    assert any(item["name"] == "arXiv" for item in arxiv_tier)

    kaggle_tier = mappings["external_enrichment"]["primary_tier"]
    assert any(item["name"] == "Kaggle Datasets" for item in kaggle_tier)
