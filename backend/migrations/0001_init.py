"""Initial schema: pgvector extension, all tables, full-text search indexes."""
from sqlalchemy import text

from app.db import Base


def upgrade(engine):
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            # language-agnostic FTS ('simple': no stemming, works for ru/en/et)
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_segments_fts ON segments "
                "USING GIN (to_tsvector('simple', text))"))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_claims_fts ON claims "
                "USING GIN (to_tsvector('simple', text))"))
