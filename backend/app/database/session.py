"""
Database Session Management
==========================

This module handles the creation and management of database sessions.

Designed to run both as a long-lived server and on serverless hosts (Vercel):
connections are checked before use (Neon suspends idle computes) and the
schema is created on startup so a fresh database works without a migration step.
"""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.core.config import settings


def normalize_database_url(url: str) -> str:
    """Return a SQLAlchemy-ready URL.

    Neon and Vercel hand out ``postgres://`` URLs, which SQLAlchemy 2 rejects;
    map them (and bare ``postgresql://``) to the psycopg2 driver explicitly.
    """
    url = (url or "").strip()
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg2://" + url[len(prefix):]
    return url


def _build_engine(url: str) -> Engine:
    url = normalize_database_url(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping: drop connections Neon closed while its compute was suspended.
    # Small pool: each serverless instance handles one request at a time.
    return create_engine(url, pool_pre_ping=True, pool_size=2, max_overflow=2, pool_recycle=300)


def ensure_schema(bind: Engine) -> None:
    """Create any missing tables. Safe to call on every startup."""
    from app.database.models import Base

    Base.metadata.create_all(bind=bind)


engine = _build_engine(settings.DATABASE_URL)

# Create SessionLocal class
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """
    Dependency to get a database session.

    Yields:
        Session: Database session
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
