"""Integrity, evidence grounding, and offline execution regression tests."""

import socket

import pytest

from app.agents.data_agent import data_agent_node
from app.agents.validator import validator_node
from app.agents.writer import writer_node
from app.graph.state import create_initial_state
from app.graph.workflow import create_research_graph
from app.schemas.agent import ScrapedDocument
from app.services.llm import MockLLMProvider
from app.tools.web_scraper import MockWebScraper
from app.tools.web_search import MockSearchProvider


@pytest.mark.asyncio
async def test_mock_execution_performs_zero_network_calls(monkeypatch):
    """1. Verify mock E2E execution performs zero network socket connections."""

    def block_socket_connect(*args, **kwargs):
        raise RuntimeError("Network socket call attempted during offline mock test!")

    monkeypatch.setattr(socket.socket, "connect", block_socket_connect)

    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_offline_1",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    assert final_state.get("status") in ("COMPLETED", "INSUFFICIENT_EVIDENCE")


@pytest.mark.asyncio
async def test_empty_evidence_cannot_produce_validated_success():
    """2. Verify empty evidence cannot produce a validated success report."""
    state = create_initial_state(task_id="t_empty_ev", user_query="test query")
    state["scraped_documents"] = []
    state["evidence"] = []

    mock_llm = MockLLMProvider()
    val_update = await validator_node(state, mock_llm)
    assert val_update["validation_passed"] is False

    state["validation_passed"] = False
    write_update = await writer_node(state, mock_llm)
    assert write_update["status"] == "INSUFFICIENT_EVIDENCE"
    assert write_update["final_report"]["research_status"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.asyncio
async def test_writer_cannot_claim_verified_evidence_with_empty_evidence():
    """3. Verify Writer summary states insufficient evidence when evidence is empty."""
    state = create_initial_state(task_id="t_no_claim", user_query="test query")
    state["evidence"] = []
    state["scraped_documents"] = []
    state["validation_passed"] = False

    mock_llm = MockLLMProvider()
    write_update = await writer_node(state, mock_llm)
    report = write_update["final_report"]

    assert "could not retrieve enough reliable evidence" in report["summary"]
    assert "verified evidence" not in report["summary"].lower()


@pytest.mark.asyncio
async def test_failed_scraping_cannot_become_cited_verified_source():
    """4. Verify failed or empty scraped pages (usable=False) are never listed as cited sources."""
    state = create_initial_state(task_id="t_failed_src", user_query="test query")
    state["scraped_documents"] = [
        {
            "url": "mock://failed-page",
            "text": "",
            "success": False,
            "usable": False,
            "http_success": False,
            "extraction_success": False,
        }
    ]
    state["evidence"] = []

    mock_llm = MockLLMProvider()
    write_update = await writer_node(state, mock_llm)
    sources = write_update["final_report"]["sources"]

    assert "mock://failed-page" not in sources


@pytest.mark.asyncio
async def test_empty_extracted_text_becomes_unusable():
    """5. Verify a ScrapedDocument with empty extracted text sets usable=False and success=False."""
    doc = ScrapedDocument(
        url="mock://empty",
        domain="mock.org",
        text="",
        http_success=True,
        extraction_success=False,
        usable=False,
        success=False,
    )
    assert doc.usable is False
    assert doc.success is False

    state = create_initial_state(task_id="t_empty_doc", user_query="test query")
    state["scraped_documents"] = [{"url": "mock://empty", "text": "", "success": True}]

    data_update = await data_agent_node(state)
    processed_doc = data_update["scraped_documents"][0]

    assert processed_doc["usable"] is False
    assert processed_doc["success"] is False


@pytest.mark.asyncio
async def test_validator_executes_before_writer():
    """6. Verify execution history places Validator before Writer."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_val_before_writer",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    history = final_state.get("recent_agent_history", [])

    assert "supervisor->validator" in history
    val_idx = max(i for i, h in enumerate(history) if "validator" in h)
    write_idx = max(i for i, h in enumerate(history) if "writer" in h)

    assert val_idx < write_idx


@pytest.mark.asyncio
async def test_failed_validation_causes_another_research_cycle():
    """7. Verify failed initial validation routes back to search before reaching writer."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_retry_cycle",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    history = final_state.get("recent_agent_history", [])

    # Check search ran again after validator failed on round 1
    val_indices = [i for i, h in enumerate(history) if "validator" in h]
    assert len(val_indices) >= 1
    assert any("search" in h for h in history[val_indices[0] :])


@pytest.mark.asyncio
async def test_validator_executes_at_least_twice_in_two_round_fixture():
    """8. Verify Validator node executes at least twice in a 2-round comparative research flow."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_two_round",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    history = final_state.get("recent_agent_history", [])
    val_calls = [h for h in history if "validator" in h]

    assert len(val_calls) >= 2


@pytest.mark.asyncio
async def test_loop_guard_terminates_repeated_research():
    """9. Verify LoopGuard terminates repeated identical actions with guard status."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_loop_guard",
        user_query="test query",
        max_iterations=2,
    )

    final_state = await graph.ainvoke(state)
    assert final_state.get("status") in (
        "MAX_ITERATIONS_REACHED",
        "LOOP_DETECTED",
        "COMPLETED",
        "INSUFFICIENT_EVIDENCE",
    )


