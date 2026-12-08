from utils.company_source_identities import (
    get_tech_usaspending_identity,
    is_tech_usaspending_verified_empty,
)


EXPECTED_ENTERPRISE_RECIPIENTS = {
    "amazon": "AMAZON WEB SERVICES, INC.",
    "att": "AT&T CORP.",
    "dell": "DELL FEDERAL SYSTEMS L.P",
    "hp-inc": "HPI FEDERAL LLC",
    "salesforce": "SALESFORCE, INC.",
    "tesla": "TESLA, INC.",
    "verizon": "VERIZON BUSINESS NETWORK SERVICES LLC",
}


def test_audited_enterprise_recipient_identities_are_explicit():
    for company_id, recipient_name in EXPECTED_ENTERPRISE_RECIPIENTS.items():
        identity = get_tech_usaspending_identity(
            company_id,
            fallback_recipient_name="WRONG FALLBACK",
        )
        assert identity is not None
        assert identity.search_text == recipient_name
        assert identity.backfill_start_fiscal_year == 2010
        assert identity.allowed_recipient_patterns


def test_salesforce_completed_zero_result_scan_is_covered():
    assert is_tech_usaspending_verified_empty("salesforce")
    assert not is_tech_usaspending_verified_empty("dell")
