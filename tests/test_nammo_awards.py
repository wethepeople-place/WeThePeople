import json

import pytest

from jobs import refresh_nammo_awards as job


def example():
    uei = "UU8DK5J7DXF9"
    name = job.RECIPIENTS[uei]
    row = {"Recipient UEI": uei, "Recipient Name": name, "Awarding Agency": "DOD",
           "Award ID": "123", "Award Amount": 17, "Start Date": "2026-01-01",
           "generated_internal_id": "CONT_AWD_123"}
    detail = dict(generated_unique_award_id="CONT_AWD_123", piid="123", type="A",
                  total_obligation=17, recipient=dict(recipient_uei=uei, recipient_name=name,
                  parent_recipient_name="NAMMO AS", parent_recipient_uei="E3UWY7DXKP75"))
    return row, detail


@pytest.mark.parametrize("field", ["recipient_uei", "recipient_name", "parent_recipient_name", "parent_recipient_uei"])
def test_reject_changed_recipient_or_parent(field):
    row, detail = example()
    assert job.verify(row, detail)["amount"] == 17
    detail["recipient"][field] = "other"
    with pytest.raises(ValueError):
        job.verify(row, detail)


def test_duplicate_page_and_amount_mismatch(monkeypatch):
    row, detail = example()
    monkeypatch.setattr(job, "request", lambda *a, **kw: (
        dict(results=[row], page_metadata={"hasNext": True}) if kw else detail))
    with pytest.raises(ValueError, match="duplicate"):
        job.refresh(None, "2026-12-29")
    detail["total_obligation"] = 42
    with pytest.raises(ValueError):
        job.verify(row, detail)


def test_incomplete_data_preserves_prior_release(tmp_path):
    baseline = tmp_path / "baseline.json"
    current = tmp_path / "nammo.json"
    base = {"groups": [{"awards": [{"id": "a"}]}]}
    larger = {"groups": [{"awards": [{"id": "a"}, {"id": "b"}]}]}
    baseline.write_text(json.dumps(base))
    job.publish(larger, current, baseline)
    with pytest.raises(ValueError):
        job.publish(base, current, baseline)
    assert json.loads(current.read_text()) == larger


@pytest.mark.parametrize("slug", ["kratos", "parsons"])
def test_recipient_with_multiple_reported_parents(monkeypatch, slug):
    name, parents, recipients, start = job.COHORTS[slug]
    uei = next(iter(recipients))
    row, detail = example()
    row.update({"Recipient UEI": uei, "Recipient Name": recipients[uei]})
    owner = detail["recipient"]
    owner.update(recipient_name=recipients[uei], recipient_uei=uei)
    def get(session, path, **kw):
        if not kw:
            return detail
        assert kw["json"]["filters"]["time_period"][0]["start_date"] == start
        return dict(results=[row], page_metadata={"hasNext": False})
    monkeypatch.setattr(job, "request", get)
    assert not job.refresh(None, "2026-12-29", slug)["groups"][0]["awards"]
    owner.update(parent_recipient_name=name, parent_recipient_uei=next(iter(parents)))
    assert len(job.refresh(None, "2026-12-29", slug)["groups"][0]["awards"]) == 1
    owner["parent_recipient_uei"] = "unknown"
    with pytest.raises(ValueError):
        job.refresh(None, "2026-12-29", slug)
