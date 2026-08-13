"""Data Processor Agent node executing deterministic text cleaning without LLM calls."""

from typing import Any

from app.core.logging import logger
from app.graph.state import AgentState
from app.services.loop_guard import LoopGuard
from app.tools.content_cleaner import clean_text_content


async def data_agent_node(state: AgentState) -> dict[str, Any]:
    """Deterministically cleans raw scraped document text and marks usable evidence items."""
    scraped_documents = list(state.get("scraped_documents", []))

    if not scraped_documents:
        logger.info("data_agent_no_documents")
        return {"next_agent": "supervisor"}

    logger.info("data_agent_cleaning_documents", count=len(scraped_documents))

    cleaned_documents: list[dict[str, Any]] = []
    cleaned_count = 0
    usable_count = 0

    for doc in scraped_documents:
        doc_copy = dict(doc)
        raw_text = doc.get("text", "")
        http_ok = doc.get("http_success", doc.get("success", False))

        if http_ok and raw_text and raw_text.strip():
            cleaned = clean_text_content(raw_text)
            doc_copy["text"] = cleaned
            doc_copy["word_count"] = len(cleaned.split())
            doc_copy["http_success"] = True
            doc_copy["extraction_success"] = True
            doc_copy["usable"] = True
            doc_copy["success"] = True
            doc_copy["is_cleaned"] = True
            usable_count += 1
        else:
            doc_copy["text"] = ""
            doc_copy["word_count"] = 0
            doc_copy["http_success"] = http_ok
            doc_copy["extraction_success"] = False
            doc_copy["usable"] = False
            doc_copy["success"] = False
            doc_copy["is_cleaned"] = True

        cleaned_documents.append(doc_copy)
        cleaned_count += 1

    logger.info("data_agent_completed", cleaned_count=cleaned_count, usable_count=usable_count)

    update: dict[str, Any] = {
        "scraped_documents": cleaned_documents,
        "next_agent": "supervisor",
    }

    LoopGuard.register_action(
        update,
        "data_processor",
        "clean_documents",
        f"cleaned_{cleaned_count}_usable_{usable_count}",
    )
    return update
