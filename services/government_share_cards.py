"""Snapshot-based PoliticsGram cards for records without an editorial override."""

from datetime import date
import math
from typing import Any


def _text(value: Any, default: str = "") -> str:
    return " ".join(str(value or "").split()) or default


def _count(value: Any) -> str:
    return f"{value:,}" if type(value) is int and value >= 0 else "—"


def _status(value: Any) -> str:
    return _text(value, "—").replace("_", " ").capitalize()


def _percent(value: Any) -> str | None:
    if type(value) in (float, int) and 0 <= value <= 1:
        return f"{value * 100:.2f}".rstrip("0").rstrip(".") + "%"
    return None


def _price_pair(options: list[dict], field: str) -> list[str]:
    prices = [item.get(field) for item in options]
    if (len(prices) == 2 and all(_percent(p) for p in prices)
            and math.isclose(sum(prices), 1, abs_tol=0.0001)):
        return [_percent(p) for p in prices]
    return []


def snapshot_card(p: dict[str, Any]) -> dict[str, str]:
    """Use only the published snapshot. Missing fields never become zeroes."""
    kind = p.get("event_type", "")
    label = _text(p.get("label"), _status(kind))
    title = _text(p.get("headline"), label)
    if title == p.get("id"):
        title = label
    summary = _text(p.get("summary"), "See the source for the full record.")
    source = _text(p.get("source_label"), "Public record")
    try:
        day = date.fromisoformat(str(p.get("occurred_at"))[:10])
        period = f"{day:%b} {day.day}, {day.year}"
    except ValueError:
        period = ""
    person = p.get("person")
    name = _text(person.get("display_name")) if isinstance(person, dict) else ""
    entity = _text(p.get("accountability_entity_name") or p.get("influence_entity_name"))

    def card(issue, first, first_label, second, second_label, heading, detail, footer,
             *, headline=title, agency=source, filing=""):
        return dict(issue=issue, title=headline, period=period, amount=_text(first, "—"),
                    first_label=first_label, second=_text(second, "—"), second_label=second_label,
                    heading=heading, detail=detail, agency=agency, filing=filing, footer=footer,
                    layout="snapshot")

    if kind.startswith("petition_"):
        heading = {"petition_milestone": "Signature milestone", "petition_updated": "Organizer update"}.get(
            kind, "What the petition asks for")
        return card("Community petition", _count(p.get("petition_signature_count")), "Signatures at this update",
                    _count(p.get("petition_signature_goal")), "Signature goal", heading, summary,
                    "Read the petition", agency="Community petition", filing=_text(p.get("petition_target_name")))

    if kind.startswith("promise_"):
        status = _status(p.get("promise_status"))
        pledge = _text(p.get("promise_title"), summary)
        if kind == "promise_created":
            items = [i for i in p.get("promise_items") or [] if isinstance(i, dict)]
            count = p.get("promise_count")
            detail = _text(items[0].get("title")) if items else ""
            return card("Promise tracker", _count(count), "Pledges added", name, "Representative",
                        "One of the pledges" if detail else "About the pledges", detail or summary,
                        "See the pledge list")
        if kind == "promise_evidence_added":
            return card("Promise tracker", name, "Representative", status, "Pledge rating at this update",
                        "Evidence added", _text(p.get("promise_evidence_title"), summary),
                        "See the latest evidence", headline=pledge)
        return card("Promise tracker", _status(p.get("promise_previous_status")), "Previous rating",
                    status, "Updated rating", "What was promised?", pledge, "Track the pledge",
                    headline=f"{name} · Pledge rating changed" if name else title)

    if kind.startswith("forecast_"):
        question = _text(p.get("forecast_question"), title)
        provider = _text(p.get("forecast_provider"), source)
        if provider.lower() == "polymarket":
            provider = "Polymarket"
        if kind == "forecast_resolved":
            void = p.get("forecast_status") == "void"
            return card("Forecast result", "Voided" if void else "Resolved", "Market status",
                        "No result" if void else p.get("forecast_resolved_option"), "Outcome",
                        "How it was decided", _text(p.get("forecast_resolution_reason"), summary),
                        "Review the result", headline=question, agency=provider)
        options = [o for o in p.get("forecast_options") or [] if isinstance(o, dict)]
        if kind == "forecast_movement":
            before = _price_pair(options, "probability_before")
            after = _price_pair(options, "probability_after")
            if before and after:
                index = next((i for i, o in enumerate(options) if _text(o.get("label")).lower() == "yes"), 0)
                option = _text(options[index].get("label"), "Option 1" if index == 0 else "Option 2")
                return card("Forecast change", before[index], f"{option} · Earlier price",
                            after[index], f"{option} · Later price", "What changed?",
                            "These are two snapshots of the same market. The prices reflect trading activity, not a poll.",
                            "Explore the forecast", headline=question, agency=provider)
        else:
            pair = _price_pair(options, "probability")
            if pair:
                return card("Market forecast", pair[0], _text(options[0].get("label"), "Option 1"),
                            pair[1], _text(options[1].get("label"), "Option 2"), "What the prices mean",
                            "These prices reflect market estimates at the time of this update. They do not measure public opinion.",
                            "Explore the forecast", headline=question, agency=provider)
        return card("Forecast", _status(p.get("forecast_status") or kind), "Update",
                    _count(len(options)) if options else "—", "Options", "About this forecast",
                    summary, "Explore the forecast", headline=question, agency=provider)

    if kind == "consumer_complaint_spike":
        # The importer limits its sample. Do not imply a population trend.
        company = title.removeprefix("Complaints about ").partition(" rose for ")[0]
        if not title.startswith("Complaints about "):
            company = entity
        product = p.get("product") or title.partition(" rose for ")[2]
        count = _count(p.get("current_count"))
        return card("Consumer complaints", count if count != "—" else "7 days",
                    "Complaints in the sample" if count != "—" else "Sample period",
                    product, "Product", "What the count means",
                    "This seven-day sample contains consumer reports. The reports do not establish wrongdoing or a trend.",
                    "Review the complaints", headline=f"Consumer complaints about {company}" if company else "Consumer complaint snapshot",
                    agency="CFPB Consumer Complaint Database")

    if kind == "sanctions_match":
        record = _text(p.get("sanction_record_name"), entity)
        return card("Sanctions screening", p.get("sanction_authority"), "List authority",
                    p.get("sanction_status"), "Screening result", "What needs verification?",
                    "Compare the identifiers in the official record. A matching name alone cannot confirm identity.",
                    "Review the source", headline=f"Sanctions list entry · {record}" if record else "Sanctions screening update")
    if kind == "regulatory_comment":
        record = next((r for r in p.get("influence_records") or [] if isinstance(r, dict)), {})
        return card("Public comment", p.get("influence_agency") or record.get("agency"), "Agency",
                    record.get("docket_id") or record.get("document_id"), "Docket or document",
                    "What was open for comment?", _text(record.get("title"), summary), "Read the comment",
                    headline=f"{entity} submitted a public comment" if entity else title)
    if kind in {"closed_influence_loop", "anomaly_detected"}:
        loop = kind == "closed_influence_loop"
        return card("Linked records" if loop else "Pattern review", entity or name, "Subject",
                    _count(p.get("influence_record_count")), "Records reviewed", "How to read this",
                    "These records link lobbying, donations and committee activity. A link alone does not establish wrongdoing."
                    if loop else "This automated flag identifies a pattern for review. It does not establish wrongdoing.",
                    "Explore the records", headline=f"Public records linked to {entity}" if loop and entity else title)
    if kind == "political_donation":
        amount = p.get("money_amount")
        value = f"${amount:,.2f}" if type(amount) in (int, float) and math.isfinite(amount) else "—"
        return card("Campaign finance", value, "Reported amount", p.get("money_recipient_name"),
                    "Recipient", "What the filing shows", summary, "Read the filing")
    if kind == "member_vote":
        return card("Member vote", p.get("vote_position"), "Recorded vote", p.get("bill_display") or p.get("vote_chamber"),
                    "Bill or chamber", "What came to a vote", _text(p.get("vote_question"), summary), "Explore the vote")
    if kind == "bill_vetoed":
        return card("Presidential veto", p.get("bill_display"), "Bill", "Vetoed", "Action on this date",
                    "What happened?", summary, "Read the bill", headline=_text(p.get("bill_title"), title))

    # Sparse historical rows may lack fields required by a specialized layout.
    return card(label, p.get("bill_display") or entity or name or label, "Subject",
                p.get("influence_agency") or source, "Record source", "What happened?",
                summary, "Explore the record")
