"""Safe async website HTML fetcher with SSRF, redirect, size, and MIME protections."""

from __future__ import annotations

from dataclasses import dataclass
import ssl
from urllib.parse import urljoin

import httpx

from app.core.security import SecurityError, resolve_and_validate_target

REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 5
CONNECT_TIMEOUT_SECONDS = 5.0
READ_TIMEOUT_SECONDS = 10.0
WRITE_TIMEOUT_SECONDS = 5.0
POOL_TIMEOUT_SECONDS = 5.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB
ALLOWED_HTML_MIME_TYPES = frozenset({"text/html", "application/xhtml+xml"})
DEFAULT_USER_AGENT = "SEOAuditTool/1.0 (+https://example.com/bot)"


class FetchError(Exception):
    """Base exception for errors encountered while fetching a validated webpage."""


class FetchTimeoutError(FetchError):
    """Raised when connecting to or reading from the target server times out."""


class FetchSSLError(FetchError):
    """Raised when TLS/SSL certificate verification or handshake fails."""


class FetchConnectionError(FetchError):
    """Raised when a network or socket-level connection error occurs."""


class FetchHTTPError(FetchError):
    """Raised when the target server returns an HTTP 4xx/5xx or malformed redirect."""

    def __init__(self, message: str, *, status_code: int, url: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.url = url


class UnsupportedContentTypeError(FetchError):
    """Raised when the response Content-Type is missing or not HTML/XHTML."""

    def __init__(self, message: str, *, content_type: str | None) -> None:
        super().__init__(message)
        self.content_type = content_type


class ResponseTooLargeError(FetchError):
    """Raised when the response exceeds MAX_RESPONSE_BYTES."""


class RedirectLimitError(FetchError):
    """Raised when redirects exceed MAX_REDIRECTS or form a redirect loop."""


@dataclass(frozen=True)
class FetchResult:
    """Validated HTML webpage response passed to the SEO analyzer."""

    requested_url: str
    final_url: str
    status_code: int
    content_type: str
    encoding: str
    content_length_bytes: int
    redirect_chain: tuple[str, ...]
    html: str


def is_html_content_type(content_type: str | None) -> bool:
    """Return True only when Content-Type explicitly indicates HTML or XHTML."""
    if not content_type:
        return False
    mime_type = content_type.split(";", 1)[0].strip().lower()
    return mime_type in ALLOWED_HTML_MIME_TYPES


def _is_ssl_exception(exc: BaseException) -> bool:
    """Walk exception causes/contexts to detect underlying ssl.SSLError."""
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLError):
            return True
        current = current.__cause__ or current.__context__
    return False


def _decode_html(raw_bytes: bytes, response: httpx.Response) -> tuple[str, str]:
    """Decode raw response bytes using declared encoding with safe UTF-8 fallback."""
    encoding = response.encoding or "utf-8"
    try:
        return raw_bytes.decode(encoding, errors="replace"), encoding
    except LookupError:
        return raw_bytes.decode("utf-8", errors="replace"), "utf-8"


def _build_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    """Construct a hardened httpx.AsyncClient with manual redirects and strict TLS."""
    timeout = httpx.Timeout(
        connect=CONNECT_TIMEOUT_SECONDS,
        read=READ_TIMEOUT_SECONDS,
        write=WRITE_TIMEOUT_SECONDS,
        pool=POOL_TIMEOUT_SECONDS,
    )
    return httpx.AsyncClient(
        timeout=timeout,
        follow_redirects=False,
        verify=True,
        trust_env=False,
        transport=transport,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.1",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )


async def fetch_webpage(
    raw_url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    max_bytes: int = MAX_RESPONSE_BYTES,
    max_redirects: int = MAX_REDIRECTS,
) -> FetchResult:
    """Validate an untrusted URL, follow safe redirects, and return bounded HTML."""
    current_url = raw_url
    requested_url: str | None = None
    visited_urls: set[str] = set()
    redirect_chain: list[str] = []

    try:
        async with _build_client(transport=transport) as client:
            for redirect_count in range(max_redirects + 1):
                target = await resolve_and_validate_target(current_url)

                if requested_url is None:
                    requested_url = target.normalized_url

                if target.normalized_url in visited_urls:
                    raise RedirectLimitError(
                        f"Redirect loop detected at '{target.normalized_url}'."
                    )
                visited_urls.add(target.normalized_url)

                # Prevent cookie leakage across redirect hops and pin connection to validated IP.
                client.cookies.clear()
                request_headers = {"Host": target.host_header}
                extensions = {"sni_hostname": target.hostname}

                async with client.stream(
                    "GET",
                    target.pinned_url,
                    headers=request_headers,
                    extensions=extensions,
                ) as response:
                    if response.status_code in REDIRECT_STATUS_CODES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchHTTPError(
                                f"Redirect response ({response.status_code}) missing Location header.",
                                status_code=response.status_code,
                                url=target.normalized_url,
                            )
                        if redirect_count >= max_redirects:
                            raise RedirectLimitError(
                                f"Exceeded maximum redirect limit ({max_redirects})."
                            )
                        redirect_chain.append(target.normalized_url)
                        current_url = urljoin(target.normalized_url, location.strip())
                        continue

                    if response.status_code >= 400:
                        raise FetchHTTPError(
                            f"Target website returned HTTP {response.status_code}.",
                            status_code=response.status_code,
                            url=target.normalized_url,
                        )

                    content_type = response.headers.get("content-type")
                    if not is_html_content_type(content_type):
                        raise UnsupportedContentTypeError(
                            f"Unsupported Content-Type '{content_type}'. Only HTML documents are allowed.",
                            content_type=content_type,
                        )

                    content_length_hdr = response.headers.get("content-length")
                    if content_length_hdr and content_length_hdr.strip().isdigit():
                        if int(content_length_hdr.strip()) > max_bytes:
                            raise ResponseTooLargeError(
                                f"Response Content-Length exceeds {max_bytes} byte limit."
                            )

                    buffer = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(buffer) + len(chunk) > max_bytes:
                            raise ResponseTooLargeError(
                                f"Response body exceeded {max_bytes} byte limit while streaming."
                            )
                        buffer.extend(chunk)

                    raw_bytes = bytes(buffer)
                    html, encoding = _decode_html(raw_bytes, response)

                    return FetchResult(
                        requested_url=requested_url,
                        final_url=target.normalized_url,
                        status_code=response.status_code,
                        content_type=content_type or "",
                        encoding=encoding,
                        content_length_bytes=len(raw_bytes),
                        redirect_chain=tuple(redirect_chain),
                        html=html,
                    )

            raise RedirectLimitError(f"Exceeded maximum redirect limit ({max_redirects}).")
    except (SecurityError, FetchError):
        raise
    except httpx.TimeoutException as exc:
        raise FetchTimeoutError("Request timed out while fetching the website.") from exc
    except httpx.ConnectError as exc:
        if _is_ssl_exception(exc):
            raise FetchSSLError(f"SSL/TLS verification or handshake failed: {exc}") from exc
        raise FetchConnectionError(f"Failed to connect to the target website: {exc}") from exc
    except httpx.RequestError as exc:
        if _is_ssl_exception(exc):
            raise FetchSSLError(f"SSL/TLS error while communicating with target: {exc}") from exc
        raise FetchConnectionError(f"Network error while fetching the website: {exc}") from exc
