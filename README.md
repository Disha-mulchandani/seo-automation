# SEO Automation & Website Audit Tool

A modular, security-hardened on-page and technical SEO auditing web application built with **FastAPI**, **httpx**, **BeautifulSoup4**, **SQLAlchemy**, **SQLite**, and a plain **HTML/CSS/JavaScript** dashboard.

---

## 1. Project Overview

The **SEO Automation & Website Audit Tool** accepts a public `http://` or `https://` URL, validates it against Server-Side Request Forgery (SSRF) risks, fetches the live HTML safely, extracts actual on-page and technical SEO signals, evaluates them against a transparent 100-point heuristic rubric, persists completed reports in SQLite, and presents actionable remediation guidance in a responsive web dashboard.

> **Disclaimer:** Scores and recommendations produced by this tool are **project-defined SEO audit heuristics**, not an official Google Search ranking assessment or guarantee of search engine placement.

---

## 2. Problem Statement & Project Objectives

### Problem Statement
Small teams and developers often rely on opaque third-party SEO tools or manual HTML inspection to spot basic technical and on-page issues (missing titles, broken heading hierarchy, missing `alt` attributes, absent viewport/canonical tags, or accidental `noindex` directives). Existing quick scripts frequently lack SSRF protection, mix HTML parsing with HTTP handlers, and do not persist audit history.

### Project Objectives
- Validate and fetch untrusted public URLs safely without exposing local/internal network targets.
- Extract real, verifiable SEO signals directly from retrieved HTML (never fabricated data).
- Score audits deterministically across four weighted categories totaling 100 points, normalizing cleanly for unavailable or non-applicable checks.
- Generate prioritized, context-aware recommendations traceable to actual findings.
- Persist versioned audit reports in SQLite using SQLAlchemy 2.0 ORM.
- Serve a clean, XSS-safe dashboard with audit history, historical comparison, and PDF export.

---

## 3. Technology Stack

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Web Framework & API** | Python 3.13, FastAPI, Pydantic v2, Uvicorn | Async HTTP API, validation schemas, OpenAPI/Swagger docs, static file serving |
| **HTTP Client & Security** | `httpx`, `ipaddress`, `socket`, `ssl` | Async streaming HTML fetch, manual redirect validation, DNS pinning, TLS SNI |
| **HTML & XML Parsing** | `beautifulsoup4`, `xml.etree.ElementTree` | Non-mutating DOM extraction, JSON-LD/Open Graph checks, XML sitemap parsing |
| **Database & ORM** | SQLAlchemy 2.0, SQLite (`WAL` mode) | Engine/session lifecycle, parameterized queries, versioned JSON persistence |
| **PDF Generation** | Pure Python standard library (`app/services/pdf_exporter.py`) | Zero-dependency multi-page PDF 1.4 report export |
| **Frontend** | Plain HTML5, CSS3, Vanilla JavaScript (`ES6+`) | Responsive SaaS dashboard, XSS-safe DOM updates, history & comparison |
| **Testing** | `pytest`, `pytest-asyncio`, `httpx.MockTransport`, `TestClient` | Isolated unit, security, database, API, and integration tests |

---

## 4. System Architecture

The application follows a **modular monolithic architecture** with strict one-way dependencies:

```text
Browser (static/index.html + static/css/style.css + static/js/app.js)
   │
   ▼ HTTP / JSON
FastAPI Entry Point (app/main.py: CORS, request size limits, DB lifespan, static mount)
   │
   ▼
API Routes (app/api/routes.py: input validation, HTTP status mapping, Depends(get_db))
   │
   ├──► AuditService (app/services/audit_service.py: Semaphore concurrency & timeout)
   │       ├──► Security & Fetcher (app/core/security.py, app/services/fetcher.py)
   │       ├──► SEO Engine (app/seo/runner.py -> 13 independent check modules)
   │       ├──► Scoring & Recommendations (app/seo/scoring.py, recommendations.py)
   │       └──► Persistence (app/db/repository.py -> app/db/models.py -> SQLite)
   │
   └──► Auxiliary Services
           ├── robots_service.py & sitemap_service.py
           ├── link_checker.py & crawler.py
           ├── comparison.py
           └── pdf_exporter.py
```

