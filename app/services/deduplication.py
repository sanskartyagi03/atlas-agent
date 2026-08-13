"""Deduplication and action fingerprinting services for deterministic loop prevention."""

import hashlib
import re

from app.tools.url_utils import normalize_url


def normalize_query(query: str) -> str:
    """Normalizes search query by lowercasing, stripping punctuation & whitespace."""
    clean = query.lower().strip()
    clean = re.sub(r"[^\w\s]", "", clean)
    return re.sub(r"\s+", " ", clean)


def compute_action_signature(agent_name: str, action: str, input_payload: str) -> str:
    """Computes a deterministic SHA256 signature for an agent action and input."""
    raw = f"{agent_name.strip().lower()}:{action.strip().lower()}:{input_payload.strip().lower()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class DeduplicationService:
    """Tracks queries, URLs, and action signatures to prevent duplicate research operations."""

    @staticmethod
    def is_duplicate_query(query: str, executed_queries: list[str]) -> bool:
        norm_q = normalize_query(query)
        return any(normalize_query(eq) == norm_q for eq in executed_queries)

    @staticmethod
    def is_duplicate_url(url: str, visited_urls: list[str]) -> bool:
        norm_target = normalize_url(url)
        return any(normalize_url(vu) == norm_target for vu in visited_urls)

    @staticmethod
    def filter_new_urls(urls: list[str], visited_urls: list[str]) -> list[str]:
        """Filters out URLs that have already been visited."""
        seen_visited = {normalize_url(v) for v in visited_urls}
        new_urls: list[str] = []
        for u in urls:
            norm_u = normalize_url(u)
            if norm_u not in seen_visited:
                new_urls.append(u)
                seen_visited.add(norm_u)
        return new_urls
