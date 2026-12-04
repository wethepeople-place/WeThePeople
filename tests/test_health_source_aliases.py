from config.health_sources import client_matches_alias, get_source_aliases, normalize_source_name


def test_johnson_and_johnson_ampersand_normalizes_to_and():
    assert normalize_source_name("Johnson & Johnson Services, Inc.") == "JOHNSON AND JOHNSON SERVICES"


def test_johnson_company_aliases_reject_unrelated_clients():
    aliases = get_source_aliases("johnson-johnson", "lobbying", "Johnson & Johnson")

    assert client_matches_alias("JOHNSON & JOHNSON SERVICES, INC.", aliases)
    assert client_matches_alias("BROWNSTEIN HYATT FARBER SCHRECK LLP OBO JOHNSON & JOHNSON", aliases)
    assert client_matches_alias("JANSSEN PHARMACEUTICALS, INC.", aliases)
    assert not client_matches_alias("JOHNSON MATTHEY, INC.", aliases)
    assert not client_matches_alias("S.C. JOHNSON & SON, INC.", aliases)
    assert not client_matches_alias("JOHNSON CONTROLS INC", aliases)


def test_source_aliases_are_deduplicated():
    aliases = get_source_aliases("johnson-johnson", "fda", "JOHNSON AND JOHNSON")
    normalized = [normalize_source_name(value) for value in aliases]

    assert normalized.count("JOHNSON AND JOHNSON") == 1
    assert "JANSSEN" in normalized
