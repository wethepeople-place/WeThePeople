from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.database import Base, Bill
from models.issue_models import Issue
from routers.issues import _available_topics, get_issue
from services.community_agenda import ADDITIONAL_AGENDA_TOPICS, POSTING_TOPICS
from services.issue_connections import matched_bills_query


def test_hemp_inner_agenda_and_uncategorized_posting_topic_are_available():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        session.add_all([
            Issue(
                slug="hemp-cannabis",
                title="Hemp & Cannabis",
                summary="Federal and state hemp and cannabis policy.",
            ),
            Issue(
                slug="uncategorized",
                title="New / Uncategorized",
                summary="A temporary home for new civic agendas.",
            ),
            Bill(
                bill_id="hr420-119",
                congress=119,
                bill_type="hr",
                bill_number=420,
                title="Cannabis Reform Act",
                policy_area="Crime and Law Enforcement",
            ),
        ])
        session.commit()

        assert [item["slug"] for item in _available_topics(session, ADDITIONAL_AGENDA_TOPICS)] == [
            "hemp-cannabis"
        ]
        assert [item["slug"] for item in _available_topics(session, POSTING_TOPICS)] == [
            "hemp-cannabis",
            "uncategorized",
        ]
        assert get_issue("hemp-cannabis", session)["title"] == "Hemp & Cannabis"
        assert [bill.bill_id for bill in matched_bills_query(session, "hemp-cannabis").all()] == [
            "hr420-119"
        ]


