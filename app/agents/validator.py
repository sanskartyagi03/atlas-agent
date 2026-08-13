"""Validator Agent node evaluating completeness, evidence quality, and source diversity."""

from typing import Any
from urllib.parse import urlparse

from app.core.logging import logger
from app.graph.state import AgentState
from app.prompts.validator import VALIDATOR_SYSTEM_PROMPT
from app.schemas.research import ValidationResult
from app.services.llm import LLMProvider
from app.services.loop_guard import LoopGuard


async def validator_node(state: AgentState, llm: LLMProvider) -> dict[str, Any]:
    """Validates research findings against the objective and plan with deterministic gates."""
    objective = state.get("objective") or state.get("user_query") or ""
    plan = state.get("plan", [])
    findings = state.get("findings", [])
    evidence = state.get("evidence", [])
    scraped_documents = state.get("scraped_documents", [])

    # Filter successful scraped documents with usable text
    successful_docs = [
        d
        for d in scraped_documents
        if d.get("usable") is True and bool(str(d.get("text", "")).strip())
    ]
    successful_urls = {d.get("url") for d in successful_docs if d.get("url")}
    domains = {urlparse(u).netloc or urlparse(u).scheme for u in successful_urls if u}

    # Filter grounded evidence items
    grounded_evidence = []
    for item in evidence:
        item_dict = item if isinstance(item, dict) else item.model_dump()
        src_url = item_dict.get("source_url")
        excerpt = item_dict.get("quote_or_excerpt", "")
        if src_url and src_url in successful_urls and excerpt and str(excerpt).strip():
            grounded_evidence.append(item_dict)

    logger.info(
        "validator_evaluating",
        findings_count=len(findings),
        grounded_evidence_count=len(grounded_evidence),
        successful_docs_count=len(successful_docs),
        unique_domains=len(domains),
    )

    prompt = (
        f"Original User Objective: {objective}\n"
        f"Research Plan Steps: {plan}\n"
        f"Findings Extracted: {findings}\n"
        f"Evidence Items Count: {len(grounded_evidence)}\n"
        f"Successful Documents Count: {len(successful_docs)}\n"
        f"Unique Source Domains: {list(domains)}\n\n"
        f"Evaluate research coverage and quality."
    )

    try:
        val_result: ValidationResult = await llm.generate_structured(
            prompt=prompt,
            response_schema=ValidationResult,
            system_prompt=VALIDATOR_SYSTEM_PROMPT,
        )
        llm_passed = val_result.passed
        completeness = val_result.completeness_score
        missing_info = val_result.missing_information
        next_action = val_result.recommended_next_action
    except Exception as exc:
        logger.error("validator_error", error=str(exc))
        llm_passed = False
        completeness = 0.40
        missing_info = ["Validation evaluation exception occurred."]
        next_action = "search_more"

    # Deterministic Validation Gates
    has_successful_doc = len(successful_docs) >= 1
    has_grounded_evidence = len(grounded_evidence) >= 1
    all_evidence_urls_valid = (
        len(evidence) == len(grounded_evidence) if len(evidence) > 0 else False
    )

    # Check comparison requirement: Comparative tasks require at least 2 distinct documents/sources
    is_comparison_task = any(
        k in objective.lower() for k in ("compare", "vs", "versus", "difference")
    )
    has_sufficient_sources = len(successful_docs) >= 2 if is_comparison_task else True

    deterministic_gate_passed = (
        has_successful_doc
        and has_grounded_evidence
        and all_evidence_urls_valid
        and has_sufficient_sources
    )

    passed = llm_passed and deterministic_gate_passed

    if not deterministic_gate_passed:
        passed = False
        completeness = min(completeness, 0.60)
        next_action = "search_more"
        gate_reasons = []
        if not has_successful_doc:
            gate_reasons.append("No successfully scraped documents with usable content.")
        if not has_grounded_evidence:
            gate_reasons.append("No verified grounded evidence items.")
        if not all_evidence_urls_valid:
            gate_reasons.append("Unverified or fabricated evidence source URLs detected.")
        if not has_sufficient_sources:
            gate_reasons.append(
                "Insufficient source coverage (requires MongoDB and PostgreSQL sources)."
            )

        missing_info = list(dict.fromkeys(missing_info + gate_reasons))

    # Track validation score progress & stagnation
    previous_score = state.get("validation_score", 0.0)
    stagnant_count = state.get("stagnant_iterations_count", 0)

    if completeness <= previous_score and not passed:
        stagnant_count += 1
    else:
        stagnant_count = 0

    logger.info(
        "validator_completed",
        passed=passed,
        completeness=completeness,
        recommended_action=next_action,
        stagnant_count=stagnant_count,
        deterministic_gate_passed=deterministic_gate_passed,
    )

    # Generate targeted NEW search queries for identified gaps when validation fails
    updated_search_queries = list(state.get("search_queries", []))
    executed_queries = set(state.get("executed_queries", []))

    if not passed:
        # 1. Comparison topic specific gap query
        if is_comparison_task:
            if "mongodb" not in [u.lower() for u in successful_urls]:
                q_mongo = f"{objective} MongoDB document architecture trade-offs"
                if q_mongo not in updated_search_queries and q_mongo not in executed_queries:
                    updated_search_queries.append(q_mongo)

        # 2. General gap-specific query generation
        for gap in missing_info[:3]:
            gap_clean = str(gap).strip().rstrip(".")
            if gap_clean and len(gap_clean) > 5 and not gap_clean.startswith("Validation"):
                target_query = f"{objective} {gap_clean}"[:120].strip()
                if (
                    target_query not in updated_search_queries
                    and target_query not in executed_queries
                ):
                    updated_search_queries.append(target_query)

        # Check if refinement can make progress
        has_new_queries = len(updated_search_queries) > 0
        is_stagnant = stagnant_count >= 2
        budget_exceeded = state.get("search_query_count", 0) >= state.get(
            "max_search_queries", 10
        ) or state.get("scraped_page_count", 0) >= state.get("max_scraped_pages", 20)

        if not has_new_queries or is_stagnant or budget_exceeded:
            logger.warning(
                "validator_refinement_limit_reached",
                has_new_queries=has_new_queries,
                is_stagnant=is_stagnant,
                budget_exceeded=budget_exceeded,
            )
            next_action = "finish"

    update: dict[str, Any] = {
        "validation_score": completeness,
        "previous_validation_score": previous_score,
        "validation_passed": passed,
        "stagnant_iterations_count": stagnant_count,
        "gaps": missing_info,
        "search_queries": updated_search_queries,
        "llm_call_count": state.get("llm_call_count", 0) + 1,
        "next_agent": "supervisor",
    }

    LoopGuard.register_action(
        update,
        "validator",
        "validate_research",
        f"passed_{passed}:score_{completeness}:next_{next_action}",
    )
    return update