---

## 5. Folder Structure

```text
seo automation/
├── .env.example                 # Sample environment configuration
├── .gitignore                   # Ignores __pycache__, .venv, .env, data/*.db
├── README.md                    # Project & deployment documentation
├── requirements.txt             # Runtime Python dependencies
├── requirements-dev.txt         # Runtime + test dependencies (pytest, pytest-asyncio)
├── app/
│   ├── __init__.py
│   ├── config.py                # Env settings, CORS origins, timeouts, concurrency caps
│   ├── main.py                  # FastAPI app, middleware, exception handlers, lifespan
│   ├── schemas.py               # Pydantic request/response models
│   ├── api/
│   │   ├── __init__.py
│   │   └── routes.py            # /api/audit, /api/audit/{id}, /api/audits, /api/health, etc.
│   ├── core/
│   │   ├── __init__.py
│   │   └── security.py          # URL normalization, SSRF blocklists, DNS pinning
│   ├── db/
│   │   ├── __init__.py
│   │   ├── database.py          # Cached SQLAlchemy engine, session_scope, get_db, init_db
│   │   ├── models.py            # AuditRecord ORM table (seo_audits)
│   │   └── repository.py        # save_audit, get_audit_by_id, list_recent_audits
│   ├── seo/
│   │   ├── __init__.py
│   │   ├── models.py            # CheckResult, SEOAuditReport, SEOThresholds
│   │   ├── utils.py             # Non-mutating DOM & visibility helpers
│   │   ├── title.py             # <title> check
│   │   ├── meta_description.py  # <meta name="description"> check
│   │   ├── headings.py          # H1-H3 extraction & H1-H6 counts
│   │   ├── images.py            # <img> alt vs empty alt="" vs missing alt
│   │   ├── links.py             # Internal & external HTTP(S) link extraction
│   │   ├── canonical.py         # <link rel="canonical"> check
│   │   ├── robots.py            # <meta name="robots"> directives check
│   │   ├── https.py             # Final URL HTTPS scheme check
│   │   ├── viewport.py          # Mobile viewport meta tag check
│   │   ├── content.py           # O(N) visible text extraction & word count
│   │   ├── paragraphs.py        # Visible <p> paragraph counts
│   │   ├── structured_data.py   # JSON-LD, Microdata, RDFa detection
│   │   ├── open_graph.py        # Open Graph (og:*) metadata checks
│   │   ├── scoring.py           # 100-pt configurable rubric & category normalization
│   │   ├── recommendations.py   # Rule-based prioritized remediation guidance
│   │   └── runner.py            # Central orchestrator & AuditResponse adapter
│   └── services/
│       ├── __init__.py
│       ├── audit_service.py     # Semaphore concurrency & execution timeout wrapper
│       ├── fetcher.py           # SSRF-safe async HTML fetcher
│       ├── robots_service.py    # /robots.txt fetcher & policy evaluator
│       ├── sitemap_service.py   # XML sitemap & sitemapindex parser
│       ├── link_checker.py      # Bounded internal link status checker
│       ├── crawler.py           # Bounded multi-page website crawler
│       ├── comparison.py        # Historical audit diff engine
│       └── pdf_exporter.py      # Pure-Python PDF 1.4 generator
├── static/
│   ├── index.html               # Semantic dashboard UI
│   ├── css/style.css            # Responsive accessible styles
│   └── js/app.js                # XSS-safe API client & DOM rendering
└── tests/
    ├── conftest.py              # Session-scoped temporary SQLite DB isolation
    ├── test_security.py         # URL validation & SSRF tests
    ├── test_fetcher.py          # Fetcher, redirects, cookies, MIME, size tests
    ├── test_seo.py              # SEO extraction & edge-case tests
    ├── test_scoring.py          # Rubric, normalization, recommendation tests
    ├── test_db.py               # Persistence, rollback, serialization tests
    ├── test_routes.py           # API endpoints & error-mapping tests
    ├── test_integration.py      # End-to-end static + API + DB parity tests
    ├── test_comparison.py       # Audit comparison tests
    ├── test_robots_service.py   # Robots.txt parsing & SSRF tests
    ├── test_sitemap_service.py  # XML sitemap & sitemapindex tests
    ├── test_link_checker.py     # Bounded internal link status tests
    ├── test_crawler.py          # Bounded crawl & duplicate title tests
    └── test_pdf_exporter.py     # Multi-page PDF structure tests
```

