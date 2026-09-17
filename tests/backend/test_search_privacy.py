from backend.search.apify_search_provider import ApifySearchProvider
from backend.search.search_sanitizer import is_query_safe, sanitize_search_query


def test_search_blocks_private_queries():
    result = sanitize_search_query("/home/shady/train.csv target values")

    assert result.allowed is False
    assert is_query_safe("best preprocessing for high cardinality categorical tabular classification") is True


def test_apify_missing_token_records_fallback(monkeypatch):
    monkeypatch.setenv("VIXANA_SEARCH_ENABLED", "true")
    monkeypatch.delenv("APIFY_API_TOKEN", raising=False)
    monkeypatch.delenv("APIFY_TOKEN", raising=False)
    result = ApifySearchProvider().search("best preprocessing for tabular classification")

    assert result.status == "missing_token"
    assert result.token_present is False

