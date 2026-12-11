"""Readable, deterministic bill status and next-step guidance."""

from __future__ import annotations


_STATUS_LABELS = {
    "introduced": "Introduced",
    "in_committee": "In committee",
    "passed_committee": "Advanced by committee",
    "passed_house": "Passed the House",
    "passed_senate": "Passed the Senate",
    "passed_both": "Passed both chambers",
    "president": "Sent to the President",
    "enacted": "Enacted into law",
    "vetoed": "Vetoed by the President",
}

_HOUSE_TYPES = {"hr", "hjres", "hconres", "hres"}
_CONCURRENT_RESOLUTIONS = {"hconres", "sconres"}
_SIMPLE_RESOLUTIONS = {"hres", "sres"}


def bill_lifecycle_context(status_bucket: str | None, bill_type: str | None) -> tuple[str, str]:
    """Return the official stage and the usual next procedural step."""
    status = (status_bucket or "").strip().lower()
    measure_type = (bill_type or "").strip().lower().replace(".", "")
    status_label = _STATUS_LABELS.get(status, "Status pending official update")
    origin = "House" if measure_type in _HOUSE_TYPES else "Senate"

    if status == "introduced":
        return status_label, f"The measure is normally referred to one or more {origin} committees for review before it can receive a floor vote."
    if status == "in_committee":
        return status_label, "The committee may hold hearings, amend the measure, report it to the full chamber, or take no further action."
    if status == "passed_committee":
        return status_label, f"{origin} leadership must decide whether to schedule debate and a floor vote."
    if status == "passed_house":
        if measure_type == "hres":
            return status_label, "This House resolution is complete after House approval; it does not go to the Senate or the President."
        suffix = " Concurrent resolutions do not go to the President." if measure_type == "hconres" else ""
        return status_label, f"The Senate must consider and agree to the measure next.{suffix}"
    if status == "passed_senate":
        if measure_type == "sres":
            return status_label, "This Senate resolution is complete after Senate approval; it does not go to the House or the President."
        suffix = " Concurrent resolutions do not go to the President." if measure_type == "sconres" else ""
        return status_label, f"The House must consider and agree to the measure next.{suffix}"
    if status == "passed_both":
        if measure_type in _CONCURRENT_RESOLUTIONS:
            return status_label, "Both chambers have agreed, so no further legislative approval or presidential signature is required."
        if measure_type in _SIMPLE_RESOLUTIONS:
            return status_label, "The measure is complete and does not require presidential action."
        return status_label, "The enrolled measure is sent to the President, who may sign it, veto it, or allow it to become law without a signature."
    if status == "president":
        return status_label, "The President may sign the measure, veto it, or allow it to become law without a signature."
    if status == "enacted":
        return status_label, "No further legislative approval is required; implementation and congressional oversight come next."
    if status == "vetoed":
        return status_label, "Congress may attempt to override the veto with a two-thirds vote in both chambers."
    return status_label, "The next formal step depends on the latest official action recorded by Congress."
