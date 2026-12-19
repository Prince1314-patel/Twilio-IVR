"""Tests for running the backend on a serverless host (Vercel) with Neon Postgres."""

import logging

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect


# ---------------------------------------------------------------------------
# Database URL normalization (Neon/Vercel hand out postgres:// URLs)
# ---------------------------------------------------------------------------

from app.database.session import normalize_database_url


@pytest.mark.parametrize(
    "raw, expected",
    [
        (
            "postgres://u:p@host.neon.tech/db?sslmode=require",
            "postgresql+psycopg2://u:p@host.neon.tech/db?sslmode=require",
        ),
        (
            "postgresql://u:p@host/db",
            "postgresql+psycopg2://u:p@host/db",
        ),
        (
            "postgresql+psycopg2://u:p@host/db",
            "postgresql+psycopg2://u:p@host/db",
        ),
        ("sqlite:///./local.db", "sqlite:///./local.db"),
    ],
)
def test_normalize_database_url(raw, expected):
    assert normalize_database_url(raw) == expected


def test_normalize_database_url_strips_whitespace():
    assert normalize_database_url("  postgres://u:p@h/db \n") == "postgresql+psycopg2://u:p@h/db"


# ---------------------------------------------------------------------------
# Schema bootstrap on a fresh database
# ---------------------------------------------------------------------------

from app.database.session import ensure_schema


def test_ensure_schema_creates_tables_and_is_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fresh.db'}")

    ensure_schema(engine)
    ensure_schema(engine)  # second call must not fail

    tables = set(inspect(engine).get_table_names())
    assert {"users", "appointments"} <= tables


def test_app_startup_bootstraps_schema(monkeypatch):
    import main

    calls = []
    monkeypatch.setattr(main, "ensure_schema", lambda *a, **k: calls.append(a))

    with TestClient(main.app):
        pass

    assert len(calls) == 1


def test_app_starts_even_if_schema_bootstrap_fails(monkeypatch):
    import main

    def boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(main, "ensure_schema", boom)

    with TestClient(main.app) as client:
        assert client.get("/health").status_code == 200


# ---------------------------------------------------------------------------
# Database health endpoint (used to smoke-test a deploy)
# ---------------------------------------------------------------------------

def test_health_db_ok(monkeypatch, tmp_path):
    import main

    monkeypatch.setattr(main, "ensure_schema", lambda *a, **k: None)
    monkeypatch.setattr(main, "engine", create_engine(f"sqlite:///{tmp_path / 'h.db'}"))

    with TestClient(main.app) as client:
        resp = client.get("/health/db")

    assert resp.status_code == 200
    assert resp.json() == {"database": "ok"}


def test_health_db_unreachable_returns_503_without_leaking_details(monkeypatch):
    import main

    monkeypatch.setattr(main, "ensure_schema", lambda *a, **k: None)
    monkeypatch.setattr(
        main,
        "engine",
        create_engine("postgresql+psycopg2://user:s3cret@127.0.0.1:1/nope", connect_args={"connect_timeout": 1}),
    )

    with TestClient(main.app) as client:
        resp = client.get("/health/db")

    assert resp.status_code == 503
    assert resp.json() == {"database": "unavailable"}
    assert "s3cret" not in resp.text


# ---------------------------------------------------------------------------
# Logging on a read-only serverless filesystem
# ---------------------------------------------------------------------------

def test_serverless_logging_uses_stdout_only(monkeypatch, tmp_path):
    from app.core.logger_config import LoggerConfig, RetentionRotatingFileHandler

    monkeypatch.setenv("VERCEL", "1")
    log_dir = tmp_path / "should-not-exist"

    def all_handlers():
        loggers = [logging.getLogger()] + [
            lg for lg in logging.Logger.manager.loggerDict.values() if isinstance(lg, logging.Logger)
        ]
        return {h for lg in loggers for h in lg.handlers}

    before = all_handlers()  # other tests may already have configured logging
    config = LoggerConfig(log_directory=str(log_dir), environment="production")
    config.setup_logging()
    added = all_handlers() - before

    assert not log_dir.exists()
    assert not any(isinstance(h, RetentionRotatingFileHandler) for h in added)
    # Vercel captures stdout/stderr, so a stream handler must exist even in production.
    assert any(type(h) is logging.StreamHandler for h in logging.getLogger().handlers)
