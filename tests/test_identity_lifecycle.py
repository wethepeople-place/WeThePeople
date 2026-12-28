import json
from datetime import datetime, timedelta, timezone

import pytest

from models.auth_models import User
from models.forecast_models import ForecastMarket, ForecastPrediction
from models.social_models import DiscussionPost, DiscussionReport
from routers.auth import limiter as auth_limiter, pwd_context
from services.jwt_auth import create_access_token, create_password_reset_token, verify_token
from services.rbac import VALID_ROLES


EMAIL = "testuser@example.com"
ORIGINAL_PASSWORD = "securepassword123"
RESET_PASSWORD = "new-secure-password-456"


@pytest.fixture(autouse=True)
def reset_auth_rate_limits():
    """Keep the shared TestClient from leaking login counters between tests."""
    auth_limiter.reset()


@pytest.fixture(scope="module", autouse=True)
def lifecycle_user(db_session):
    user = db_session.query(User).filter_by(email=EMAIL).first()
    if user is None:
        db_session.add(User(
            email=EMAIL,
            hashed_password=pwd_context.hash(ORIGINAL_PASSWORD),
            display_name="Test User",
            role="free",
        ))
        db_session.commit()


def _login(client, password=ORIGINAL_PASSWORD):
    return client.post("/auth/login", json={"email": EMAIL, "password": password})


def test_role_contract_matches_machine_readable_inventory():
    inventory = json.loads(open("config/identity_data_inventory.json", encoding="utf-8").read())
    assert list(VALID_ROLES) == inventory["roles"]


@pytest.mark.parametrize(("app_url", "app_name"), [
    ("https://wethepeople.place", "WeThePeople"),
    ("https://preview.politicsgram.com", "PoliticsGram"),
    ("https://politicsgram.com", "PoliticsGram"),
])
def test_password_reset_email_uses_configured_app(client, monkeypatch, app_url, app_name):
    sent = []
    monkeypatch.setattr("routers.auth.PUBLIC_APP_URL", app_url)
    monkeypatch.setattr("routers.auth.PUBLIC_APP_NAME", app_name)
    monkeypatch.setattr("services.email.send_email", lambda **message: sent.append(message) or True)

    response = client.post("/auth/forgot-password", json={"email": EMAIL})

    assert response.status_code == 200
    assert len(sent) == 1
    assert sent[0]["to"] == [EMAIL]
    assert sent[0]["subject"] == f"Reset your {app_name} password"
    assert f"asked to reset your {app_name}" in sent[0]["html"]
    assert f"— {app_name}</p>" in sent[0]["html"]
    assert f'href="{app_url}/reset-password?token=' in sent[0]["html"]


def test_password_reset_invalidates_all_older_access_and_refresh_tokens(client, db_session):
    login = _login(client)
    assert login.status_code == 200
    old_access = login.json()["access_token"]
    old_refresh = login.json()["refresh_token"]
    user = db_session.query(User).filter_by(email=EMAIL).one()
    assert verify_token(old_access)["session_version"] == user.session_version == 1

    reset_token = create_password_reset_token(user.id, user.email, user.session_version)
    reset = client.post("/auth/reset-password", json={"token": reset_token, "new_password": RESET_PASSWORD})
    assert reset.status_code == 200
    db_session.expire_all()
    assert db_session.get(User, user.id).session_version == 2
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {old_access}"}).status_code == 401
    assert client.post("/auth/refresh", json={"refresh_token": old_refresh}).status_code == 401
    replay = client.post(
        "/auth/reset-password",
        json={"token": reset_token, "new_password": "another-password-789"},
    )
    assert replay.status_code == 401
    assert _login(client, RESET_PASSWORD).status_code == 200


