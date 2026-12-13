from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from jobs.migrate_community_agenda_topics import upgrade as install_community_agenda_topics
from models.database import Base, Bill
from models.issue_models import Issue
from routers.issues import _available_topics, get_issue
from services.community_agenda import ADDITIONAL_AGENDA_TOPICS, POSTING_TOPICS
from services.issue_connections import matched_bills_query


def test_community_agendas_and_uncategorized_posting_topic_are_available():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        session.add_all([
            *[
                Issue(
                    slug=topic["slug"],
                    title=topic["title"],
                    summary=topic["summary"],
                )
                for topic in POSTING_TOPICS
            ],
            Bill(
                bill_id="hr420-119",
                congress=119,
                bill_type="hr",
                bill_number=420,
                title="Cannabis Reform Act",
                policy_area="Crime and Law Enforcement",
            ),
            Bill(
                bill_id="hr421-119",
                congress=119,
                bill_type="hr",
                bill_number=421,
                title="Police Body Camera Accountability Act",
                policy_area="Crime and Law Enforcement",
            ),
            Bill(
                bill_id="hr422-119",
                congress=119,
                bill_type="hr",
                bill_number=422,
                title="Artificial Intelligence Safety and Testing Act",
                policy_area="Science, Technology, Communications",
            ),
            Bill(
                bill_id="hr423-119",
                congress=119,
                bill_type="hr",
                bill_number=423,
                title="War Powers and Armed Conflict Oversight Act",
                policy_area="International Affairs",
            ),
        ])
        session.commit()

        assert [item["slug"] for item in _available_topics(session, ADDITIONAL_AGENDA_TOPICS)] == [
            "police-conduct",
            "ai-safety",
            "hemp-cannabis",
            "wars",
        ]
        assert [item["slug"] for item in _available_topics(session, POSTING_TOPICS)] == [
            "police-conduct",
            "ai-safety",
            "hemp-cannabis",
            "wars",
            "uncategorized",
        ]
        assert get_issue("hemp-cannabis", session)["title"] == "Hemp & Cannabis"
        assert get_issue("police-conduct", session)["title"] == "Police Conduct"
        assert get_issue("ai-safety", session)["title"] == "AI Safety"
        assert get_issue("wars", session)["title"] == "Wars"
        assert [bill.bill_id for bill in matched_bills_query(session, "hemp-cannabis").all()] == [
            "hr420-119"
        ]
        assert [bill.bill_id for bill in matched_bills_query(session, "police-conduct").all()] == [
            "hr421-119"
        ]
        assert [bill.bill_id for bill in matched_bills_query(session, "ai-safety").all()] == [
            "hr422-119"
        ]
        assert [bill.bill_id for bill in matched_bills_query(session, "wars").all()] == [
            "hr423-119"
        ]


def test_production_migration_installs_topics_idempotently():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)

    with engine.begin() as connection:
        first_inserted, _ = install_community_agenda_topics(connection)
        second_inserted, _ = install_community_agenda_topics(connection)

    assert first_inserted == 5
    assert second_inserted == 0

    with Session() as session:
        topics = {
            issue.slug: issue.title
            for issue in session.query(Issue)
            .filter(Issue.slug.in_([topic["slug"] for topic in POSTING_TOPICS]))
            .all()
        }

    assert topics == {
        "hemp-cannabis": "Hemp & Cannabis",
        "police-conduct": "Police Conduct",
        "ai-safety": "AI Safety",
        "wars": "Wars",
        "uncategorized": "New / Uncategorized",
    }
