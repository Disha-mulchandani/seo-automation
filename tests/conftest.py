"""Shared pytest configuration protecting production database files."""

from __future__ import annotations

import pytest

import app.config


@pytest.fixture(scope="session", autouse=True)
def isolate_test_database(tmp_path_factory: pytest.TempPathFactory):
    """Redirect app.config.DATABASE_URL to a temporary SQLite file for all tests."""
    test_db_path = tmp_path_factory.mktemp("seo_test_db") / "test_seo_audits.db"
    original_url = app.config.DATABASE_URL
    app.config.DATABASE_URL = f"sqlite:///{test_db_path.as_posix()}"
    try:
        yield
    finally:
        app.config.DATABASE_URL = original_url
