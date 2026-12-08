"""SSRF-safe robots.txt fetcher and crawl-policy parser."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.security import SecurityError, normalize_and_validate_url, resolve_and_validate_target

MAX_ROBOTS_BYTES = 512 * 1024  # 512 KB
MAX_ROBOTS_REDIRECTS = 3
ROBOTS_TIMEOUT_SECONDS = 5.0
REDIRECT_STATUS_CODES = frozenset({301, 302, 303, 307, 308})


@dataclass(frozen=True)
class RobotsRule:
    """Single Allow or Disallow path rule."""

    allow: bool
    path: str


@dataclass(frozen=True)
class RobotsReport:
    """Parsed robots.txt metadata and crawl policy for an origin."""

    robots_url: str
    exists: bool
    reachable: bool
    status_code: int | None
    sitemap_urls: tuple[str, ...] = ()
    crawl_delay_seconds: float | None = None
    rules: tuple[RobotsRule, ...] = field(default_factory=tuple)
    error: str | None = None

    def is_url_allowed(self, target_url: str) -> bool:
        """Evaluate whether target_url path is permitted under parsed rules (longest-match wins)."""
        if not self.exists or not self.rules:
            return True

        parsed = urlsplit(target_url)
        path_with_query = parsed.path or "/"
        if parsed.query:
            path_with_query = f"{path_with_query}?{parsed.query}"

        best_match: RobotsRule | None = None
        best_length = -1

        for rule in self.rules:
            pattern = rule.path
            if not pattern:
                continue
            if _matches_robots_pattern(path_with_query, pattern):
                if len(pattern) > best_length or (
                    len(pattern) == best_length and rule.allow
                ):
                    best_match = rule
                    best_length = len(pattern)

        if best_match is None:
            return True
        return best_match.allow


def _matches_robots_pattern(path: str, pattern: str) -> bool:
    """Match standard robots.txt prefix and '*' / '$' wildcards cleanly."""
    if "*" not in pattern and not pattern.endswith("$"):
        return path.startswith(pattern)

    anchored_end = pattern.endswith("$")
    core = pattern[:-1] if anchored_end else pattern
    parts = core.split("*")
    pos = 0

    if not path.startswith(parts[0]):
        return False
    pos = len(parts[0])

    for segment in parts[1:]:
        if not segment:
            continue
        idx = path.find(segment, pos)
        if idx == -1:
            return False
        pos = idx + len(segment)

    if anchored_end:
        return pos == len(path)
    return True


def parse_robots_txt(raw_text: str, robots_url: str, *, user_agent: str = "seoaudittool") -> RobotsReport:
    """Parse robots.txt directives for matching user-agent or wildcard '*'."""
    groups: list[tuple[list[str], list[RobotsRule], float | None]] = []
    current_agents: list[str] = []
    current_rules: list[RobotsRule] = []
    current_delay: float | None = None
    seen_directive_in_group = False
    sitemaps: list[str] = []

    for raw_line in raw_text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue

        field_name, field_val = line.split(":", 1)
        key = field_name.strip().lower()
        val = field_val.strip()

        if key == "sitemap":
            if val:
                resolved = urljoin(robots_url, val)
                if resolved not in sitemaps:
                    sitemaps.append(resolved)
            continue

        if key == "user-agent":
            if seen_directive_in_group:
                groups.append((current_agents, current_rules, current_delay))
                current_agents = []
                current_rules = []
                current_delay = None
                seen_directive_in_group = False
            if val:
                current_agents.append(val.lower())
            continue

        seen_directive_in_group = True
        if key == "disallow":
            if val:
                current_rules.append(RobotsRule(allow=False, path=val))
        elif key == "allow":
            if val:
                current_rules.append(RobotsRule(allow=True, path=val))
        elif key == "crawl-delay":
            try:
                parsed_delay = float(val)
                if parsed_delay >= 0:
                    current_delay = parsed_delay
            except ValueError:
                pass

    if current_agents or current_rules:
        groups.append((current_agents, current_rules, current_delay))

    # Prefer specific agent group if present, else wildcard '*' groups.
    specific_rules: list[RobotsRule] = []
    wildcard_rules: list[RobotsRule] = []
    specific_delay: float | None = None
    wildcard_delay: float | None = None

    for agents, rules, delay in groups:
        if any(user_agent in ag for ag in agents):
            specific_rules.extend(rules)
            if delay is not None:
                specific_delay = delay
        elif "*" in agents:
            wildcard_rules.extend(rules)
            if delay is not None:
                wildcard_delay = delay

    active_rules = tuple(specific_rules if specific_rules else wildcard_rules)
    active_delay = specific_delay if specific_rules else wildcard_delay

    return RobotsReport(
        robots_url=robots_url,
        exists=True,
        reachable=True,
        status_code=200,
        sitemap_urls=tuple(sitemaps),
        crawl_delay_seconds=active_delay,
        rules=active_rules,
    )


async def fetch_and_parse_robots(
    base_url: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RobotsReport:
    """Safely fetch /robots.txt for base_url's origin with SSRF validation on every hop."""
    try:
        normalized = normalize_and_validate_url(base_url)
    except SecurityError as exc:
        return RobotsReport(
            robots_url=base_url,
            exists=False,
            reachable=False,
            status_code=None,
            error=str(exc),
        )

    origin_robots = f"{normalized.scheme}://{normalized.host_header}/robots.txt"
    current_url = origin_robots
    visited: set[str] = set()

    timeout = httpx.Timeout(ROBOTS_TIMEOUT_SECONDS, connect=ROBOTS_TIMEOUT_SECONDS)
    try:
        async with httpx.AsyncClient(
            timeout=timeout,
            follow_redirects=False,
            verify=True,
            trust_env=False,
            transport=transport,
            headers={"User-Agent": "SEOAuditTool/1.0"},
        ) as client:
            for hop in range(MAX_ROBOTS_REDIRECTS + 1):
                target = await resolve_and_validate_target(current_url)
                if target.normalized_url in visited:
                    return RobotsReport(
                        robots_url=origin_robots,
                        exists=False,
                        reachable=False,
                        status_code=None,
                        error="Redirect loop detected while fetching robots.txt.",
                    )
                visited.add(target.normalized_url)
                client.cookies.clear()

                async with client.stream(
                    "GET",
                    target.pinned_url,
                    headers={"Host": target.host_header},
                    extensions={"sni_hostname": target.hostname},
                ) as response:
                    if response.status_code in REDIRECT_STATUS_CODES:
                        location = response.headers.get("location")
                        if not location or hop >= MAX_ROBOTS_REDIRECTS:
                            return RobotsReport(
                                robots_url=origin_robots,
                                exists=False,
                                reachable=False,
                                status_code=response.status_code,
                                error="Exceeded redirect limit fetching robots.txt.",
                            )
                        current_url = urljoin(target.normalized_url, location.strip())
                        continue

                    if response.status_code == 404 or response.status_code == 410:
                        return RobotsReport(
                            robots_url=target.normalized_url,
                            exists=False,
                            reachable=True,
                            status_code=response.status_code,
                        )

                    if response.status_code >= 400:
                        return RobotsReport(
                            robots_url=target.normalized_url,
                            exists=False,
                            reachable=False,
                            status_code=response.status_code,
                            error=f"robots.txt returned HTTP {response.status_code}.",
                        )

                    buffer = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(buffer) + len(chunk) > MAX_ROBOTS_BYTES:
                            break
                        buffer.extend(chunk)

                    text = bytes(buffer).decode(response.encoding or "utf-8", errors="replace")
                    parsed_report = parse_robots_txt(text, target.normalized_url)
                    return RobotsReport(
                        robots_url=target.normalized_url,
                        exists=True,
                        reachable=True,
                        status_code=response.status_code,
                        sitemap_urls=parsed_report.sitemap_urls,
                        crawl_delay_seconds=parsed_report.crawl_delay_seconds,
                        rules=parsed_report.rules,
                    )
    except (SecurityError, httpx.HTTPError) as exc:
        return RobotsReport(
            robots_url=origin_robots,
            exists=False,
            reachable=False,
            status_code=None,
            error=str(exc),
        )

    return RobotsReport(
        robots_url=origin_robots,
        exists=False,
        reachable=False,
        status_code=None,
        error="Failed to fetch robots.txt.",
    )
