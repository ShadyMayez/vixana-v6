from backend.brain.v5.cloud_research_agent import CloudResearchAgent
from backend.brain.v4.ollama_brain import OllamaBrain


def _successful_research(query):
    return {"provider": "browser_use_chromium", "query": query, "status": "ok", "sources": [{"url": "https://www.google.com/search", "domain": "www.google.com"}], "warnings": []}

def test_web_research_fallback_sports_domain(monkeypatch):
    monkeypatch.setattr("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider.research", lambda self, query: _successful_research(query))
    agent = CloudResearchAgent(brain=OllamaBrain(), cloud_enabled=True)
    columns = ["Sprint_40yd", "Vertical_Jump", "Broad_Jump", "Agility_3cone", "Shuttle", "Weight", "Height", "Drafted"]
    
    res = agent.auto_search_fallback(columns=columns, target_col="Drafted")
    
    assert res["domain_detected"] == "Tabular Classification/Regression"
    assert res["search_engine"] == "browser_use_chromium"
    assert res["status"] == "ok"
    assert "Browser research ok" in res["web_insights"]

def test_web_research_fallback_finance_domain(monkeypatch):
    monkeypatch.setattr("backend.brain.v5.cloud_research_agent.BrowserUseResearchProvider.research", lambda self, query: _successful_research(query))
    agent = CloudResearchAgent(brain=OllamaBrain(), cloud_enabled=True)
    columns = ["Income", "Debt", "Credit_Score", "Loan_Amount", "Target"]
    
    res = agent.auto_search_fallback(columns=columns, target_col="Target")
    
    assert res["domain_detected"] == "Tabular Classification/Regression"

