from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.database import Base, Bill
from routers import politics_bills


def _bill(number: int, status: str | None, *, bill_type: str = "hr") -> Bill:
    return Bill(
        bill_id=f"{bill_type}{number}-119",
        congress=119,
        bill_type=bill_type,
        bill_number=number,
        title=f"Pipeline test {number}",
        status_bucket=status,
    )


def test_bill_pipeline_counts_cover_full_result_set(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.add_all([
            _bill(1, "introduced"),
            _bill(2, "in_committee"),
            _bill(3, "passed_committee"),
            _bill(4, "passed_house"),
            _bill(5, "passed_both"),
            _bill(6, "president"),
            _bill(7, "vetoed"),
            _bill(8, "enacted"),
            _bill(9, None),
            _bill(10, "future_status"),
        ])
        db.commit()

    monkeypatch.setattr(politics_bills, "SessionLocal", Session)

    page = politics_bills.list_bills(limit=2, offset=0, status=None, chamber=None, q=None)
    assert page["total"] == 10
    assert len(page["bills"]) == 2
    assert page["pipeline_total"] == 10
    assert page["status_counts"]["president"] == 1
    assert page["status_counts"]["passed_committee"] == 1
    assert page["status_counts"]["unclassified"] == 1

    at_president = politics_bills.list_bills(
        limit=20, offset=0, status="president", chamber=None, q=None,
    )
    assert at_president["total"] == 2
    assert {bill["status_bucket"] for bill in at_president["bills"]} == {"president", "vetoed"}
    assert at_president["pipeline_total"] == 10

    committee = politics_bills.list_bills(
        limit=20, offset=0, status="in_committee", chamber=None, q=None,
    )
    assert committee["total"] == 2
    assert {bill["status_bucket"] for bill in committee["bills"]} == {"in_committee", "passed_committee"}

    unclassified = politics_bills.list_bills(
        limit=20, offset=0, status="unclassified", chamber=None, q=None,
    )
    assert unclassified["total"] == 2
    assert {bill["status_bucket"] for bill in unclassified["bills"]} == {None, "future_status"}


