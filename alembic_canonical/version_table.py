"""PostgreSQL Alembic implementation for long canonical revision IDs."""

from alembic.ddl.postgresql import PostgresqlImpl
from sqlalchemy import String


class CanonicalPostgresqlImpl(PostgresqlImpl):
    """Keep canonical revision names intact on PostgreSQL.

    Alembic's default version table uses ``VARCHAR(32)``. Several established
    canonical revision IDs are longer than that, and SQLite does not enforce
    the declared limit. Registering this PostgreSQL implementation makes both
    online migrations and offline SQL use a safely sized version column.
    """

    __dialect__ = "postgresql"

    def version_table_impl(
        self,
        *,
        version_table: str,
        version_table_schema: str | None,
        version_table_pk: bool,
        **kw,
    ):
        table = super().version_table_impl(
            version_table=version_table,
            version_table_schema=version_table_schema,
            version_table_pk=version_table_pk,
            **kw,
        )
        table.c.version_num.type = String(255)
        return table

