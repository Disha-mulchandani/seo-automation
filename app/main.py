"""FastAPI application entry point and HTTP routes."""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.analyzer import analyze_html
from app.fetcher import FetchError, URLValidationError, fetch_webpage
from app.schemas import AuditRequest, AuditResponse

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="SEO Automation & Website Audit Tool",
    description="Simple on-page SEO audit tool built with FastAPI, httpx, and BeautifulSoup.",
    version="1.0.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
async def serve_dashboard() -> FileResponse:
    """Serve the single-page web dashboard."""
    return FileResponse(STATIC_DIR / "index.html")


@app.post("/api/audit", response_model=AuditResponse)
async def audit_website(payload: AuditRequest) -> AuditResponse:
    """Validate and safely fetch a URL, then return its SEO audit results."""
    try:
        fetch_result = await fetch_webpage(payload.url)
    except URLValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return analyze_html(
        html=fetch_result.html,
        requested_url=fetch_result.requested_url,
        final_url=fetch_result.final_url,
        status_code=fetch_result.status_code,
    )
