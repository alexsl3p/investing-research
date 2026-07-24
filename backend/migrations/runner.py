"""Tiny versioned migration runner.

Migrations are Python modules named NNNN_name.py in this package, each exposing
`upgrade(engine)`. Applied versions are recorded in `schema_migrations`.
Run: `python -m migrations.runner`
"""
import importlib
import pkgutil
from pathlib import Path

from sqlalchemy import text

MIGRATIONS_DIR = Path(__file__).parent


def _ensure_table(engine):
    with engine.begin() as conn:
        conn.execute(text(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version VARCHAR(16) PRIMARY KEY, applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)"))


def applied_versions(engine) -> set[str]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
    return {r[0] for r in rows}


def discover() -> list[str]:
    names = [m.name for m in pkgutil.iter_modules([str(MIGRATIONS_DIR)])
             if m.name[:4].isdigit()]
    return sorted(names)


def run(engine) -> list[str]:
    _ensure_table(engine)
    done = applied_versions(engine)
    ran = []
    for name in discover():
        version = name.split("_")[0]
        if version in done:
            continue
        mod = importlib.import_module(f"migrations.{name}")
        mod.upgrade(engine)
        with engine.begin() as conn:
            conn.execute(text("INSERT INTO schema_migrations (version) VALUES (:v)"), {"v": version})
        ran.append(name)
    return ran


if __name__ == "__main__":
    from app.db import engine
    ran = run(engine)
    print(f"Applied migrations: {ran or 'none (up to date)'}")
