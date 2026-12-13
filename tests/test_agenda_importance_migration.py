from pathlib import Path

from sqlalchemy import create_engine, inspect

from jobs.migrate_agenda_importance_votes import upgrade
from models.auth_models import User
from models.issue_models import AgendaImportanceVote, Issue


ROOT = Path(__file__).resolve().parents[1]


def test_upgrade_installs_vote_table_once_with_composite_member_topic_key():
    engine = create_engine("sqlite://")
    Issue.__table__.create(engine)
    User.__table__.create(engine)

    with engine.begin() as connection:
        assert upgrade(connection) is True
        assert upgrade(connection) is False

    inspector = inspect(engine)
    assert "agenda_importance_votes" in inspector.get_table_names()
    assert inspector.get_pk_constraint("agenda_importance_votes")["constrained_columns"] == [
        "issue_slug",
        "user_id",
    ]
    assert {index["name"] for index in inspector.get_indexes("agenda_importance_votes")} == {
        "ix_agenda_importance_votes_issue_choice"
    }
    assert AgendaImportanceVote.__table__.name == "agenda_importance_votes"


def test_hetzner_deploy_migrates_and_probes_agenda_before_traffic_switch():
    script = (ROOT / ".github" / "scripts" / "deploy-backend.sh").read_text(
        encoding="utf-8"
    )

    migration = script.index("python -m jobs.migrate_agenda_importance_votes")
    candidate_start = script.index("docker run --detach")
    agenda_probe = script.index('urllib.request.urlopen("http://127.0.0.1:8006/issues"')
    traffic_switch = script.index('write_proxy_target "$candidate_container"')

    assert migration < candidate_start < agenda_probe < traffic_switch
