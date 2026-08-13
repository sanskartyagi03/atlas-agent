"""Writer Agent node synthesizing verified research into a final structured report."""

import time
from typing import Any

from app.core.constants import STATUS_COMPLETED
from app.core.logging import logger
from app.graph.state import AgentState
from app.prompts.writer import WRITER_SYSTEM_PROMPT
from app.schemas.agent import EvidenceItem, ExecutionMetadata
from app.schemas.research import FinalReport
from app.services.llm import LLMProvider
from app.services.loop_guard import LoopGuard


async def writer_node(state: AgentState, llm: LLMProvider) -> dict[str, Any]:
    """Generates structured FinalReport from collected evidence and findings."""
    user_query = state.get("user_query", "")
    objective = state.get("objective") or user_query
    findings = state.get("findings", [])
    raw_evidence = state.get("evidence", [])
    scraped_docs = state.get("scraped_documents", [])
    contradictions = state.get("contradictions", [])
    gaps = state.get("gaps", [])

    # Filter usable source URLs from successfully scraped documents ONLY
    usable_urls = [d.get("url") for d in scraped_docs if d.get("usable") is True and d.get("url")]
    evidence_urls = [
        e.get("source_url") if isinstance(e, dict) else e.source_url for e in raw_evidence if e
    ]
    valid_sources = list(
        dict.fromkeys([u for u in evidence_urls if u in usable_urls] or usable_urls)
    )

    validation_passed = bool(state.get("validation_passed", False))
    has_valid_evidence = len(raw_evidence) > 0 and len(valid_sources) > 0

    logger.info(
        "writer_generating_report",
        task=user_query,
        findings_count=len(findings),
        usable_sources_count=len(valid_sources),
        validation_passed=validation_passed,
    )

    prompt = (
        f"Original User Research Task: {user_query}\n"
        f"Objective: {objective}\n"
        f"Key Findings Extracted: {findings}\n"
        f"Evidence Items: {raw_evidence}\n"
        f"Contradictions Identified: {contradictions}\n"
        f"Information Gaps / Limitations: {gaps}\n"
        f"Visited Source URLs: {valid_sources}\n\n"
        f"Synthesize final structured research report."
    )

    start_time = state.get("start_time_timestamp", 0.0)
    elapsed = max(0.01, time.time() - start_time) if start_time > 0 else 0.1

    try:
        report: FinalReport = await llm.generate_structured(
            prompt=prompt,
            response_schema=FinalReport,
            system_prompt=WRITER_SYSTEM_PROMPT,
        )
        report.task = user_query
        report.sources = valid_sources
    except Exception as exc:
        logger.error("writer_generation_error", error=str(exc))
        evidence_objs = [
            e if isinstance(e, EvidenceItem) else EvidenceItem(**e) for e in raw_evidence[:5]
        ]
        report = FinalReport(
            task=user_query,
            summary=f"Synthesis of research regarding: {user_query}",
            findings=findings if findings else ["Research data processed."],
            evidence=evidence_objs,
            contradictions=contradictions,
            limitations=gaps if gaps else ["Analysis constrained by available web sources."],
            sources=valid_sources,
            execution=ExecutionMetadata(
                iterations=state.get("iteration_count", 0),
                llm_calls=state.get("llm_call_count", 0) + 1,
                search_queries=state.get("search_query_count", 0),
                pages_scraped=state.get("scraped_page_count", 0),
                execution_time_seconds=round(elapsed, 2),
                termination_reason="VALIDATED" if validation_passed else "NO_USABLE_EVIDENCE",
                completed=validation_passed and has_valid_evidence,
            ),
        )

    # Enforce evidence grounding and status invariants
    if not has_valid_evidence:
        report.summary = (
            "Atlas could not retrieve enough reliable evidence to produce a supported conclusion."
        )
        report.findings = ["No verified findings could be grounded from usable web content."]
        report.evidence = []
        report.sources = valid_sources
        report.research_status = "INSUFFICIENT_EVIDENCE"
        report.validation_passed = False
        report.termination_reason = state.get("termination_reason") or "NO_USABLE_EVIDENCE"
        final_status = "INSUFFICIENT_EVIDENCE"
    elif not validation_passed:
        # Preserve all grounded findings/evidence when validation incomplete but evidence exists
        if not report.summary or "could not retrieve" in report.summary.lower():
            report.summary = (
                f"Partial research synthesis for '{user_query}' grounded in {len(valid_sources)} "
                f"verified web sources ({len(raw_evidence)} evidence claims extracted)."
            )
        if not report.findings or report.findings == [
            "No verified findings could be grounded from usable web content."
        ]:
            report.findings = (
                findings
                if findings
                else [f"Grounded evidence extracted from {len(valid_sources)} web sources."]
            )
        report.sources = valid_sources
        report.research_status = "PARTIAL_EVIDENCE"
        report.validation_passed = False
        report.termination_reason = (
            state.get("termination_reason") or "PARTIAL_VALIDATION_BUDGET_EXHAUSTED"
        )
        final_status = "PARTIAL_EVIDENCE"
    else:
        report.research_status = "COMPLETED"
        report.validation_passed = True
        report.termination_reason = "VALIDATED"
        final_status = STATUS_COMPLETED

    report.execution = ExecutionMetadata(
        iterations=state.get("iteration_count", 0),
        llm_calls=state.get("llm_call_count", 0) + 1,
        search_queries=state.get("search_query_count", 0),
        pages_scraped=len(valid_sources),
        execution_time_seconds=round(elapsed, 2),
        termination_reason=report.termination_reason,
        completed=report.validation_passed,
    )

    final_report_dict = report.model_dump()
    formatted_summary = (
        f"# Research Report: {report.task}\n\n"
        f"## Status: {report.research_status}\n\n"
        f"## Executive Summary\n{report.summary}\n\n"
        f"## Key Findings\n"
        + "\n".join(f"- {f}" for f in report.findings)
        + "\n\n## Sources\n"
        + ("\n".join(f"- {s}" for s in report.sources) if report.sources else "- None")
    )

    logger.info(
        "writer_completed",
        research_status=report.research_status,
        validation_passed=report.validation_passed,
        report_summary_len=len(report.summary),
    )

    update: dict[str, Any] = {
        "final_report": final_report_dict,
        "final_answer": formatted_summary,
        "status": final_status,
        "next_agent": "finish",
        "llm_call_count": state.get("llm_call_count", 0) + 1,
    }

    LoopGuard.register_action(
        update,
        "writer",
        "generate_report",
        f"report_{final_status}:{len(report.findings)}_findings",
    )
    return update
