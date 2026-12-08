"""Security utilities for URL validation, SSRF protection, and DNS pinning."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import ipaddress
import re
import socket
from urllib.parse import urlsplit, urlunsplit

ALLOWED_SCHEMES = frozenset({"http", "https"})
MAX_URL_LENGTH = 2048

BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
    }
)

BLOCKED_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".localdomain",
    ".home.arpa",
)

# Explicit defense-in-depth ranges (in addition to ip.is_global checks).
BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),      # CGNAT (RFC 6598)
    ipaddress.ip_network("127.0.0.0/8"),        # Loopback
    ipaddress.ip_network("169.254.0.0/16"),     # Link-local & cloud metadata
    ipaddress.ip_network("172.16.0.0/12"),      # Private RFC 1918
    ipaddress.ip_network("192.0.0.0/24"),       # IETF protocol assignments
    ipaddress.ip_network("192.0.2.0/24"),       # TEST-NET-1
    ipaddress.ip_network("192.168.0.0/16"),     # Private RFC 1918
    ipaddress.ip_network("198.18.0.0/15"),      # Benchmarking
    ipaddress.ip_network("198.51.100.0/24"),    # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),     # TEST-NET-3
    ipaddress.ip_network("224.0.0.0/4"),        # Multicast
    ipaddress.ip_network("240.0.0.0/4"),        # Reserved / broadcast
    ipaddress.ip_network("::/128"),             # Unspecified
    ipaddress.ip_network("::1/128"),            # Loopback
    ipaddress.ip_network("::ffff:0:0/96"),      # IPv4-mapped IPv6
    ipaddress.ip_network("64:ff9b::/96"),       # NAT64
    ipaddress.ip_network("64:ff9b:1::/48"),     # NAT64 local-use
    ipaddress.ip_network("100::/64"),           # Discard-only
    ipaddress.ip_network("2001::/32"),          # Teredo
    ipaddress.ip_network("2001:2::/48"),        # Benchmarking
    ipaddress.ip_network("2001:db8::/32"),      # Documentation
    ipaddress.ip_network("2002::/16"),          # 6to4
    ipaddress.ip_network("fc00::/7"),           # Unique local address
    ipaddress.ip_network("fe80::/10"),          # Link-local
    ipaddress.ip_network("fec0::/10"),          # Deprecated site-local
    ipaddress.ip_network("ff00::/8"),           # Multicast
)

_OPAQUE_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:(?!//)")
_HOST_PORT_SHORTHAND_RE = re.compile(r"^(?:\[[^\]]+\]|[a-zA-Z0-9.-]+\.[a-zA-Z0-9-]+):\d+(?:[/?#]|$)")
_HOSTNAME_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$", re.IGNORECASE)
_NUMERIC_IPV4_LIKE_LABEL_RE = re.compile(r"^(?:0x[0-9a-f]+|0[0-7]+|\d+)$", re.IGNORECASE)


class SecurityError(Exception):
    """Base exception for URL validation and SSRF protection failures."""


class URLValidationError(SecurityError):
    """Raised when a URL is malformed, too long, or uses a disallowed scheme/syntax."""


class SSRFProtectionError(SecurityError):
    """Raised when a URL or resolved IP targets a non-public or prohibited network."""


class DNSResolutionError(SecurityError):
    """Raised when hostname DNS resolution fails or returns no usable addresses."""


@dataclass(frozen=True)
class NormalizedURL:
    """Validated and normalized URL components prior to DNS resolution."""

    normalized_url: str
    scheme: str
    hostname: str
    port: int
    path_and_query: str
    host_header: str


@dataclass(frozen=True)
class ValidatedTarget:
    """DNS-verified target ready for pinned HTTP/HTTPS connection."""

    normalized_url: str
    scheme: str
    hostname: str
    port: int
    host_header: str
    resolved_ips: tuple[str, ...]
    pinned_ip: str
    pinned_url: str


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _format_host_for_url(host: str) -> str:
    """Wrap IPv6 literals in brackets when building URLs or Host headers."""
    try:
        parsed_ip = ipaddress.ip_address(host)
    except ValueError:
        return host
    return f"[{parsed_ip.compressed}]" if isinstance(parsed_ip, ipaddress.IPv6Address) else str(parsed_ip)


def is_public_ip(ip_str: str) -> bool:
    """Return True only if ip_str is a globally routable public IP address."""
    if not ip_str or "%" in ip_str:
        return False

    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False

    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_ip(str(ip.ipv4_mapped))
        if ip.sixtofour is not None and not is_public_ip(str(ip.sixtofour)):
            return False
        if ip.teredo is not None:
            server_ip, client_ip = ip.teredo
            if not is_public_ip(str(server_ip)) or not is_public_ip(str(client_ip)):
                return False

    if any(ip in network for network in BLOCKED_NETWORKS):
        return False

    return (
        ip.is_global
        and not ip.is_private
        and not ip.is_loopback
        and not ip.is_link_local
        and not ip.is_multicast
        and not ip.is_reserved
        and not ip.is_unspecified
    )


def normalize_and_validate_url(raw_url: str) -> NormalizedURL:
    """Validate URL syntax, scheme, credentials, port, and hostname structure."""
    if not isinstance(raw_url, str):
        raise URLValidationError("URL must be a string.")

    cleaned = raw_url.strip()
    if not cleaned:
        raise URLValidationError("Please provide a website URL.")

    if len(cleaned) > MAX_URL_LENGTH:
        raise URLValidationError(f"URL exceeds maximum length of {MAX_URL_LENGTH} characters.")

    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in cleaned):
        raise URLValidationError("URL must not contain whitespace or control characters.")

    if "://" not in cleaned:
        if _OPAQUE_SCHEME_RE.match(cleaned) and not _HOST_PORT_SHORTHAND_RE.match(cleaned):
            raise URLValidationError("Only http:// and https:// URLs are supported.")
        cleaned = f"https://{cleaned}"

    try:
        parsed = urlsplit(cleaned)
    except ValueError as exc:
        raise URLValidationError("Invalid URL format.") from exc

    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise URLValidationError("Only http:// and https:// URLs are supported.")

    if "\\" in parsed.netloc:
        raise URLValidationError("URL authority must not contain backslashes.")

    if parsed.username is not None or parsed.password is not None:
        raise URLValidationError("URLs containing embedded credentials are not allowed.")

    raw_hostname = parsed.hostname
    if not raw_hostname:
        raise URLValidationError("URL must include a valid hostname.")

    if "%" in raw_hostname:
        raise URLValidationError("Zone identifiers are not allowed in hostnames.")

    try:
        port = parsed.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise URLValidationError("URL contains an invalid port number.") from exc

    if not (1 <= port <= 65535):
        raise URLValidationError("Port number must be between 1 and 65535.")

    hostname = raw_hostname.rstrip(".").lower()
    if not hostname:
        raise URLValidationError("URL must include a valid hostname.")

    if not _is_ip_literal(hostname):
        try:
            hostname = hostname.encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise URLValidationError("Hostname contains invalid internationalized characters.") from exc

        if len(hostname) > 253 or "." not in hostname:
            raise URLValidationError("Hostname must be a valid fully qualified domain name.")

        labels = hostname.split(".")
        if any(not _HOSTNAME_LABEL_RE.match(label) for label in labels):
            raise URLValidationError("Hostname contains invalid characters or labels.")
        if all(_NUMERIC_IPV4_LIKE_LABEL_RE.match(label) for label in labels):
            raise URLValidationError("Non-standard or shorthand numeric IP addresses are not allowed.")

    default_port = 443 if scheme == "https" else 80
    formatted_host = _format_host_for_url(hostname)
    host_header = formatted_host if port == default_port else f"{formatted_host}:{port}"

    path = parsed.path or "/"
    normalized_url = urlunsplit((scheme, host_header, path, parsed.query, ""))
    path_and_query = f"{path}?{parsed.query}" if parsed.query else path

    return NormalizedURL(
        normalized_url=normalized_url,
        scheme=scheme,
        hostname=hostname,
        port=port,
        path_and_query=path_and_query,
        host_header=host_header,
    )


def validate_hostname_safety(hostname: str) -> None:
    """Block prohibited local/internal hostnames and non-public IP literals."""
    normalized_host = hostname.rstrip(".").lower()
    if normalized_host in BLOCKED_HOSTNAMES or normalized_host.endswith(BLOCKED_HOST_SUFFIXES):
        raise SSRFProtectionError("Access to local or internal hostnames is prohibited.")

    if _is_ip_literal(normalized_host) and not is_public_ip(normalized_host):
        raise SSRFProtectionError(
            "Access to private, loopback, link-local, multicast, or reserved IP addresses is prohibited."
        )


def _select_pinned_ip(ips: list[str]) -> str:
    """Prefer an IPv4 address when both IPv4 and IPv6 are available, preserving order."""
    for ip in ips:
        if isinstance(ipaddress.ip_address(ip), ipaddress.IPv4Address):
            return ip
    return ips[0]


async def resolve_and_validate_target(raw_url: str) -> ValidatedTarget:
    """Validate URL, resolve DNS, block unsafe IPs, and return an IP-pinned target."""
    normalized = normalize_and_validate_url(raw_url)
    validate_hostname_safety(normalized.hostname)

    if _is_ip_literal(normalized.hostname):
        resolved_ips = [normalized.hostname]
    else:
        loop = asyncio.get_running_loop()
        try:
            addr_info = await loop.getaddrinfo(
                normalized.hostname,
                normalized.port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as exc:
            raise DNSResolutionError(f"Could not resolve hostname '{normalized.hostname}'.") from exc

        unique_ips: list[str] = []
        seen: set[str] = set()
        for entry in addr_info:
            sockaddr = entry[4]
            if not sockaddr:
                continue
            ip_str = sockaddr[0]
            if "%" in ip_str:
                raise SSRFProtectionError("Resolved IP address with zone identifier is prohibited.")
            if ip_str not in seen:
                seen.add(ip_str)
                unique_ips.append(ip_str)

        if not unique_ips:
            raise DNSResolutionError(f"No IP addresses resolved for '{normalized.hostname}'.")

        for ip_str in unique_ips:
            if not is_public_ip(ip_str):
                raise SSRFProtectionError(
                    f"Blocked '{normalized.hostname}' because it resolves to a non-public IP ({ip_str})."
                )

        resolved_ips = unique_ips

    pinned_ip = _select_pinned_ip(resolved_ips)
    formatted_pinned_ip = _format_host_for_url(pinned_ip)
    default_port = 443 if normalized.scheme == "https" else 80
    pinned_netloc = (
        formatted_pinned_ip
        if normalized.port == default_port
        else f"{formatted_pinned_ip}:{normalized.port}"
    )
    pinned_url = f"{normalized.scheme}://{pinned_netloc}{normalized.path_and_query}"

    return ValidatedTarget(
        normalized_url=normalized.normalized_url,
        scheme=normalized.scheme,
        hostname=normalized.hostname,
        port=normalized.port,
        host_header=normalized.host_header,
        resolved_ips=tuple(resolved_ips),
        pinned_ip=pinned_ip,
        pinned_url=pinned_url,
    )
