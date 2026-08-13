"""Unit tests for WebScraper and SSRF safety validations."""

import pytest

from app.exceptions.errors import SSRFValidationError
from app.tools.url_utils import normalize_url, validate_url_safety
from app.tools.web_scraper import WebScraper


def test_ssrf_blocking_loopback_and_private_ips():
    """Verify SSRF validator blocks localhost, 127.0.0.1, ::1, and private IPs."""
    forbidden_urls = [
        "http://localhost:8080/admin",
        "http://127.0.0.1/secret",
        "http://0.0.0.0/",
        "http://192.168.1.1/router",
        "http://10.0.0.1/internal",
        "http://172.16.0.1/api",
    ]

    for url in forbidden_urls:
        with pytest.raises(SSRFValidationError):
            validate_url_safety(url)


def test_ssrf_blocking_invalid_schemes():
    """Verify SSRF validator blocks non-http/https schemes."""
    forbidden_schemes = [
        "file:///etc/passwd",
        "ftp://example.com/data.txt",
        "gopher://example.com/",
        "javascript:alert(1)",
    ]

    for url in forbidden_schemes:
        with pytest.raises(SSRFValidationError):
            validate_url_safety(url)


def test_ssrf_allowing_public_urls():
    """Verify SSRF validator permits normal public URLs."""
    valid_urls = [
        "https://example.com/article",
        "http://techcrunch.com/news",
        "https://arxiv.org/abs/2301.00001",
    ]

    for url in valid_urls:
        assert validate_url_safety(url) == url


def test_url_normalization():
    """Verify URL normalization strips tracking parameters and trailing slashes."""
    raw_url = "HTTPS://Example.COM:443/Path/To/Page/?utm_source=google&fbclid=123&topic=ai"
    normalized = normalize_url(raw_url)
    assert normalized.startswith("https://example.com/Path/To/Page")
    assert "utm_source" not in normalized
    assert "fbclid" not in normalized
    assert "topic=ai" in normalized


@pytest.mark.asyncio
async def test_scraper_ssrf_integration():
    """Verify scraper gracefully returns failed ScrapedDocument when SSRF policy blocks URL."""
    scraper = WebScraper()
    doc = await scraper.scrape("http://localhost:8080/admin")
    assert doc.success is False
    assert "SSRF Policy Block" in doc.error
