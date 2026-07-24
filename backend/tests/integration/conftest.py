"""Integration tests run against PostgreSQL + pgvector:
    DATABASE_URL=postgresql+psycopg2://... pytest tests/integration
Skipped entirely when DATABASE_URL is not Postgres."""
import pytest
from sqlalchemy import text

from app.db import engine, is_postgres

pytestmark = pytest.mark.integration


@pytest.fixture(scope="session", autouse=True)
def _pg_only():
    if not is_postgres():
        pytest.skip("integration tests require DATABASE_URL=postgresql://...",
                    allow_module_level=True)
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    yield
