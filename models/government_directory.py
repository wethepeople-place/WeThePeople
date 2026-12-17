"""Persistent, privacy-safe cache and spend audit for civic lookups."""

from sqlalchemy import CheckConstraint, Column, DateTime, Integer, String, Text
from sqlalchemy.sql import func

from models.database import Base


class CivicAddressLookupCache(Base):
    __tablename__ = "civic_address_lookup_cache"

    address_hash = Column(String(64), primary_key=True)
    provider = Column(String(40), nullable=False, index=True)
    schema_version = Column(Integer, nullable=False, server_default="1")
    payload_json = Column(Text, nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_accessed_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    hit_count = Column(Integer, nullable=False, server_default="0")


class CivicProviderLookupAudit(Base):
    __tablename__ = "civic_provider_lookup_audit"
    __table_args__ = (
        CheckConstraint(
            "status IN ('attempted','succeeded','failed')",
            name="ck_civic_provider_lookup_audit_status",
        ),
    )

    id = Column(Integer, primary_key=True)
    provider = Column(String(40), nullable=False, index=True)
    address_hash = Column(String(64), nullable=False, index=True)
    status = Column(String(20), nullable=False, index=True)
    result_count = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)