---

## 6. Implemented Features Checklist

- [x] **Safe URL Validation & Fetching:** Scheme allowlist (`http`/`https`), opaque scheme & shorthand IP rejection, embedded credential blocking, async DNS resolution, IP pinning + TLS SNI verification, manual redirect validation (max 5 hops), cookie clearing across hops, `2 MB` streaming cap, strict HTML/XHTML MIME allowlist.
- [x] **13 Independent SEO Extraction Modules:** Title, Meta Description, Headings (`H1`–`H6`), Images (separating missing `alt` from decorative `alt=""`), Internal/External Links, Canonical URL, Robots Meta (absent treated as normal `index, follow`), HTTPS, Mobile Viewport, Visible Word Count (excluding scripts, styles, doctypes, comments, `[hidden]`, `aria-hidden="true"`, `display:none`/`visibility:hidden`), Paragraph Count, Structured Data (JSON-LD/Microdata/RDFa), and Open Graph (`og:*`).
- [x] **Transparent 100-Point Scoring & Recommendations:** Configurable `ScoringRubric` across 4 categories, `CRITICAL`/`WARNING`/`INFO`/`PASSED`/`NOT_CHECKED` severities, proportional normalization for non-applicable/unavailable checks, and rule-based recommendations.
- [x] **SQLite + SQLAlchemy Persistence:** Versioned `AuditRecord` rows (`schema_version = "1.0.0"`), credential scrubbing, UUID keys, parameterized queries, and history listing.
- [x] **Extended Capabilities:** `robots.txt` analysis, XML sitemap analysis, bounded internal link status checking (`<= 25`), bounded multi-page crawling (`<= 10` pages, depth `<= 2`), historical audit comparison, and pure-Python PDF export.
- [x] **Responsive Frontend Dashboard:** Loading/error states, duplicate submission lock, overall + 4 category cards, severity-grouped findings, detailed extracted values, audit history sidebar, comparison banner, and PDF download link.

---

## 7. Installation & Environment Configuration

### Prerequisites
- Python **3.11+** (tested on Python 3.13)
- `pip`

### Installation Steps
```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime dependencies (or requirements-dev.txt to include pytest)
pip install -r requirements-dev.txt
```

### Environment Variables
Copy `.env.example` to `.env` if customizing settings (defaults work out of the box):

| Variable | Default | Description |
| :--- | :--- | :--- |
| `SEO_AUDIT_DATABASE_URL` | `sqlite:///data/seo_audits.db` | SQLAlchemy database URL |
| `SEO_AUDIT_CORS_ORIGINS` | `http://127.0.0.1:8000,http://localhost:8000` | Allowed CORS origins (comma-separated) |
| `MAX_CONCURRENT_AUDITS` | `5` | Max simultaneous live audits |
| `AUDIT_QUEUE_TIMEOUT_SECONDS` | `0.5` | Wait time before returning HTTP `429` |
| `AUDIT_EXECUTION_TIMEOUT_SECONDS` | `25.0` | End-to-end audit timeout (`504` on exceed) |
| `MAX_REQUEST_BODY_BYTES` | `8192` | Max incoming JSON body bytes (`413` on exceed) |

---

## 8. Running the Application

```powershell
uvicorn app.main:app --reload
```

