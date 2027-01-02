"""Security and session tests for Google/GitHub social sign-in."""

from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse

import pytest

from models.auth_models import OAuthIdentity, User


def _configure_google(monkeypatch):
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_ID", "google-client-id")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "google-client-secret")


def _state_from_start(client, monkeypatch, next_path="/account"):
    _configure_google(monkeypatch)
    response = client.get(
        "/auth/oauth/google/start",
        params={"next": next_path},
        follow_redirects=False,
    )
    assert response.status_code == 302
    location = response.headers["location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth?")
    state = parse_qs(urlparse(location).query)["state"][0]
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    assert cookie["wtp_oauth_state"]["httponly"]
    return state


def test_oauth_start_uses_state_cookie_and_safe_next(client, monkeypatch):
    state = _state_from_start(client, monkeypatch, "//attacker.example/phish")
    from services.jwt_auth import verify_token

    payload = verify_token(state)
    assert payload["purpose"] == "oauth_state"
    assert payload["provider"] == "google"
    assert payload["next"] == "/account"


@pytest.mark.parametrize("browser", [False, True])
def test_google_callback_links_verified_identity_and_exchanges_session(
    client, db_session, monkeypatch, browser,
):
    state = _state_from_start(client, monkeypatch, "/saved")
    monkeypatch.setattr(
        "routers.auth._provider_identity",
        lambda *args, **kwargs: {
            "subject": "google-subject-123",
            "email": "oauth-user@example.com",
            "display_name": "OAuth User",
        },
    )

    callback = client.get(
        "/auth/oauth/google/callback",
        params={"code": "provider-code", "state": state},
        headers={"Cookie": f"wtp_oauth_state={state}"},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"].startswith(
        "https://wethepeople.place/login?oauth=complete&provider=google&next=%2Fsaved"
    )
    callback_cookies = SimpleCookie()
    callback_cookies.load(callback.headers.get_list("set-cookie")[-1])
    exchange = callback_cookies["wtp_oauth_exchange"].value

    headers = {"Cookie": f"wtp_oauth_exchange={exchange}"}
    if browser:
        headers["X-WTP-Browser-Session"] = "1"
    exchanged = client.post("/auth/oauth/exchange", headers=headers)
    assert exchanged.status_code == 200
    assert exchanged.json()["access_token"]
    if browser:
        assert "refresh_token" not in exchanged.json()
        assert "__Host-wtp-refresh" in exchanged.cookies
    else:
        assert exchanged.json()["refresh_token"]
    assert "wtp_session=" in exchanged.headers.get("set-cookie", "")

    user = db_session.query(User).filter(User.email == "oauth-user@example.com").one()
    assert user.email_verified_at is not None
    identity = db_session.query(OAuthIdentity).filter_by(
        provider="google", provider_subject="google-subject-123"
    ).one()
    assert identity.user_id == user.id


def test_oauth_callback_rejects_state_mismatch(client, monkeypatch):
    state = _state_from_start(client, monkeypatch)
    response = client.get(
        "/auth/oauth/google/callback",
        params={"code": "provider-code", "state": state},
        headers={"Cookie": "wtp_oauth_state=wrong-state"},
        follow_redirects=False,
    )
    assert response.status_code == 400