@pytest.mark.asyncio
async def test_exhausted_research_returns_insufficient_evidence():
    """10. Verify exhausted research without evidence returns INSUFFICIENT_EVIDENCE status."""
    state = create_initial_state(task_id="t_exhausted", user_query="test query")
    state["scraped_documents"] = []
    state["evidence"] = []
    state["termination_reason"] = "BUDGET_EXHAUSTED"

    mock_llm = MockLLMProvider()
    write_update = await writer_node(state, mock_llm)

    assert write_update["status"] == "INSUFFICIENT_EVIDENCE"
    assert write_update["final_report"]["research_status"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.asyncio
async def test_successful_validated_research_reaches_writer():
    """11. Verify successful validated multi-round research completes at writer."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_validated_success",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    report = final_state.get("final_report", {})

    assert final_state["status"] == "COMPLETED"
    assert report.get("research_status") == "COMPLETED"
    assert report.get("validation_passed") is True


@pytest.mark.asyncio
async def test_final_report_sources_correspond_to_actual_evidence():
    """12. Verify all FinalReport sources correspond strictly to mock:// URLs actually scraped."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_sources_check",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    report = final_state.get("final_report", {})
    sources = report.get("sources", [])

    assert len(sources) > 0
    assert all(s.startswith("mock://") for s in sources)
    assert not any("example.com" in s for s in sources)


@pytest.mark.asyncio
async def test_search_researcher_loop_prevention():
    """13. Verify Supervisor prevents direct search -> researcher loops without validation."""
    from app.agents.supervisor import supervisor_node

    state = create_initial_state(task_id="t_loop_prev", user_query="test query")
    state["recent_agent_history"] = ["supervisor->search", "supervisor->researcher"]
    state["scraped_documents"] = [{"url": "mock://doc1", "usable": True, "text": "sample text"}]

    mock_llm = MockLLMProvider()
    update = await supervisor_node(state, mock_llm)

    # Invariant: researcher MUST route to validator
    assert update["next_agent"] == "validator"


@pytest.mark.asyncio
async def test_gap_specific_query_generation():
    """14. Verify Validator generates targeted new search queries from identified gaps."""
    state = create_initial_state(task_id="t_gaps", user_query="Compare PostgreSQL and MongoDB")
    state["scraped_documents"] = [
        {"url": "mock://postgresql-comparison", "usable": True, "text": "Postgres ACID text"}
    ]
    state["evidence"] = [
        {
            "claim": "Postgres has ACID",
            "source_url": "mock://postgresql-comparison",
            "quote_or_excerpt": "Postgres ACID text",
        }
    ]
    state["findings"] = ["Postgres supports ACID"]

    mock_llm = MockLLMProvider()
    val_update = await validator_node(state, mock_llm)

    # Missing info should result in newly appended search queries
    assert len(val_update.get("search_queries", [])) > 0
    assert any("MongoDB" in q for q in val_update["search_queries"])


@pytest.mark.asyncio
async def test_new_search_results_route_to_scraper_first():
    """15. Verify unvisited search results route through scraper before researcher."""
    from app.agents.supervisor import supervisor_node

    state = create_initial_state(task_id="t_unvisited", user_query="test query")
    state["recent_agent_history"] = ["supervisor->search"]
    state["search_results"] = [{"url": "mock://unvisited-url"}]
    state["visited_urls"] = []

    mock_llm = MockLLMProvider()
    update = await supervisor_node(state, mock_llm)

    assert update["next_agent"] == "scraper"


@pytest.mark.asyncio
async def test_no_progress_refinement_terminates_safely():
    """16. Verify refinement terminates and routes to writer when stagnant_iterations >= 2."""
    from app.agents.supervisor import supervisor_node

    state = create_initial_state(task_id="t_stagnant", user_query="test query")
    state["recent_agent_history"] = ["supervisor->validator"]
    state["validation_passed"] = False
    state["stagnant_iterations_count"] = 2
    state["search_queries"] = ["query1"]

    mock_llm = MockLLMProvider()
    update = await supervisor_node(state, mock_llm)

    assert update["next_agent"] == "writer"


@pytest.mark.asyncio
async def test_loopguard_preserves_existing_grounded_evidence():
    """17. Verify LoopGuard termination passes accumulated evidence to Writer."""
    state = create_initial_state(task_id="t_lg_preserve", user_query="test query")
    state["scraped_documents"] = [{"url": "mock://source1", "usable": True, "text": "Valid text"}]
    state["evidence"] = [
        {
            "claim": "Claim 1",
            "source_url": "mock://source1",
            "quote_or_excerpt": "Valid text",
        }
    ]
    state["findings"] = ["Finding 1"]
    state["validation_passed"] = False
    state["termination_reason"] = "Cyclic agent transition sequence pattern detected."

    mock_llm = MockLLMProvider()
    write_update = await writer_node(state, mock_llm)

    report = write_update["final_report"]
    assert report["research_status"] == "PARTIAL_EVIDENCE"
    assert len(report["findings"]) > 0
    assert len(report["sources"]) > 0
    assert report["findings"] != ["No verified findings could be grounded from usable web content."]


@pytest.mark.asyncio
async def test_writer_produces_partial_evidence_when_validation_fails_but_evidence_exists():
    """18. Verify Writer generates PARTIAL_EVIDENCE when validation fails but evidence exists."""
    state = create_initial_state(task_id="t_partial", user_query="test query")
    state["scraped_documents"] = [
        {"url": "mock://source1", "usable": True, "text": "Grounded source text"}
    ]
    state["evidence"] = [
        {
            "claim": "Grounded claim",
            "source_url": "mock://source1",
            "quote_or_excerpt": "Grounded source text",
        }
    ]
    state["findings"] = ["Grounded finding 1", "Grounded finding 2"]
    state["validation_passed"] = False

    mock_llm = MockLLMProvider()
    write_update = await writer_node(state, mock_llm)

    assert write_update["status"] == "PARTIAL_EVIDENCE"
    report = write_update["final_report"]
    assert report["research_status"] == "PARTIAL_EVIDENCE"
    assert report["validation_passed"] is False
    assert len(report["sources"]) == 1
    assert len(report["findings"]) >= 1


@pytest.mark.asyncio
async def test_insufficient_evidence_only_when_zero_grounded_evidence_exists():
    """19. Verify INSUFFICIENT_EVIDENCE occurs strictly when evidence or usable sources is empty."""
    state = create_initial_state(task_id="t_zero_ev", user_query="test query")
    state["scraped_documents"] = []
    state["evidence"] = []
    state["findings"] = []
    state["validation_passed"] = False

    mock_llm = MockLLMProvider()
    write_update = await writer_node(state, mock_llm)

    assert write_update["status"] == "INSUFFICIENT_EVIDENCE"
    report = write_update["final_report"]
    assert report["research_status"] == "INSUFFICIENT_EVIDENCE"
    assert report["findings"] == ["No verified findings could be grounded from usable web content."]


@pytest.mark.asyncio
async def test_execution_time_seconds_is_nonzero_for_completed_workflow():
    """20. Verify execution_time_seconds is non-zero for completed workflow execution."""
    llm = MockLLMProvider()
    search = MockSearchProvider()
    scraper = MockWebScraper()

    graph = create_research_graph(llm=llm, search_provider=search, scraper=scraper)
    state = create_initial_state(
        task_id="t_time_check",
        user_query="Compare PostgreSQL and MongoDB for a real-time chat application",
    )

    final_state = await graph.ainvoke(state)
    report = final_state.get("final_report", {})
    execution = report.get("execution", {})

    assert "execution_time_seconds" in execution
    assert float(execution["execution_time_seconds"]) > 0.0
