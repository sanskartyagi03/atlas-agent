"""Evidence processing and prompt injection isolation helpers."""

from typing import Any

from app.schemas.agent import EvidenceItem


def format_documents_for_llm(scraped_documents: list[dict[str, Any]]) -> str:
    """Wraps scraped content inside explicit anti-injection XML boundaries.

    Guards against prompt injection attacks originating from untrusted web pages.
    """
    if not scraped_documents:
        return "No web content available."

    formatted_blocks: list[str] = []
    for idx, doc in enumerate(scraped_documents, 1):
        url = doc.get("url", "unknown")
        title = doc.get("title", "Untitled")
        text = doc.get("text", "")

        block = (
            f"<retrieved_document index='{idx}'>\n"
            f"<source_url>{url}</source_url>\n"
            f"<title>{title}</title>\n"
            f"<content>\n{text}\n</content>\n"
            f"</retrieved_document>"
        )
        formatted_blocks.append(block)

    return "\n\n".join(formatted_blocks)


def deduplicate_evidence(evidence_list: list[EvidenceItem]) -> list[EvidenceItem]:
    """Deduplicates evidence items based on claim text similarity and source URL."""
    seen_claims: set[str] = set()
    unique_evidence: list[EvidenceItem] = []

    for item in evidence_list:
        claim_key = f"{item.claim.lower().strip()}:{item.source_url}"
        if claim_key not in seen_claims:
            seen_claims.add(claim_key)
            unique_evidence.append(item)

    return unique_evidence
