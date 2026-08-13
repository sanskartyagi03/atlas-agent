"""URL utilities for SSRF validation, hostname resolution, and URL normalization."""

import ipaddress
import socket
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from app.core.constants import ALLOWED_SCHEMES
from app.exceptions.errors import SSRFValidationError

FORBIDDEN_HOSTNAMES = {"localhost", "loopback", "0.0.0.0", "metadata.google.internal"}


def is_ip_private_or_loopback(ip_str: str) -> bool:
    """Checks if an IP address string belongs to private, loopback, or link-local ranges."""
    try:
        ip = ipaddress.ip_address(ip_str)
        return (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or str(ip) == "0.0.0.0"
        )
    except ValueError:
        return False


def validate_url_safety(url: str) -> str:
    """Validates URL scheme and checks for potential SSRF targets.

    Raises SSRFValidationError if the URL points to forbidden internal hostnames,
    loopback addresses, private IP subnets, or non-http(s) schemes.
    """
    try:
        parsed = urlparse(url)
    except Exception as exc:
        raise SSRFValidationError(f"Invalid URL structure: {url}") from exc

    if not parsed.scheme or parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise SSRFValidationError(
            f"Forbidden URL scheme '{parsed.scheme}'. Only http and https are permitted."
        )

    hostname = parsed.hostname
    if not hostname:
        raise SSRFValidationError(f"URL missing valid hostname: {url}")

    hostname_lower = hostname.lower()

    if hostname_lower in FORBIDDEN_HOSTNAMES:
        raise SSRFValidationError(f"Forbidden target hostname '{hostname}'.")

    # Check direct IP addresses
    if is_ip_private_or_loopback(hostname_lower):
        raise SSRFValidationError(f"Forbidden target IP address '{hostname}'.")

    # Resolve domain names to IP addresses to prevent DNS pinning/rebinding SSRF attacks
    try:
        addr_info = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
        for _family, _socktype, _proto, _canonname, sockaddr in addr_info:
            ip_addr = sockaddr[0]
            if is_ip_private_or_loopback(ip_addr):
                raise SSRFValidationError(
                    f"Domain '{hostname}' resolved to private IP address '{ip_addr}'."
                )
    except socket.gaierror:
        # Ignore DNS resolution failures here; httpx will handle connection errors
        pass
    except Exception as exc:
        if isinstance(exc, SSRFValidationError):
            raise
        # Log resolution issue silently
        pass

    return url


def normalize_url(url: str) -> str:
    """Normalizes URL for strict deduplication.

    Lowercases host, strips trailing slashes, and removes tracking query params.
    """
    try:
        parsed = urlparse(url.strip())
        scheme = parsed.scheme.lower()
        netloc = parsed.netloc.lower()

        # Remove default ports
        if netloc.endswith(":80") and scheme == "http":
            netloc = netloc[:-3]
        elif netloc.endswith(":443") and scheme == "https":
            netloc = netloc[:-4]

        path = parsed.path.rstrip("/")
        if not path:
            path = ""

        # Filter out common tracking query parameters
        tracking_params = {
            "utm_source",
            "utm_medium",
            "utm_campaign",
            "utm_term",
            "utm_content",
            "fbclid",
            "gclid",
        }
        query_pairs = parse_qsl(parsed.query, keep_blank_values=False)
        filtered_query = [(k, v) for k, v in query_pairs if k.lower() not in tracking_params]
        query_str = urlencode(filtered_query)

        return urlunparse((scheme, netloc, path, parsed.params, query_str, ""))
    except Exception:
        return url.strip()