- **Web Dashboard:** `http://127.0.0.1:8000/`
- **Swagger UI (OpenAPI):** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`

---

## 9. API Documentation

| Method & Path | Description | Key Status Codes |
| :--- | :--- | :--- |
| `GET /` | Serves the HTML/CSS/JS dashboard | `200` |
| `GET /api/health` | Verifies API and SQLite connectivity (`SELECT 1`) | `200`, `503` |
| `POST /api/audit` | Runs audit, saves record, returns `AuditResponse` | `200`, `400`, `413`, `422`, `429`, `502`, `504` |
| `POST /api/audit/detailed` | Runs audit, saves record, returns full checks, scoring & recommendations | `200`, `400`, `413`, `422`, `429`, `502`, `504` |
| `GET /api/audit/{audit_id}` | Retrieves a stored audit report by UUID | `200`, `404`, `500` |
| `GET /api/audit/{audit_id}/pdf` | Downloads a stored audit report as `application/pdf` | `200`, `404`, `500` |
| `GET /api/audits?limit=20&offset=0` | Lists recent saved audits newest-first | `200`, `422`, `500` |
| `GET /api/audits/compare?baseline_id=...&target_id=...` | Compares two stored audits (`overall_score_delta`, check diffs) | `200`, `404`, `500` |
| `POST /api/audit/robots-sitemap` | Analyzes `/robots.txt` and discovered XML sitemaps | `200`, `400`, `502` |
| `POST /api/audit/links` | Bounded robots-aware internal link HTTP status check (`max_links`: `1..25`) | `200`, `400`, `422`, `502` |
| `POST /api/crawl` | Bounded multi-page crawl (`max_pages`: `1..10`, `max_depth`: `0..2`) | `200`, `400`, `502` |

**Example Request (`POST /api/audit`):**
```json
{
  "url": "https://example.com"
}
```

---

## 10. Database Design

- **Table:** `seo_audits` (`app/db/models.py`)
- **Columns:** `id` (UUID PK), `schema_version`, `requested_url`, `final_url`, `http_status_code`, `overall_score`, `is_scorable`, `category_scores_json`, `checks_json`, `recommendations_json`, `summary_metrics_json`, `created_at` (UTC).
- **Safety:** Parameterized SQLAlchemy 2.0 queries only; embedded URL credentials are stripped before storage; SQLite runs with `PRAGMA foreign_keys=ON` and `WAL` mode (for file-backed databases).

---

## 11. SEO Scoring Methodology

Total configured rubric weight equals **100 points** (`app/seo/scoring.py`):

| Category | Weight | Included Checks (Max Pts) |
| :--- | :---: | :--- |
| **Technical SEO** | **25** | `https` (8), `viewport` (7), `canonical` (6), `robots_meta` (4) |
| **On-page SEO** | **35** | `title` (10), `meta_description` (10), `headings` (15) |
| **Content** | **20** | `word_count` (8), `paragraphs` (5), `images` (7) |
| **Links** | **20** | `links` (20) |

*(Supplemental checks `structured_data` and `open_graph` report findings without altering the 100-point rubric.)*

- **Normalization:** If a check is `NOT_CHECKED` (e.g., `0` images on a page or unavailable target), it is marked `is_applicable = False` and excluded from that category's denominator so pages are neither penalized with `0` nor given unearned points:
  $$\text{Category Score} = \frac{\sum \text{earned}_{\text{applicable}}}{\sum \text{max}_{\text{applicable}}} \times \text{Category Weight}$$

---

## 12. Security Measures

- **SSRF Protection:** Blocks `localhost`, `.local`, `.internal`, `.localdomain`, `.home.arpa`, RFC 1918 private ranges, loopback, link-local / cloud metadata (`169.254.169.254`), CGNAT (`100.64.0.0/10`), multicast, reserved ranges, IPv4-mapped/6to4/Teredo embedded private IPs, zone IDs (`%eth0`), opaque non-HTTP schemes, and shorthand numeric IPv4 tricks.
- **DNS Rebinding Mitigation:** Resolves all A/AAAA records via `loop.getaddrinfo()`, rejects if *any* returned IP is non-public, pins the TCP connection to the validated IP, and verifies TLS (`verify=True`) using `extensions={"sni_hostname": hostname}` and `Host: host_header`.
- **Transport Hardening:** `follow_redirects=False` (every `Location` hop re-validated), `trust_env=False` (ignores proxy env vars), cookies cleared between hops, `2 MB` streaming cap, and strict CORS allowlist.
- **XSS & Error Safety:** Frontend renders all backend data with `.textContent`; unhandled exceptions return sanitized error payloads without stack traces or SQL details.

---

## 13. Testing Documentation

Run the full suite after installing `requirements-dev.txt`:

```powershell
python -m pytest tests/ -v
```

- **Unit & Security Suites (executable with `pytest`, `httpx`, `pytest-asyncio`):** `test_security.py`, `test_fetcher.py`, `test_scoring.py`, `test_comparison.py`, `test_robots_service.py`, `test_sitemap_service.py`, `test_link_checker.py`, `test_pdf_exporter.py`.
- **Parser, DB, API & Integration Suites (require full `requirements.txt`):** `test_seo.py`, `test_db.py`, `test_routes.py`, `test_integration.py`, `test_crawler.py`.
- **Database Isolation:** [tests/conftest.py](file:///C:/Users/suraj/project/seo%20automation/tests/conftest.py) redirects `DATABASE_URL` to a temporary directory for all test runs so production `data/seo_audits.db` is never modified.

---

## 14. Known Limitations

1. **No JavaScript rendering:** Uses `httpx` + `BeautifulSoup`; client-side SPAs that render content exclusively via JavaScript after load will appear sparse compared to server-rendered HTML.
2. **Heuristic thresholds:** Title, meta description, word count, and paragraph thresholds are configurable defaults—not universal search-engine ranking rules.
3. **DNS pinning trade-off:** Pinning selects one validated public IP per hop rather than automatically failing over across multiple A/AAAA records on socket error.
4. **Single-process concurrency:** `asyncio.Semaphore` and SQLite WAL suit single-instance deployments; multi-worker deployments require an external database (e.g., PostgreSQL) and distributed rate limiting.
5. **PDF layout scope:** The zero-dependency PDF exporter outputs clean structured text reports using built-in Type1 Helvetica fonts (Latin-1 character set; non-Latin scripts fall back to `?`).

---

## 15. Future Enhancements

- Optional headless browser rendering toggle (e.g., Playwright) for JS-heavy SPAs.
- Core Web Vitals / Lighthouse performance integration.
- Scheduled recurring audits with email/webhook alerts on score regressions.
- PostgreSQL + Alembic migrations for multi-user cloud deployments.

---

## 16. Production Deployment Guide

1. **Provision environment:**
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install --no-cache-dir -r requirements.txt
   ```
