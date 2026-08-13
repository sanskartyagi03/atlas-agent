"""Deterministic content cleaning, boilerplate stripping, and chunking utility."""

import re


def clean_text_content(text: str, max_length: int = 15000) -> str:
    """Cleans text deterministically without wasting LLM calls.

    Strips control characters, normalizes whitespace, removes common web footer boilerplate,
    and truncates to safe character length.
    """
    if not text:
        return ""

    # Strip control characters except newline and tab
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", "", text)

    # Normalize carriage returns and multiple newlines
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)

    # Normalize repeated spaces and tabs
    text = re.sub(r"[ \t]+", " ", text)

    # Filter out common web boilerplate lines
    boilerplate_patterns = [
        r"^cookie policy$",
        r"^accept all cookies$",
        r"^all rights reserved\b",
        r"^terms of service$",
        r"^privacy policy$",
        r"^subscribe to newsletter$",
        r"^share on facebook$",
        r"^share on twitter$",
    ]

    lines = text.split("\n")
    filtered_lines: list[str] = []

    for line in lines:
        stripped_line = line.strip()
        if not stripped_line:
            continue
        is_bp = any(re.search(pat, stripped_line, re.IGNORECASE) for pat in boilerplate_patterns)
        if not is_bp:
            filtered_lines.append(stripped_line)

    cleaned = "\n\n".join(filtered_lines)

    # Truncate to maximum safe character boundary
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length] + "\n\n[Content truncated due to size limits...]"

    return cleaned


def chunk_text(text: str, chunk_size: int = 1500, overlap: int = 200) -> list[str]:
    """Splits cleaned text into overlapping paragraphs/chunks for downstream synthesis."""
    if not text:
        return []

    paragraphs = text.split("\n\n")
    chunks: list[str] = []
    current_chunk: list[str] = []
    current_length = 0

    for p in paragraphs:
        p_len = len(p)
        if current_length + p_len > chunk_size and current_chunk:
            chunks.append("\n\n".join(current_chunk))
            # Keep last paragraph for overlap
            current_chunk = current_chunk[-1:] if overlap > 0 else []
            current_length = sum(len(c) for c in current_chunk)

        current_chunk.append(p)
        current_length += p_len

    if current_chunk:
        chunks.append("\n\n".join(current_chunk))

    return chunks
