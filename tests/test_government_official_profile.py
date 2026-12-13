import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from routers import lookup


class _CacheQuery:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, *args):
        return self

    def order_by(self, *args):
        return self

    def limit(self, _value):
        return self

    def all(self):
        return self.rows


class _CacheDB:
    def __init__(self, rows):
        self.rows = rows

    def query(self, *_args):
        return _CacheQuery(self.rows)


def _row(*officials):
    now = datetime.now(timezone.utc)
    return SimpleNamespace(
        provider="cicero",
        fetched_at=now,
        expires_at=now + timedelta(days=30),
        payload_json=json.dumps({"officials": list(officials)}),
    )


def test_government_official_profile_reads_privacy_safe_database_record():
    db = _CacheDB([
        _row({
            "id": "cicero:governor",
            "display_name": "Morgan Maryland",
            "title": "Governor",
            "party": "D",
            "contacts": {"office_url": "https://example.gov/governor"},
        }),
    ])

    profile = lookup.government_official_profile("cicero:governor", db)

    assert profile["display_name"] == "Morgan Maryland"
    assert profile["contacts"]["office_url"] == "https://example.gov/governor"
    assert profile["database_record"]["provider"] == "cicero"
    assert profile["database_record"]["fetched_at"]


def test_government_official_profile_returns_404_for_unknown_record():
    with pytest.raises(HTTPException) as exc:
        lookup.government_official_profile("cicero:missing", _CacheDB([]))

    assert exc.value.status_code == 404