2. **Configure environment variables:**
   - Set `SEO_AUDIT_CORS_ORIGINS` to your exact HTTPS domain (e.g., `https://seo.yourdomain.com`).
   - Set `SEO_AUDIT_DATABASE_URL` to a persistent writable path (or PostgreSQL URL if scaling beyond SQLite).
3. **Run behind a reverse proxy (Nginx / Caddy) with TLS termination:**
   ```bash
   uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
   ```
   *(Keep `--workers 1` when using SQLite and in-process semaphore limits; place Nginx/Caddy in front for HTTPS, gzip compression, and rate limiting.)*
4. **Verify health check:** Confirm `GET /api/health` returns `200` with `{"status": "ok", "database": "connected"}`.

---

## 17. Internship Demonstration Checklist & Script

1. **Pre-Demo Setup:**
   - Activate `.venv`, ensure `uvicorn app.main:app --reload` is running, and clear or prepare a clean `data/seo_audits.db`.
2. **Step 1 — Health & Swagger UI (`1 min`):**
   - Open `http://127.0.0.1:8000/docs`, run `GET /api/health` $\rightarrow$ show `200 OK` and DB status.
3. **Step 2 — Live Public Audit (`2 min`):**
   - Open `http://127.0.0.1:8000/`, enter `https://example.com`, click **Run SEO Audit**.
   - Highlight loading state, overall score, 4 category cards, `CRITICAL`/`WARNING`/`PASSED` findings, detailed extracted values, and recommendations.
4. **Step 3 — Security Guard Demo (`1 min`):**
   - Submit `http://localhost:8000` and `ftp://example.com` $\rightarrow$ demonstrate immediate rejection without leaking server internals.
5. **Step 4 — Persistence, Comparison & PDF Export (`2 min`):**
   - Reload the browser tab (`F5`) $\rightarrow$ show `?audit=<id>` and **Audit History** reload the persisted report from SQLite.
   - Audit a second URL (e.g., `https://www.python.org`), click **Compare**, and click **Download PDF** to open the generated PDF report.
6. **Step 5 — Automated Tests (`1 min`):**
   - Run `python -m pytest tests/ -v` in terminal to show unit, security, DB, and integration coverage.
