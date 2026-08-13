"""Unit tests for Validator Agent node."""

import pytest

from app.agents.validator import validator_node
from app.graph.state import create_initial_state
from app.services.llm import MockLLMProvider


@pytest.mark.asyncio
async def test_validator_node_evaluation():
    """Verify validator node calculates scores and recommends next steps."""
    state = create_initial_state(task_id="val_1", user_query="EV ecosystems")
    state["scraped_documents"] = [
        {
            "url": "https://evnews.in/tata",
            "title": "Tata EV Infra",
            "domain": "evnews.in",
            "text": "Tata Power leads infra across highways.",
            "success": True,
            "usable": True,
        }
    ]
    state["findings"] = ["Finding 1: Tata Power leads infra", "Finding 2: Ather leads urban hubs"]
    state["evidence"] = [
        {
            "claim": "Tata Power leads infra",
            "source_url": "https://evnews.in/tata",
            "source_title": "Tata EV Infra",
            "quote_or_excerpt": "Tata Power leads infra across highways.",
            "confidence": 0.95,
        }
    ]
    state["visited_urls"] = ["https://evnews.in/tata"]

    mock_llm = MockLLMProvider()
    update = await validator_node(state, mock_llm)

    assert "validation_score" in update
    assert update["validation_passed"] is True
    assert update["next_agent"] == "supervisor"
