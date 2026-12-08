"""Integration tests for FastAPI endpoints in app.api.routes and app.main."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx
import pytest

from app.core.security import SSRFProtectionError, URLValidationError
from app.db.database import DatabaseError, dispose_engines, get_db, get_engine, get_session_factory, init_db
from app.main import app
from app.services.audit_service import AuditService, get_audit_service
from app.services.fetcher import FetchResult, FetchTimeoutError, UnsupportedContentTypeError


@pytest.fixture()
def api_client():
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


def test_health_endpoint_returns_ok(api_client: TestClient):
    response = api_client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_post_audit_success_and_retrieval_by_id_and_list(api_client: TestClient):
    sample_html = """<!doctype html>
    <html>
      <head>
        <title>FastAPI SEO Audit Integration Example Title</title>
        <meta name="description" content="A thorough and well-structured meta description exceeding seventy characters for testing.">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <link rel="canonical" href="https://example.com/">
      </head>
      <body>
        <h1>Main Heading</h1>
        <h2>Subheading</h2>
        <p>First visible paragraph.</p>
        <p>Second visible paragraph.</p>
        <a href="/about">About</a>
        <a href="https://docs.python.org/">Docs</a>
      </body>
    </html>"""

    async def fake_fetch(url: str) -> FetchResult:
        return FetchResult(
            requested_url="https://example.com/",
            final_url="https://example.com/",
            status_code=200,
            content_type="text/html; charset=utf-8",
            encoding="utf-8",
            content_length_bytes=len(sample_html.encode("utf-8")),
            redirect_chain=(),
            html=sample_html,
        )

    app.dependency_overrides[get_audit_service] = lambda: AuditService(fetcher=fake_fetch)

    post_res = api_client.post("/api/audit", json={"url": "https://example.com"})
    assert post_res.status_code == 200
    data = post_res.json()
    assert data["status"] == "complete"
    assert data["audit_id"]
    assert data["score"] > 0
    assert "Technical SEO" in data["category_scores"]

    # Retrieve persisted audit by ID
    get_res = api_client.get(f"/api/audit/{data['audit_id']}")
    assert get_res.status_code == 200
    stored = get_res.json()
    assert stored["id"] == data["audit_id"]
    assert stored["final_url"] == "https://example.com/"

    # Retrieve audit history list
    list_res = api_client.get("/api/audits")
    assert list_res.status_code == 200
    items = list_res.json()
    assert len(items) == 1
    assert items[0]["id"] == data["audit_id"]


def test_invalid_url_and_ssrf_return_400(api_client: TestClient):
    async def raise_validation(_url: str) -> FetchResult:
        raise URLValidationError("Only http:// and https:// URLs are supported.")

    app.dependency_overrides[get_audit_service] = lambda: AuditService(fetcher=raise_validation)
    res_invalid = api_client.post("/api/audit", json={"url": "ftp://example.com"})
    assert res_invalid.status_code == 400
    assert "supported" in res_invalid.json()["detail"]

    async def raise_ssrf(_url: str) -> FetchResult:
        raise SSRFProtectionError("Access to local or internal hostnames is prohibited.")

    app.dependency_overrides[get_audit_service] = lambda: AuditService(fetcher=raise_ssrf)
    res_ssrf = api_client.post("/api/audit", json={"url": "http://localhost/"})
    assert res_ssrf.status_code == 400


def test_unavailable_site_and_non_html_return_504_and_422(api_client: TestClient):
    async def raise_timeout(_url: str) -> FetchResult:
        raise FetchTimeoutError("Request timed out.")

    app.dependency_overrides[get_audit_service] = lambda: AuditService(fetcher=raise_timeout)
    res_timeout = api_client.post("/api/audit", json={"url": "https://example.com"})
    assert res_timeout.status_code == 504

    async def raise_mime(_url: str) -> FetchResult:
        raise UnsupportedContentTypeError("Expected HTML.", content_type="application/pdf")

    app.dependency_overrides[get_audit_service] = lambda: AuditService(fetcher=raise_mime)
    res_mime = api_client.post("/api/audit", json={"url": "https://example.com/file.pdf"})
    assert res_mime.status_code == 422


def test_missing_audit_id_returns_404(api_client: TestClient):
    res = api_client.get("/api/audit/missing-id-123")
    assert res.status_code == 404


def test_database_error_does_not_leak_internal_details(api_client: TestClient):
    with patch("app.api.routes.get_audit_by_id", side_effect=DatabaseError("secret sql trace")):
        res = api_client.get("/api/audit/any-id")
    assert res.status_code == 500
    assert "secret sql trace" not in res.text

    with TestClient(app, raise_server_exceptions=False) as raw_client:
        with patch("app.api.routes.get_audit_by_id", side_effect=RuntimeError("internal stack secret")):
            res_unhandled = raw_client.get("/api/audit/any-id")
    assert res_unhandled.status_code == 500
    assert "internal stack secret" not in res_unhandled.text


@pytest.mark.asyncio
async def test_concurrency_limit_returns_429(api_client: TestClient):
    service = AuditService(max_concurrent=1, queue_timeout=0.05)
    app.dependency_overrides[get_audit_service] = lambda: service

    await service._semaphore.acquire()
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as async_client:
            res = await async_client.post("/api/audit", json={"url": "https://example.com"})
            assert res.status_code == 429
    finally:
        service._semaphore.release()
