import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


MIGRATION_PATH = (
    Path(__file__).parents[1]
    / "alembic_canonical"
    / "versions"
    / "20261128_vote_session_uniqueness.py"
)
OLD_CONSTRAINT = "uq_votes_congress_chamber_roll"
NEW_CONSTRAINT = "uq_votes_congress_chamber_session_roll"


def _load_migration():
    spec = importlib.util.spec_from_file_location(
        "canonical_vote_session_uniqueness",
        MIGRATION_PATH,
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _create_votes_table(engine: sa.Engine, *, old_constraint: bool) -> None:
    metadata = sa.MetaData()
    constraints = []
    if old_constraint:
        constraints.append(
            sa.UniqueConstraint(
                "congress",
                "chamber",
                "roll_number",
                name=OLD_CONSTRAINT,
            )
        )

    sa.Table(
        "votes",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("congress", sa.Integer, nullable=False),
        sa.Column("chamber", sa.String, nullable=False),
        sa.Column("vote_session", sa.Integer),
        sa.Column("roll_number", sa.Integer, nullable=False),
        *constraints,
    )
    metadata.create_all(engine)


def _constraint_names(connection: sa.Connection) -> set[str]:
    return {
        constraint["name"]
        for constraint in sa.inspect(connection).get_unique_constraints("votes")
        if constraint.get("name")
    }


@pytest.mark.parametrize("old_constraint", [False, True])
def test_upgrade_handles_vote_constraint_schema_drift(old_constraint: bool) -> None:
    engine = sa.create_engine("sqlite://")
    _create_votes_table(engine, old_constraint=old_constraint)
    migration = _load_migration()

    with engine.begin() as connection:
        migration.op = Operations(MigrationContext.configure(connection))

        migration.upgrade()
        assert _constraint_names(connection) == {NEW_CONSTRAINT}

        # A safely retried deployment must leave the migrated schema unchanged.
        migration.upgrade()
        assert _constraint_names(connection) == {NEW_CONSTRAINT}
