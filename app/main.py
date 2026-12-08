"""FastAPI application entry point, CORS, request limits, DB lifespan, and static UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import router as api_router
from app.config import (
    ALLOWED_ORIGINS,
    APP_DESCRIPTION,
    APP_TITLE,
    APP_VERSION,
    MAX_REQUEST_BODY_BYTES,
    STATIC_DIR,
)
from app.db.database import dispose_engines, init_db
from app.schemas import ErrorResponse

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema on startup and dispose engines cleanly on shutdown."""
    init_db()
    try:
        yield
    finally:
        dispose_engines()


app = FastAPI(
    title=APP_TITLE,
    description=APP_DESCRIPTION,
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.middleware("http")
async def enforce_request_size_limit(request: Request, call_next):
    """Reject oversized JSON request bodies before parsing."""
    if request.method in {"POST", "PUT", "PATCH"}:
        content_length = request.headers.get("content-length")
        if content_length and content_length.strip().isdigit():
            if int(content_length.strip()) > MAX_REQUEST_BODY_BYTES:
                err = ErrorResponse(
                    detail=f"Request body exceeds {MAX_REQUEST_BODY_BYTES} byte limit.",
                    error_code="REQUEST_TOO_LARGE",
                )
                return JSONResponse(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    content=err.model_dump(),
                )
    return await call_next(request)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    """Return consistent JSON errors for HTTPException without leaking internals."""
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    payload = ErrorResponse(detail=detail, error_code=f"HTTP_{exc.status_code}")
    return JSONResponse(
        status_code=exc.status_code,
        content=payload.model_dump(),
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, _exc: Exception) -> JSONResponse:
    """Catch unexpected server exceptions and return a sanitized 500 response."""
    logger.exception("Unhandled server exception")
    payload = ErrorResponse(
        detail="An unexpected internal error occurred.",
        error_code="INTERNAL_SERVER_ERROR",
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content=payload.model_dump(),
    )


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(api_router)


@app.get("/", include_in_schema=False)
async def serve_dashboard() -> FileResponse:
    """Serve the single-page web dashboard."""
    return FileResponse(STATIC_DIR / "index.html")
