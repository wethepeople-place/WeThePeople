import os

from connectors.senate_lda import lda_request_headers


def test_lda_headers_are_anonymous_without_key(monkeypatch):
    monkeypatch.delenv("LDA_API_KEY", raising=False)

    assert lda_request_headers() == {"Accept": "application/json"}


def test_lda_headers_use_token_without_exposing_raw_key(monkeypatch):
    monkeypatch.setenv("LDA_API_KEY", "  test-key-value  ")

    assert lda_request_headers() == {
        "Accept": "application/json",
        "Authorization": "Token test-key-value",
    }
