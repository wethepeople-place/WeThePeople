import json

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from jobs.load_agenda_priorities import AGENDA_FIXTURE_PATH
from models.auth_models import User
from models.database import Base
from models.issue_models import AgendaImportanceVote, Issue
from routers.issues import (
    AgendaImportanceUpdate,
    _ranked_agenda_topics,
    list_issue_agenda,
    update_agenda_importance,
)
from services.community_agenda import ADDITIONAL_AGENDA_TOPICS


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _seed(db):
    users = [
        User(email=f"member{index}@example.com", hashed_password="hash")
        for index in range(1, 4)
    ]
    issues = [
        Issue(slug=topic["slug"], title=topic["title"], summary=topic["summary"])
        for topic in ADDITIONAL_AGENDA_TOPICS
    ]
    db.add_all([*users, *issues])
    db.commit()
    return users


def test_yes_responses_rank_agenda_topics_and_no_responses_remain_visible():
    db = _session()
    first, second, third = _seed(db)

    update_agenda_importance("police-conduct", AgendaImportanceUpdate(choice="yes"), first, db)
    update_agenda_importance("ai-safety", AgendaImportanceUpdate(choice="yes"), first, db)
    update_agenda_importance("ai-safety", AgendaImportanceUpdate(choice="yes"), second, db)
    update_agenda_importance("police-conduct", AgendaImportanceUpdate(choice="no"), third, db)

    ranked = _ranked_agenda_topics(db, viewer=first)

    assert [item["slug"] for item in ranked[:2]] == ["ai-safety", "police-conduct"]
    assert ranked[0]["agenda_number"] == 1
    assert ranked[0]["yes_count"] == 2
    assert ranked[0]["no_count"] == 0
    assert ranked[0]["viewer_choice"] == "yes"
    assert ranked[1]["yes_count"] == 1
    assert ranked[1]["no_count"] == 1
    assert ranked[1]["total_count"] == 2


def test_member_changes_answer_without_creating_a_second_vote():
    db = _session()
    first, *_ = _seed(db)

    update_agenda_importance("police-conduct", AgendaImportanceUpdate(choice="yes"), first, db)
    result = update_agenda_importance(
        "police-conduct",
        AgendaImportanceUpdate(choice="no"),
        first,
        db,
    )

    assert db.query(AgendaImportanceVote).count() == 1
    assert result == {
        "issue_slug": "police-conduct",
        "yes_count": 0,
        "no_count": 1,
        "total_count": 1,
        "viewer_choice": "no",
    }


def test_signed_out_agenda_loads_all_24_native_topics():
    db = _session()
    fixture = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
    topics = [*fixture["items"], *ADDITIONAL_AGENDA_TOPICS]
    db.add_all(
        Issue(slug=topic["slug"], title=topic["title"], summary=topic["summary"])
        for topic in topics
    )
    db.commit()

    result = list_issue_agenda(db=db, viewer=None)

    assert result["total"] == 24
    assert len(result["items"]) == 24
    assert {item["slug"] for item in result["items"]} == {
        topic["slug"] for topic in topics
    }
    assert all(item["viewer_choice"] is None for item in result["items"])


def test_community_agendas_lead_the_zero_vote_starting_order():
    db = _session()
    fixture = json.loads(AGENDA_FIXTURE_PATH.read_text(encoding="utf-8"))
    topics = [*fixture["items"], *ADDITIONAL_AGENDA_TOPICS]
    db.add_all(
        Issue(slug=topic["slug"], title=topic["title"], summary=topic["summary"])
        for topic in topics
    )
    db.commit()

    result = list_issue_agenda(db=db, viewer=None)

    assert [item["slug"] for item in result["items"][:4]] == [
        "police-conduct",
        "ai-safety",
        "hemp-cannabis",
        "wars",
    ]
    assert all(item["yes_count"] == 0 and item["no_count"] == 0 for item in result["items"])


def test_seed_topic_receives_an_importance_response_and_joins_unified_ranking():
    db = _session()
    first, *_ = _seed(db)
    db.add(Issue(slug="immigration", title="Immigration"))
    db.commit()

    result = update_agenda_importance(
        "immigration",
        AgendaImportanceUpdate(choice="yes"),
        first,
        db,
    )
    ranked = _ranked_agenda_topics(db, viewer=first)

    assert result["yes_count"] == 1
    assert ranked[0]["slug"] == "immigration"
    assert ranked[0]["agenda_number"] == 1
    assert ranked[0]["viewer_choice"] == "yes"


def test_unknown_topic_cannot_receive_an_importance_response():
    db = _session()
    first, *_ = _seed(db)

    with pytest.raises(HTTPException) as error:
        update_agenda_importance(
            "not-an-agenda-topic",
            AgendaImportanceUpdate(choice="yes"),
            first,
            db,
        )

    assert error.value.status_code == 404
