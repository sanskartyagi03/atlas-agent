"""Comprehensive test suite for FastAPI web layer and research API endpoints."""

import os
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.services.llm import MockLLMProvider
from app.tools.web_scraper import MockWebScraper
from app.tools.web_search import MockSearchProvider
from app.web import app

client = TestClient(app)


def test_health_endpoint_returns_200():
    """GET /health must return 200 OK and expected JSON structure."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data == {"status": "ok", "service": "atlas-agent"}


def test_serve_index_returns_html():
    """GET / must return 200 OK and HTML content for the browser UI."""
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Atlas" in response.text
    assert "Multi-Agent Research Orchestrator" in response.text


def test_post_research_empty_query_rejected():
    """Empty research query string must be rejected with 400 Bad Request."""
    response = client.post("/api/research", json={"query": ""})
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"].lower()


def test_post_research_whitespace_query_rejected():
    """Whitespace-only research query must be rejected with 400 Bad Request."""
    response = client.post("/api/research", json={"query": "   \n\t  "})
    assert response.status_code == 400
    assert "cannot be empty" in response.json()["detail"].lower()


def test_post_research_oversized_query_rejected():
    """Query exceeding max length limit (>1000 chars) must be rejected with 400 Bad Request."""
    oversized_query = "A" * 1001
    response = client.post("/api/research", json={"query": oversized_query})
    assert response.status_code == 400
    assert "exceeds maximum allowed length" in response.json()["detail"].lower()


@patch("app.services.orchestrator.get_llm_provider", return_value=MockLLMProvider())
@patch("app.services.orchestrator.get_search_provider", return_value=MockSearchProvider())
@patch("app.services.orchestrator.get_web_scraper", return_value=MockWebScraper())
def test_post_research_success_with_mock_providers(mock_scraper, mock_search, mock_llm):
    """POST /api/research must execute workflow and return compliant structured schema."""
    query = "Compare PostgreSQL and MongoDB for a real-time chat application"
    response = client.post("/api/research", json={"query": query})
    assert response.status_code == 200

    data = response.json()
    assert data["task"] == query
    assert data["research_status"] in ("COMPLETED", "PARTIAL_EVIDENCE", "INSUFFICIENT_EVIDENCE")
    assert isinstance(data["validation_passed"], bool)
    assert isinstance(data["validation_score"], float)
    assert isinstance(data["summary"], str)
    assert isinstance(data["findings"], list)
    assert isinstance(data["evidence"], list)
    assert isinstance(data["sources"], list)
    assert isinstance(data["limitations"], list)

    exec_meta = data["execution"]
    assert isinstance(exec_meta["iterations"], int)
    assert isinstance(exec_meta["llm_calls"], int)
    assert isinstance(exec_meta["search_queries"], int)
    assert isinstance(exec_meta["pages_scraped"], int)
    assert isinstance(exec_meta["execution_time_seconds"], float)
    assert isinstance(exec_meta["termination_reason"], str)


@patch(
    "app.api.routes.run_atlas_workflow", side_effect=RuntimeError("Simulated internal exception")
)
def test_api_errors_do_not_expose_stack_traces(mock_run):
    """Unexpected internal exceptions must return 500 without leaking stack traces or paths."""
    response = client.post("/api/research", json={"query": "Test query for exception handling"})
    assert response.status_code == 500
    body = response.text
    assert "RuntimeError" not in body
    assert "Simulated internal exception" not in body
    assert "Traceback" not in body
    assert (
        response.json()["detail"]
        == "An internal error occurred while processing the research task."
    )


@patch("app.services.orchestrator.get_llm_provider", return_value=MockLLMProvider())
@patch("app.services.orchestrator.get_search_provider", return_value=MockSearchProvider())
@patch("app.services.orchestrator.get_web_scraper", return_value=MockWebScraper())
def test_responses_do_not_expose_secrets_or_env_vars(mock_scraper, mock_search, mock_llm):
    """API responses must never leak secrets, API keys, or server environment variables."""
    fake_key = "SECRET_API_KEY_NEVER_LEAK_12345"
    with patch.dict(os.environ, {"LLM_API_KEY": fake_key, "SEARCH_API_KEY": fake_key}):
        response = client.post(
            "/api/research",
            json={"query": "Evaluate stateful agent architectures"},
        )
        assert response.status_code == 200
        text = response.text
        assert fake_key not in text
        assert "LLM_API_KEY" not in text
        assert "SEARCH_API_KEY" not in text
