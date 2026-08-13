"""Research Agent node analyzing web content and extracting structured evidence."""

from typing import Any

from app.core.logging import logger
from app.graph.state import AgentState
from app.prompts.researcher import RESEARCHER_SYSTEM_PROMPT
from app.schemas.research import ResearchOutput
from app.services.evidence import format_documents_for_llm
from app.services.llm import LLMProvider
from app.services.loop_guard import LoopGuard


async def research_agent_node(state: AgentState, llm: LLMProvider) -> dict[str, Any]:
    """Analyzes scraped web content and extracts evidence items and facts."""
    objective = state.get("objective", state.get("user_query", ""))
    scraped_docs = state.get("scraped_documents", [])
    existing_findings = list(state.get("findings", []))
    existing_evidence = list(state.get("evidence", []))

    # Filter strictly usable documents (usable=True, success=True, non-empty text)
    usable_docs = [
        d for d in scraped_docs if d.get("usable") is True and bool(str(d.get("text", "")).strip())
    ]

    if not usable_docs:
        logger.warning("research_agent_no_usable_documents")
        update_empty: dict[str, Any] = {
            "findings": existing_findings,
            "evidence": existing_evidence,
            "gaps": ["No usable web content retrieved from search URLs."],
            "next_agent": "supervisor",
        }
        LoopGuard.register_action(
            update_empty,
            "researcher",
            "no_usable_documents",
            "0_usable_docs",
        )
        return update_empty

    logger.info("research_agent_analyzing_evidence", doc_count=len(usable_docs))

    # Format documents with anti-injection XML boundaries
    formatted_docs = format_documents_for_llm(usable_docs)

    prompt = (
        f"Research Objective: {objective}\n\n"
        f"Retrieved Web Documents:\n{formatted_docs}\n\n"
        f"Analyze retrieved documents and extract verified claims, direct quotes, and source URLs."
    )

    try:
        output: ResearchOutput = await llm.generate_structured(
            prompt=prompt,
            response_schema=ResearchOutput,
            system_prompt=RESEARCHER_SYSTEM_PROMPT,
        )
        raw_findings = output.findings
        raw_evidence_items = output.evidence
        contradictions = output.contradictions
        gaps = output.gaps
    except Exception as exc:
        logger.error("research_agent_extraction_error", error=str(exc))
        raw_findings = []
        raw_evidence_items = []
        contradictions = []
        gaps = ["Extraction error during LLM processing."]

    # Grounding Check: Ensure every EvidenceItem source_url corresponds to a usable scraped document
    usable_urls = {d.get("url") for d in usable_docs if d.get("url")}
    grounded_evidence_dicts: list[dict[str, Any]] = []

    for ev in raw_evidence_items:
        ev_dict = ev if isinstance(ev, dict) else ev.model_dump()
        src_url = ev_dict.get("source_url")
        excerpt = ev_dict.get("quote_or_excerpt", "")

        if src_url in usable_urls and excerpt and str(excerpt).strip():
            grounded_evidence_dicts.append(ev_dict)
        else:
            logger.warning(
                "ungrounded_evidence_rejected",
                source_url=src_url,
                reason="URL not in retrieved documents or empty quote",
            )

    # Merge and deduplicate evidence dicts by source_url + claim
    seen_keys = set()
    all_evidence_dicts = []
    for e in list(existing_evidence) + grounded_evidence_dicts:
        key = (e.get("source_url"), e.get("claim"))
        if key not in seen_keys:
            seen_keys.add(key)
            all_evidence_dicts.append(e)

    combined_findings = list(dict.fromkeys(existing_findings + raw_findings))

    logger.info(
        "research_agent_completed",
        findings_count=len(combined_findings),
        evidence_count=len(all_evidence_dicts),
    )

    update: dict[str, Any] = {
        "findings": combined_findings,
        "evidence": all_evidence_dicts,
        "contradictions": contradictions,
        "gaps": gaps,
        "llm_call_count": state.get("llm_call_count", 0) + 1,
        "next_agent": "supervisor",
    }

    LoopGuard.register_action(
        update,
        "researcher",
        "extract_evidence",
        f"{len(combined_findings)}findings:{len(all_evidence_dicts)}evidence",
    )
    return update
