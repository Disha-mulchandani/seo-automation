"""End-to-end full-stack integration tests connecting frontend assets, API, SEO engine, and DB."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.db.database import dispose_engines, get_db, get_engine, get_session_factory, init_db
from app.main import app
from app.services.audit_service import AuditService, get_audit_service
from app.services.fetcher import FetchResult


@pytest.fixture()
def integration_client():
    db_url = "sqlite:///:memory:"
    engine = get_engine(db_url)
    init_db(engine)
    factory = get_session_factory(db_url)

    def _override_get_db():
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
    dispose_engines()


def test_frontend_assets_are_served(integration_client: TestClient):
    index_res = integration_client.get("/")
    assert index_res.status_code == 200
    assert "/static/css/style.css" in index_res.text
    assert "/static/js/app.js" in index_res.text

    css_res = integration_client.get("/static/css/style.css")
    assert css_res.status_code == 200

    js_res = integration_client.get("/static/js/app.js")
    assert js_res.status_code == 200
    assert "/api/audit/detailed" in js_res.text


def test_full_audit_persist_history_and_reload_parity(integration_client: TestClient):
    fixture_html = """<!doctype html>
    <html lang="en">
      <head>
        <title>Integration Verification Page for SEO Audit Tool</title>
        <meta name="description" content="Complete integration test description with enough detail to exceed seventy characters cleanly.">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <link rel="canonical" href="https://example.com/guide">
      </head>
      <body>
        <h1>Integration Guide</h1>
        <h2>Step One</h2>
        <h2>Step Two</h2>
        <p>First visible paragraph of real page content.</p>
        <p>Second visible paragraph of real page content.</p>
        <img src="/hero.png" alt="Hero graphic">
        <img src="/broken.png">
        <a href="/docs">Docs</a>
        <a href="https://www.python.org/">Python</a>
      </body>
    </html>"""

    async def fake_fetch(_url: str) -> FetchResult:
        return FetchResult(
            requested_url="https://example.com/guide",
            final_url="https://example.com/guide",
            status_code=200,
            content_type="text/html; charset=utf-8",
            encoding="utf-8",
            content_length_bytes=len(fixture_html.encode("utf-8")),
            redirect_chain=(),
            html=fixture_html,
        )

    app.dependency_overrides[get_audit_service] = lambda: AuditService(fetcher=fake_fetch)

    run_res = integration_client.post(
        "/api/audit/detailed",
        json={"url": "https://example.com/guide"},
    )
    assert run_res.status_code == 200
    payload = run_res.json()

    assert payload["status"] == "complete"
    assert payload["report"]["checks"]["title"]["value"] == "Integration Verification Page for SEO Audit Tool"
    assert payload["report"]["checks"]["headings"]["metrics"]["h1_count"] == 1
    assert payload["report"]["checks"]["headings"]["metrics"]["h2_count"] == 2
    assert payload["report"]["checks"]["images"]["metrics"]["total_images"] == 2
    assert payload["report"]["checks"]["images"]["metrics"]["images_missing_alt"] == 1
    assert payload["report"]["checks"]["links"]["metrics"]["internal_links"] == 1
    assert payload["report"]["checks"]["links"]["metrics"]["external_links"] == 1

    audit_id = payload["audit_id"]
    history_res = integration_client.get("/api/audits")
    assert history_res.status_code == 200
    assert history_res.json()[0]["id"] == audit_id

    stored_res = integration_client.get(f"/api/audit/{audit_id}")
    assert stored_res.status_code == 200
    stored = stored_res.json()
    assert stored["status"] == "complete"
    assert stored["overall_score"] == payload["scoring"]["overall_score"]
    assert stored["checks"]["images"]["title"] == "Images & Alt Text"
    assert stored["checks"]["images"]["metrics"]["images_missing_alt"] == 1


def test_cors_restricts_untrusted_origins_and_oversized_body_returns_413(
    integration_client: TestClient,
):
    allowed = integration_client.get("/api/health", headers={"Origin": "http://localhost:8000"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:8000"

    blocked = integration_client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert blocked.headers.get("access-control-allow-origin") is None

    oversized = integration_client.post(
        "/api/audit/detailed",
        content=b'{"url": "' + b"a" * 9000 + b'"}',
        headers={"Content-Type": "application/json"},
    )
    assert oversized.status_code == 413
