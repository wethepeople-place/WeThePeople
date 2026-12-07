from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.civic_models import Promise
from models.database import Base, TrackedMember
from routers.civic import get_candidate_promises, list_promise_candidates


def test_candidate_directory_includes_empty_records_and_status_counts(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'promises.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        session.add_all([
            TrackedMember(
                person_id="chris_van_hollen",
                bioguide_id="V000128",
                display_name="Chris Van Hollen",
                chamber="senate",
                state="MD",
                party="D",
                is_active=1,
            ),
            TrackedMember(
                person_id="candidate_without_promises",
                bioguide_id="T000001",
                display_name="Taylor Example",
                chamber="house",
                state="MD",
                party="I",
                is_active=1,
            ),
        ])
        session.add_all([
            Promise(
                person_id="chris_van_hollen",
                person_name="Chris Van Hollen",
                title="Support Maryland agriculture",
                source_url="https://www.vanhollen.senate.gov/about/issues/agriculture",
                status="pending",
            ),
            Promise(
                person_id="chris_van_hollen",
                person_name="Chris Van Hollen",
                title="A completed measurable commitment",
                source_url="https://www.congress.gov/",
                status="fulfilled",
                progress=100,
            ),
            Promise(
                person_id="chris_van_hollen",
                person_name="Chris Van Hollen",
                title="Superseded generic commitment",
                source_url="https://www.congress.gov/",
                status="retired",
                retire_reason="duplicated",
            ),
        ])
        session.commit()

        directory = list_promise_candidates(
            search=None,
            state="MD",
            party=None,
            chamber=None,
            limit=100,
            offset=0,
            db=session,
        )
        assert directory["total"] == 2
        by_id = {item["person_id"]: item for item in directory["items"]}
        assert by_id["chris_van_hollen"]["promise_counts"] == {
            "total": 2,
            "pending": 1,
            "in_progress": 0,
            "partially_fulfilled": 0,
            "fulfilled": 1,
            "broken": 0,
            "retired": 1,
        }
        assert by_id["candidate_without_promises"]["promise_counts"]["total"] == 0

        candidate = get_candidate_promises("chris_van_hollen", db=session)
        assert candidate["candidate"]["bioguide_id"] == "V000128"
        assert {item["title"] for item in candidate["items"]} == {
            "A completed measurable commitment",
            "Support Maryland agriculture",
        }


def test_candidate_directory_filters_by_name_party_and_chamber(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'promise-filters.db'}")
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        session.add_all([
            TrackedMember(person_id="one", bioguide_id="O000001", display_name="One Senator", chamber="senate", state="MD", party="D", is_active=1),
            TrackedMember(person_id="two", bioguide_id="T000002", display_name="Two Representative", chamber="house", state="VA", party="R", is_active=1),
        ])
        session.commit()

        result = list_promise_candidates(search="Senator", state="md", party="d", chamber="senate", limit=100, offset=0, db=session)
        assert result["total"] == 1
        assert result["items"][0]["person_id"] == "one"

