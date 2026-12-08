"""Dedicated security, URL validation, and SSRF protection unit tests."""

from __future__ import annotations

import socket
from unittest.mock import MagicMock, patch

import pytest

from app.core.security import (
    DNSResolutionError,
    SSRFProtectionError,
    URLValidationError,
    is_public_ip,
    normalize_and_validate_url,
    resolve_and_validate_target,
)


def _fake_getaddrinfo(*ips: str):
    records = [
        (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
        for ip in ips
    ]
    return MagicMock(return_value=records)


def test_normalizes_host_port_shorthand_and_strips_fragment():
    res = normalize_and_validate_url("  Example.COM:8443/audit?a=1#frag  ")
    assert res.normalized_url == "https://example.com:8443/audit?a=1"
    assert res.hostname == "example.com"
    assert res.port == 8443


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "   ",
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,<h1>hi</h1>",
        "ssh:127.0.0.1",
        "dict://127.0.0.1:6379/info",
        "https://user:pass@example.com/",
        "https://evil.com\\@127.0.0.1/",
        "https://example.com/has space",
        "https://localhost-only",
        "http://2130706433/",
        "http://0177.0.0.1/",
        "http://127.1/",
        "http://0x7f.0.0.1/",
    ],
)
def test_rejects_disallowed_schemes_credentials_and_obfuscated_hosts(bad_url: str):
    with pytest.raises(URLValidationError):
        normalize_and_validate_url(bad_url)


@pytest.mark.parametrize(
    "ip,expected",
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1:248:1893:25c8:1946", True),
        ("127.0.0.1", False),
        ("10.0.0.1", False),
        ("172.16.5.4", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:7f00:1", False),
        ("fe80::1%eth0", False),
        ("fc00::1", False),
        ("2002:7f00:0001::", False),  # 6to4 embedding 127.0.0.1
    ],
)
def test_is_public_ip_blocks_all_non_global_and_tunneled_ranges(ip: str, expected: bool):
    assert is_public_ip(ip) is expected


@pytest.mark.asyncio
async def test_blocks_local_hostnames_and_private_ip_literals():
    for url in (
        "http://localhost/admin",
        "https://metadata.google.internal/computeMetadata/v1/",
        "http://service.local/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
    ):
        with pytest.raises((SSRFProtectionError, URLValidationError)):
            await resolve_and_validate_target(url)


@pytest.mark.asyncio
async def test_mixed_dns_records_blocked_if_any_ip_is_private():
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34", "10.0.0.5")):
        with pytest.raises(SSRFProtectionError):
            await resolve_and_validate_target("https://rebind.example.com/")


@pytest.mark.asyncio
async def test_returns_pinned_public_ip_and_preserves_host_header():
    with patch("socket.getaddrinfo", _fake_getaddrinfo("93.184.216.34")):
        target = await resolve_and_validate_target("https://Example.COM/docs")
    assert target.pinned_ip == "93.184.216.34"
    assert target.pinned_url == "https://93.184.216.34/docs"
    assert target.host_header == "example.com"


@pytest.mark.asyncio
async def test_dns_failure_raises_dns_resolution_error():
    with patch("socket.getaddrinfo", MagicMock(side_effect=socket.gaierror("fail"))):
        with pytest.raises(DNSResolutionError):
            await resolve_and_validate_target("https://missing.example.com/")