def test_privacy_export_requires_password_and_covers_classified_social_data(client, db_session):
    user = db_session.query(User).filter_by(email=EMAIL).one()
    post = DiscussionPost(author_id=user.id, author_label="Test User", body="A public contribution")
    db_session.add(post)
    db_session.flush()
    db_session.add(DiscussionReport(
        reporter_id=user.id, target_type="post", target_id=post.id,
        reason="other", details="private context",
    ))
    market = ForecastMarket(
        market_type="bill", subject_id="hr999-119", question="Will H.R. 999 become law?",
        options_json=[{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}],
        closes_at=datetime.now(timezone.utc) + timedelta(days=30),
        source_url="https://www.congress.gov/bill/119th-congress/house-bill/999",
    )
    db_session.add(market)
    db_session.flush()
    db_session.add(ForecastPrediction(market_id=market.id, user_id=user.id, option_key="yes"))
    db_session.commit()

    token = create_access_token({
        "sub": user.email, "user_id": user.id, "role": user.role,
        "session_version": user.session_version,
    })
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/auth/privacy/export", json={"password": "wrong-password"}, headers=headers).status_code == 403
    exported = client.post("/auth/privacy/export", json={"password": RESET_PASSWORD}, headers=headers)
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["user"]["email"] == EMAIL
    assert payload["classified_records"]["discussion_posts"][0]["body"] == "A public contribution"
    assert payload["classified_records"]["discussion_reports"][0]["details"] == "private context"
    assert payload["classified_records"]["forecast_predictions"][0]["option_key"] == "yes"
    assert "hashed_password" not in str(payload)
    assert "key_hash" not in str(payload)


def test_browser_refresh_cookie_rotation_and_logout(client):
    from routers.auth import BROWSER_REFRESH_COOKIE

    browser = {"X-WTP-Browser-Session": "1"}
    login = client.post("/auth/login", json={"email": EMAIL, "password": RESET_PASSWORD}, headers=browser)
    assert login.status_code == 200
    assert "refresh_token" not in login.json()
    assert BROWSER_REFRESH_COOKIE in login.cookies

    legacy = _login(client, RESET_PASSWORD).json()["refresh_token"]

    migrated = client.post("/auth/refresh", json={"refresh_token": legacy}, headers=browser)
    assert migrated.status_code == 200
    assert "refresh_token" not in migrated.json()
    first_cookie = migrated.cookies[BROWSER_REFRESH_COOKIE]
    header = next(value for value in migrated.headers.get_list("set-cookie")
                  if value.startswith(f"{BROWSER_REFRESH_COOKIE}="))
    assert {"HttpOnly", "Secure", "SameSite=lax", "Path=/"} <= set(header.split("; ")[1:])
    assert "Domain=" not in header

    cookie = {"Cookie": f"{BROWSER_REFRESH_COOKIE}={first_cookie}"}
    assert client.post("/auth/refresh", json={}, headers=cookie).status_code == 401
    rotated = client.post("/auth/refresh", json={}, headers={**browser, **cookie})
    assert rotated.status_code == 200
    assert "refresh_token" not in rotated.json()
    assert client.post("/auth/refresh", json={}, headers={**browser, **cookie}).status_code == 401

    second_cookie = rotated.cookies[BROWSER_REFRESH_COOKIE]
    rotated_headers = {**browser, "Cookie": f"{BROWSER_REFRESH_COOKIE}={second_cookie}"}
    assert client.post("/auth/logout", headers=rotated_headers).status_code == 204
    assert client.post("/auth/refresh", json={}, headers=rotated_headers).status_code == 401


def test_account_anonymization_is_reauthenticated_bounded_and_invalidates_session(client, db_session):
    user = db_session.query(User).filter_by(email=EMAIL).one()
    user_id = user.id
    token = create_access_token({
        "sub": user.email, "user_id": user.id, "role": user.role,
        "session_version": user.session_version,
    })
    headers = {"Authorization": f"Bearer {token}"}
    rejected = client.post(
        "/auth/privacy/anonymize",
        json={"password": RESET_PASSWORD, "confirmation": "yes"},
        headers=headers,
    )
    assert rejected.status_code == 400

    response = client.post(
        "/auth/privacy/anonymize",
        json={"password": RESET_PASSWORD, "confirmation": "ANONYMIZE MY ACCOUNT"},
        headers=headers,
    )
    assert response.status_code == 200 and response.json()["status"] == "anonymized"
    assert client.get("/auth/me", headers=headers).status_code == 401

    db_session.expire_all()
    anonymized = db_session.get(User, user_id)
    assert anonymized.is_active == 0 and anonymized.session_version == 3
    assert anonymized.email.startswith("deleted-") and anonymized.email.endswith("@anonymized.local")
    assert anonymized.verified_zip is None and anonymized.zip_code is None
    assert anonymized.digest_opt_in == 0 and anonymized.alert_opt_in == 0
    post = db_session.query(DiscussionPost).filter_by(author_id=user_id).one()
    report = db_session.query(DiscussionReport).filter_by(reporter_id=user_id).one()
    assert post.author_label.startswith("Deleted User ")
    assert report.details is None
    assert db_session.query(ForecastPrediction).filter_by(user_id=user_id).count() == 0
