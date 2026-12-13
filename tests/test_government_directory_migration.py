from sqlalchemy import create_engine, inspect

from jobs.migrate_government_directory import upgrade


def test_government_directory_migration_is_idempotent():
    engine = create_engine("sqlite:///:memory:")

    with engine.begin() as connection:
        assert upgrade(connection) is True
        assert upgrade(connection) is False

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert {
        "civic_address_lookup_cache",
        "civic_provider_lookup_audit",
    } <= tables

    cache_indexes = {item["name"] for item in inspector.get_indexes("civic_address_lookup_cache")}
    audit_indexes = {item["name"] for item in inspector.get_indexes("civic_provider_lookup_audit")}
    assert "ix_civic_address_lookup_cache_expires_at" in cache_indexes
    assert "ix_civic_provider_lookup_audit_created_at" in audit_indexes
    assert "ix_civic_provider_lookup_audit_address_hash" in audit_indexes
