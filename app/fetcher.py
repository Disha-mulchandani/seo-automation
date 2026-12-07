"""URL validation, SSRF protection, and safe webpage fetching via httpx."""

from dataclasses import dataclass
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlsplit

import httpx

ALLOWED_SCHEMES = {"http", "https"}
REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
MAX_REDIRECTS = 5
REQUEST_TIMEOUT_SECONDS = 10.0
CONNECT_TIMEOUT_SECONDS = 5.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB limit
BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain"}
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal")


class URLValidationError(Exception):
    """Raised when a URL is malformed, uses an unsupported scheme, or targets a private host."""


class FetchError(Exception):
    """Raised when fetching the webpage fails due to network, size, or HTTP errors."""


@dataclass
class FetchResult:
    """Result of safely fetching an HTML webpage."""

    requested_url: str
    final_url: str
    status_code: int
    html: str


def _is_public_ip(ip_str: str) -> bool:
    """Return True only if the IP address is globally routable (not private/local/reserved)."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    # Unwrap IPv4-mapped IPv6 addresses (e.g., ::ffff:127.0.0.1) before checking ranges.
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped

    return (
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def _ensure_public_host(hostname: str, port: int) -> None:
    """Resolve hostname and block any private, loopback, link-local, or reserved IPs."""
    normalized_host = hostname.rstrip(".").lower()
    if normalized_host in BLOCKED_HOSTNAMES or normalized_host.endswith(BLOCKED_HOST_SUFFIXES):
        raise URLValidationError("Access to local or internal hostnames is not allowed.")

    # If the user entered an IP literal directly, validate it immediately.
    try:
        ipaddress.ip_address(normalized_host)
    except ValueError:
        pass
    else:
        if not _is_public_ip(normalized_host):
            raise URLValidationError("Access to private, loopback, or reserved IP addresses is not allowed.")
        return

    try:
        addr_info = socket.getaddrinfo(normalized_host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError(f"Could not resolve hostname '{normalized_host}'.") from exc

    resolved_ips = {entry[4][0] for entry in addr_info if entry[4]}
    if not resolved_ips:
        raise FetchError(f"No IP addresses resolved for '{normalized_host}'.")

    for ip_str in resolved_ips:
        if not _is_public_ip(ip_str):
            raise URLValidationError(
                f"Blocked request to '{normalized_host}' because it resolves to a non-public IP address."
            )


def validate_and_normalize_url(raw_url: str) -> str:
    """Validate format, scheme, and target host safety, returning a normalized URL."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise URLValidationError("Please enter a website URL.")

    if any(ch.isspace() for ch in cleaned):
        raise URLValidationError("URL must not contain spaces.")

    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", cleaned):
        cleaned = f"https://{cleaned}"

    try:
        parsed = urlsplit(cleaned)
    except ValueError as exc:
        raise URLValidationError("Invalid URL format.") from exc

    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise URLValidationError("Only http:// and https:// URLs are supported.")

    if parsed.username or parsed.password:
        raise URLValidationError("URLs containing embedded credentials are not allowed.")

    hostname = parsed.hostname
    if not hostname:
        raise URLValidationError("URL must include a valid domain name.")

    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise URLValidationError("URL contains an invalid port number.") from exc

    _ensure_public_host(hostname, port)
    return parsed.geturl()


def _is_html_content_type(content_type: str | None) -> bool:
    """Check whether the Content-Type header represents an HTML document."""
    if not content_type:
        return True
    mime_type = content_type.split(";", 1)[0].strip().lower()
    return mime_type in {"text/html", "application/xhtml+xml"}


async def fetch_webpage(raw_url: str) -> FetchResult:
    """Safely fetch a webpage's HTML with SSRF, timeout, redirect, and size protections."""
    requested_url = validate_and_normalize_url(raw_url)
    current_url = requested_url

    timeout = httpx.Timeout(REQUEST_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS)
    headers = {
        "User-Agent": "SEOAuditTool/1.0 (Internship Project)",
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    }

    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            headers=headers,
        ) as client:
            for redirect_count in range(MAX_REDIRECTS + 1):
                # Re-validate every URL (including redirect targets) before making a request.
                current_url = validate_and_normalize_url(current_url)

                async with client.stream("GET", current_url) as response:
                    if response.status_code in REDIRECT_STATUS_CODES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError("Received redirect response without a Location header.")
                        if redirect_count >= MAX_REDIRECTS:
                            raise FetchError(f"Exceeded maximum redirect limit ({MAX_REDIRECTS}).")
                        current_url = urljoin(current_url, location)
                        continue

                    if response.status_code >= 400:
                        raise FetchError(f"Website returned HTTP {response.status_code}.")

                    content_type = response.headers.get("content-type")
                    if not _is_html_content_type(content_type):
                        raise FetchError(f"Unsupported content type: '{content_type}'. Expected HTML.")

                    content_length = response.headers.get("content-length")
                    if content_length and content_length.isdigit():
                        if int(content_length) > MAX_RESPONSE_BYTES:
                            raise FetchError("Webpage exceeds the 2 MB maximum response size limit.")

                    chunks: list[bytes] = []
                    total_bytes = 0
                    async for chunk in response.aiter_bytes():
                        total_bytes += len(chunk)
                        if total_bytes > MAX_RESPONSE_BYTES:
                            raise FetchError("Webpage exceeds the 2 MB maximum response size limit.")
                        chunks.append(chunk)

                    encoding = response.encoding or "utf-8"
                    html = b"".join(chunks).decode(encoding, errors="replace")

                    return FetchResult(
                        requested_url=requested_url,
                        final_url=str(response.url),
                        status_code=response.status_code,
                        html=html,
                    )

            raise FetchError(f"Exceeded maximum redirect limit ({MAX_REDIRECTS}).")
    except (URLValidationError, FetchError):
        raise
    except httpx.TimeoutException as exc:
        raise FetchError("Request timed out while waiting for the website to respond.") from exc
    except httpx.RequestError as exc:
        raise FetchError(f"Network error while fetching the website: {exc}") from exc
