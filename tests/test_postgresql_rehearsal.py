"""Disposable PostgreSQL compatibility gate for the canonical application schema."""

import os
from uuid import uuid4

import pytest
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text


REHEARSAL_ENABLED = os.getenv("WTP_POSTGRES_REHEARSAL") == "1"
pytestmark = pytest.mark.skipif(
    not REHEARSAL_ENABLED,
    reason="requires the isolated PostgreSQL rehearsal service",
)


def _assert_isolated_rehearsal_url() -> str:
    canonical_url = os.environ["WTP_CANONICAL_DB_URL"]
    runtime_url = os.environ["WTP_DB_URL"]
    assert canonical_url == runtime_url
    assert canonical_url.startswith(("postgresql://", "postgresql+psycopg://"))
    assert canonical_url.rsplit("/", 1)[-1] == "wtp_rehearsal"
    return canonical_url


def test_canonical_revision_and_tables_match_postgresql():
    _assert_isolated_rehearsal_url()

    from models.database import Base, engine

    config = Config("alembic-canonical.ini")
    scripts = ScriptDirectory.from_config(config)
    with engine.connect() as connection:
        current_heads = set(
            MigrationContext.configure(
                connection,
                opts={"version_table": "alembic_version_canonical"},
            ).get_current_heads()
        )
        version_length = connection.execute(
            text(
                "SELECT character_maximum_length FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND table_name = 'alembic_version_canonical' "
                "AND column_name = 'version_num'"
            )
        ).scalar_one()

    assert current_heads == set(scripts.get_heads())
    assert version_length == 255

    inspector = inspect(engine)
    actual_tables = set(inspector.get_table_names())
    assert set(Base.metadata.tables) <= actual_tables
    assert "alembic_version_canonical" in actual_tables
    assert "alembic_version" not in actual_tables


def test_postgresql_constraints_are_validated_and_owned_by_rehearsal_user():
    _assert_isolated_rehearsal_url()

    from models.database import engine

    with engine.connect() as connection:
        invalid_foreign_keys = connection.execute(
            text(
                "SELECT conname FROM pg_constraint "
                "WHERE contype = 'f' AND NOT convalidated"
            )
        ).scalars().all()
        unexpected_owners = connection.execute(
            text(
                "SELECT tablename, tableowner FROM pg_tables "
                "WHERE schemaname = 'public' AND tableowner <> current_user"
            )
        ).all()

    assert invalid_foreign_keys == []
    assert unexpected_owners == []


def test_runtime_health_and_rolled_back_write_use_postgresql():
    _assert_isolated_rehearsal_url()

    from models.database import SessionLocal
    from routers.common import health_check

    marker = f"postgres-rehearsal-{uuid4()}"
    session = SessionLocal()
    try:
        assert session.bind.dialect.name == "postgresql"
        health = health_check(session)
        assert health["status"] == "ok"
        assert health["database"] == {"connected": True}

        session.execute(
            text(
                "INSERT INTO pipeline_runs (run_id, status) "
                "VALUES (:run_id, 'running')"
            ),
            {"run_id": marker},
        )
        assert session.execute(
            text("SELECT COUNT(*) FROM pipeline_runs WHERE run_id = :run_id"),
            {"run_id": marker},
        ).scalar_one() == 1
        session.rollback()
        assert session.execute(
            text("SELECT COUNT(*) FROM pipeline_runs WHERE run_id = :run_id"),
            {"run_id": marker},
        ).scalar_one() == 0
    finally:
        session.close()

