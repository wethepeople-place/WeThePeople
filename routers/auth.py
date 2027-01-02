"""
Authentication & authorization endpoints.

POST /auth/register  — create account (email + password)
POST /auth/login     — get JWT access + refresh tokens
POST /auth/refresh   — exchange refresh token for new access token
GET  /auth/me        — current user info
POST /auth/api-keys  — create a scoped API key
DELETE /auth/api-keys/{key_id} — revoke an API key
GET  /auth/api-keys  — list user's API keys
"""

import hashlib
import json
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Optional, List
from urllib.parse import urlencode

import requests
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, EmailStr, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.database import get_db, SessionLocal
from models.auth_models import User, APIKeyRecord, EmailVerificationToken, OAuthIdentity
from models.response_schemas import (
    WatchlistAddResponse, WatchlistListResponse, WatchlistCheckResponse,
)
from services.jwt_auth import (
    create_access_token,
    create_refresh_token,
    is_refresh_token_revoked,
    revoke_refresh_token,
    verify_token,
    get_current_user,
    _resolve_token_from_request,
    ACCESS_TOKEN_EXPIRE_HOURS,
    REFRESH_TOKEN_EXPIRE_DAYS,
    SESSION_COOKIE_NAME,
    SESSION_COOKIE_DOMAIN,
    token_matches_session,
)
from services.rbac import require_role, VALID_SCOPES
from services.privacy import anonymize_user, export_user_data
from services.audit import log_from_request
from services.usernames import allocate_unique_username, validate_username
from utils.secrets import get_secret
from utils.site_identity import PUBLIC_APP_NAME

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

# Import the limiter from main module for per-endpoint rate limits
from slowapi import Limiter
from slowapi.util import get_remote_address
limiter = Limiter(key_func=get_remote_address)

PUBLIC_APP_URL = os.getenv("WTP_PUBLIC_APP_URL", "https://wethepeople.place").rstrip("/")
PUBLIC_API_URL = os.getenv("WTP_PUBLIC_API_URL", "https://api.wethepeople.place").rstrip("/")
OAUTH_STATE_COOKIE = "wtp_oauth_state"
OAUTH_EXCHANGE_COOKIE = "wtp_oauth_exchange"
BROWSER_REFRESH_COOKIE = "__Host-wtp-refresh"
OAUTH_STATE_TTL_MINUTES = 10
OAUTH_EXCHANGE_TTL_MINUTES = 5

OAUTH_PROVIDERS = {
    "google": {
        "authorize_url": "https://accounts.google.com/o/oauth2/v2/auth",
        "token_url": "https://oauth2.googleapis.com/token",
        "userinfo_url": "https://openidconnect.googleapis.com/v1/userinfo",
        "scope": "openid profile email",
        "client_id_secret": "GOOGLE_OAUTH_CLIENT_ID",
        "client_secret_secret": "GOOGLE_OAUTH_CLIENT_SECRET",
    },
    "github": {
        "authorize_url": "https://github.com/login/oauth/authorize",
        "token_url": "https://github.com/login/oauth/access_token",
        "userinfo_url": "https://api.github.com/user",
        "emails_url": "https://api.github.com/user/emails",
        "scope": "read:user user:email",
        "client_id_secret": "GITHUB_OAUTH_CLIENT_ID",
        "client_secret_secret": "GITHUB_OAUTH_CLIENT_SECRET",
    },
}


def _oauth_config(provider: str) -> tuple[dict, str, str]:
    config = OAUTH_PROVIDERS.get(provider)
    if not config:
        raise HTTPException(status_code=404, detail="OAuth provider not supported")
    client_id = get_secret(config["client_id_secret"])
    client_secret = get_secret(config["client_secret_secret"])
    if not client_id or not client_secret:
        raise HTTPException(status_code=503, detail="OAuth provider is not configured")
    return config, client_id, client_secret


def _safe_next_path(raw: Optional[str]) -> str:
    if not raw:
        return "/account"
    candidate = raw.strip()
    if not candidate.startswith("/") or candidate.startswith("//") or "\\" in candidate:
        return "/account"
    return candidate[:1000]


def _oauth_callback_url(provider: str) -> str:
    return f"{PUBLIC_API_URL}/auth/oauth/{provider}/callback"


def _set_oauth_cookie(response: Response, *, key: str, value: str, max_age: int, path: str, shared: bool = False) -> None:
    kwargs = {
        "key": key,
        "value": value,
        "httponly": True,
        "secure": True,
        "samesite": "lax",
        "max_age": max_age,
        "path": path,
    }
    if shared and SESSION_COOKIE_DOMAIN:
        kwargs["domain"] = SESSION_COOKIE_DOMAIN
    response.set_cookie(**kwargs)


def _clear_oauth_cookie(response: Response, *, key: str, path: str, shared: bool = False) -> None:
    kwargs = {"key": key, "path": path}
    if shared and SESSION_COOKIE_DOMAIN:
        kwargs["domain"] = SESSION_COOKIE_DOMAIN
    response.delete_cookie(**kwargs)


def _set_session_cookie(response: Response, access_token: str) -> None:
    """Mint the cross-subdomain session cookie that lets sibling
    sites (journal/research/verify) authenticate with the same JWT
    without rebuilding their own JWT-in-localStorage flow.

    Domain=.wethepeople.place is set in production via
    WTP_COOKIE_DOMAIN. In dev (localhost) the env var is empty so
    the cookie scopes to the current host, which is what we want.
    HttpOnly so XSS can't read the token; SameSite=Lax so it still
    travels on top-level cross-site GETs from the journal back to
    the API. Secure in prod (we always run over TLS).
    """
    cookie_kwargs = {
        "key": SESSION_COOKIE_NAME,
        "value": access_token,
        "httponly": True,
        "secure": True,
        "samesite": "lax",
        "max_age": ACCESS_TOKEN_EXPIRE_HOURS * 3600,
        "path": "/",
    }
    if SESSION_COOKIE_DOMAIN:
        cookie_kwargs["domain"] = SESSION_COOKIE_DOMAIN
    response.set_cookie(**cookie_kwargs)


def _clear_session_cookie(response: Response) -> None:
    """Counterpart to _set_session_cookie. Used on logout."""
    if SESSION_COOKIE_DOMAIN:
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            domain=SESSION_COOKIE_DOMAIN,
        )
    else:
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------

try:
    from passlib.context import CryptContext
    pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
except ImportError:
    raise RuntimeError(
        "passlib is required for password hashing. "
        "Install it with: pip install passlib[bcrypt]"
    )

# Pre-computed bcrypt hash of an unknown random string. Used in the login
# path to consume bcrypt's ~250ms wall time when the email is not found,
# so the response time is indistinguishable from a wrong-password case
# (closes the email-enumeration timing oracle).
_DUMMY_BCRYPT_HASH = "$2b$12$wK5pOdt2JzXRJZ9KZ0vQ.O4vGhT6dKQ9j4r8c8sW0u7dW8L7vY1Xe"


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------

class RegisterRequest(BaseModel):
    email: EmailStr = Field(..., description="User email")
    password: str = Field(..., min_length=8, max_length=128, description="Password (min 8 chars)")
    display_name: Optional[str] = Field(None, max_length=255)
    username: Optional[str] = Field(None, max_length=30, description="Unique public username")
    zip_code: Optional[str] = Field(None, max_length=10, description="Optional ZIP code for rep lookup")
    digest_opt_in: bool = Field(True, description="Receive Weekly Digest emails")
    alert_opt_in: bool = Field(True, description="Receive anomaly alert emails")


class ProfileUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(None, max_length=255)
    zip_code: Optional[str] = Field(None, max_length=5)
    username: str = Field(..., min_length=3, max_length=31)


class PreferencesRequest(BaseModel):
    zip_code: Optional[str] = Field(None, max_length=10)
    digest_opt_in: Optional[bool] = None
    alert_opt_in: Optional[bool] = None


class PreferencesResponse(BaseModel):
    zip_code: Optional[str] = None
    digest_opt_in: bool
    alert_opt_in: bool


# ── Onboarding (Phase 2 personalization) ─────────────────────────────────
# The onboarding form captures the four signals that power the
# "Why this matters to you" block on every story:
#   - zip code (resolves to state and rep lookup)
#   - top 1-3 lifestyle categories (banking / healthcare / housing / etc.)
#   - one current concern (the salient pain point right now)
# Everything else (the actual personalization) gets computed at story-
# render time from these inputs + the story's entities.

# Lifestyle / sector categories the user can pick. Reuses the
# platform's 11 reporting sectors directly so the resulting feed
# filter maps 1-to-1 onto stories without translation. The legacy
# v1 lifestyle keys (banking/work/food/kids/etc.) are still
# accepted to avoid breaking existing localStorage-only readers,
# even though the v2 frontend only emits the canonical sector
# names.
ONBOARDING_LIFESTYLE_CATEGORIES = (
    # v2 sector keys (canonical)
    "finance",
    "health",
    "housing",
    "energy",
    "transportation",
    "technology",
    "telecom",
    "education",
    "agriculture",
    "chemicals",
    "defense",
    # v1 lifestyle keys (deprecated but accepted)
    "banking",
    "healthcare",
    "tech",
    "food",
    "work",
    "kids",
)

# Pocketbook concerns. Multi-select; the column on the User row stays
# a single string for back-compat (we store concerns[0]) and the
# extra picks are surfaced via the personalization payload only.
ONBOARDING_CONCERNS = (
    "rent_too_high",
    "healthcare_costs",
    "student_loans",
    "fuel_prices",
    "groceries",
    "wages",
    "childcare",
    "credit_card_debt",
    "retirement",
    "taxes",
    "other",
)


class OnboardingRequest(BaseModel):
    zip_code: str = Field(..., min_length=5, max_length=10)
    # Cap at 11 (the size of the sector universe). The frontend
    # softer-caps at 5 for UX, but accept up to the full set so an
    # admin or power user re-onboarding manually doesn't bounce.
    lifestyle_categories: List[str] = Field(..., min_length=1, max_length=11)
    # v1 single-string concern. Keep it for back-compat; new clients
    # also send `concerns` and we treat current_concern as concerns[0].
    current_concern: str = Field(..., min_length=1, max_length=64)
    # v2 multi-select concerns. Optional; if absent, [current_concern]
    # is used.
    concerns: Optional[List[str]] = Field(default=None, max_length=11)


class OnboardingResponse(BaseModel):
    zip_code: str
    home_state: Optional[str]
    lifestyle_categories: List[str]
    current_concern: str
    personalization_completed_at: str


class PersonalizationStateResponse(BaseModel):
    """Returned by GET /auth/personalization to let the frontend
    decide whether to show the onboarding modal."""
    completed: bool
    zip_code: Optional[str] = None
    home_state: Optional[str] = None
    lifestyle_categories: List[str] = Field(default_factory=list)
    current_concern: Optional[str] = None
    personalization_completed_at: Optional[str] = None


class RegisterResponse(BaseModel):
    id: int
    email: str
    role: str
    display_name: Optional[str] = None
    username: Optional[str] = None
    created_at: str
    email_verified: bool = False


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    token_type: str = "bearer"
    expires_in: int  # seconds
    role: str


class RefreshRequest(BaseModel):
    refresh_token: Optional[str] = None


def _uses_browser_session(request: Request) -> bool:
    # Cookie-backed refresh is opt-in. A cross-origin browser must pass
    # the API's allowlisted CORS preflight before sending this header.
    return request.headers.get("X-WTP-Browser-Session") == "1"


def _issue_refresh_token(request: Request, response: Response, token: str) -> Optional[str]:
    if not _uses_browser_session(request):
        return token
    response.set_cookie(
        key=BROWSER_REFRESH_COOKIE,
        value=token,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    return None


class UserInfoResponse(BaseModel):
    id: int
    email: str
    role: str
    display_name: Optional[str] = None
    username: Optional[str] = None
    zip_code: Optional[str] = None
    is_active: bool
    created_at: str
    last_login: Optional[str] = None
    api_key_count: int = 0
    email_verified: bool = False


class CreateAPIKeyRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=255, description="Label for this key")
    scopes: List[str] = Field(
        default=["read"],
        description=(
            "List of scopes: read, write, verify, chat, creator:upload, "
            "creator:publish, admin"
        ),
    )
    expires_in_days: Optional[int] = Field(None, ge=1, le=3650, description="Days until expiry (null = never)")


class APIKeyResponse(BaseModel):
    id: int
    name: str
    scopes: List[str]
    raw_key: str  # shown ONCE at creation
    created_at: str
    expires_at: Optional[str] = None


class APIKeyListItem(BaseModel):
    id: int
    name: str
    scopes: List[str]
    created_at: str
    expires_at: Optional[str] = None
    is_active: bool


class PrivacyPasswordRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)


class AccountAnonymizeRequest(PrivacyPasswordRequest):
    confirmation: str


class AdminAccountActionRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Reason must contain at least 3 non-whitespace characters")
        return value


class AdminAccountStateResponse(BaseModel):
    user_id: int
    is_active: bool
    session_version: int
    suspended_at: Optional[str] = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/username-availability")
@limiter.limit("30/minute")
def username_availability(
    request: Request,
    username: str = Query(..., min_length=3, max_length=31),
    db: Session = Depends(get_db),
):
    try:
        normalized = validate_username(username)
    except ValueError as exc:
        return {"username": None, "available": False, "reason": str(exc)}
    exists = db.query(User.id).filter(User.username == normalized).first() is not None
    return {
        "username": normalized,
        "available": not exists,
        "reason": "Username is already taken" if exists else None,
    }


@router.post("/register", response_model=RegisterResponse, status_code=201)
@limiter.limit("5/minute")
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Create a new user account."""
    # Check for duplicate email and validate the public username.
    existing = db.query(User).filter(User.email == body.email.lower().strip()).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")

    if body.username:
        try:
            username = validate_username(body.username)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if db.query(User.id).filter(User.username == username).first():
            raise HTTPException(status_code=409, detail="Username is already taken")
    else:
        # Backward compatibility for older app builds and social-style clients.
        username = allocate_unique_username(db, body.display_name)

    # Validate ZIP (5 digits only, optional). Reject anything else rather than
    # silently trimming — the frontend already enforces this shape.
    zip_clean: Optional[str] = None
    if body.zip_code:
        zip_digits = "".join(ch for ch in body.zip_code if ch.isdigit())
        if len(zip_digits) != 5:
            raise HTTPException(status_code=422, detail="ZIP code must be exactly 5 digits")
        zip_clean = zip_digits

    user = User(
        email=body.email.lower().strip(),
        hashed_password=pwd_context.hash(body.password),
        role="free",
        display_name=body.display_name,
        username=username,
        zip_code=zip_clean,
        digest_opt_in=1 if body.digest_opt_in else 0,
        alert_opt_in=1 if body.alert_opt_in else 0,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email or username already registered")
    db.refresh(user)

    log_from_request(db, request, action="register", user_id=user.id, resource="users", resource_id=str(user.id))

    return RegisterResponse(
        id=user.id,
        email=user.email,
        role=user.role,
        display_name=user.display_name,
        username=user.username,
        created_at=user.created_at.isoformat() if user.created_at else "",
        email_verified=user.email_verified_at is not None,
    )


@router.post("/login", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("10/minute")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Authenticate with email + password, receive JWT tokens."""
    user = db.query(User).filter(User.email == body.email.lower().strip()).first()
    # Always run a bcrypt verify, even on missing-user, so the response time
    # for a non-existent email matches that of a wrong password. Without this
    # the email-not-found path returned ~5 ms while a valid email + wrong
    # password took ~250 ms — a clear timing oracle for valid emails.
    if user is None:
        # Run bcrypt against a fixed dummy hash to consume the same wall time.
        pwd_context.verify(body.password, _DUMMY_BCRYPT_HASH)
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not pwd_context.verify(body.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account deactivated")

    # Update last_login
    user.last_login = datetime.now(timezone.utc)
    db.commit()

    token_data = {
        "sub": user.email, "user_id": user.id, "role": user.role,
        "session_version": user.session_version or 1,
    }
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)

    log_from_request(db, request, action="login", user_id=user.id, resource="users", resource_id=str(user.id))

    _set_session_cookie(response, access_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=_issue_refresh_token(request, response, refresh_token),
        expires_in=ACCESS_TOKEN_EXPIRE_HOURS * 3600,
        role=user.role,
    )


def _provider_identity(provider: str, code: str, config: dict, client_id: str, client_secret: str) -> dict:
    token_response = requests.post(
        config["token_url"],
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": _oauth_callback_url(provider),
            "grant_type": "authorization_code",
        },
        headers={"Accept": "application/json"},
        timeout=12,
    )
    token_response.raise_for_status()
    token_data = token_response.json()
    access_token = token_data.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise ValueError("OAuth provider did not return an access token")

    api_headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {access_token}",
        "User-Agent": "WeThePeople-OAuth",
    }
    profile_response = requests.get(config["userinfo_url"], headers=api_headers, timeout=12)
    profile_response.raise_for_status()
    profile = profile_response.json()

    if provider == "google":
        email = str(profile.get("email") or "").strip().lower()
        subject = str(profile.get("sub") or "").strip()
        verified = profile.get("email_verified") is True
        display_name = str(profile.get("name") or "").strip()[:255] or None
    else:
        emails_response = requests.get(config["emails_url"], headers=api_headers, timeout=12)
        emails_response.raise_for_status()
        emails = emails_response.json()
        verified_rows = [row for row in emails if row.get("verified") is True and row.get("email")]
        primary = next((row for row in verified_rows if row.get("primary") is True), None)
        selected = primary or (verified_rows[0] if verified_rows else None)
        email = str((selected or {}).get("email") or "").strip().lower()
        subject = str(profile.get("id") or "").strip()
        verified = bool(selected)
        display_name = str(profile.get("name") or profile.get("login") or "").strip()[:255] or None

    if not subject or not email or not verified:
        raise ValueError("OAuth provider did not return a verified email identity")
    return {"subject": subject, "email": email, "display_name": display_name}


def _oauth_user(db: Session, provider: str, identity_data: dict) -> User:
    identity = (
        db.query(OAuthIdentity)
        .filter(
            OAuthIdentity.provider == provider,
            OAuthIdentity.provider_subject == identity_data["subject"],
        )
        .first()
    )
    now = datetime.now(timezone.utc)
    if identity:
        user = db.query(User).filter(User.id == identity.user_id).first()
        if not user:
            raise HTTPException(status_code=401, detail="Linked account no longer exists")
        identity.provider_email = identity_data["email"]
        identity.last_login_at = now
    else:
        user = db.query(User).filter(User.email == identity_data["email"]).first()
        if not user:
            user = User(
                email=identity_data["email"],
                hashed_password=pwd_context.hash(secrets.token_urlsafe(48)),
                role="free",
                display_name=identity_data.get("display_name"),
                username=allocate_unique_username(db, identity_data.get("display_name")),
                email_verified_at=now,
            )
            db.add(user)
            db.flush()
        elif user.email_verified_at is None:
            user.email_verified_at = now
        if not user.display_name and identity_data.get("display_name"):
            user.display_name = identity_data["display_name"]
        if not user.username:
            user.username = allocate_unique_username(db, user.display_name, exclude_user_id=user.id)
        identity = OAuthIdentity(
            user_id=user.id,
            provider=provider,
            provider_subject=identity_data["subject"],
            provider_email=identity_data["email"],
            last_login_at=now,
        )
        db.add(identity)

    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account deactivated")
    user.last_login = now
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(OAuthIdentity)
            .filter(
                OAuthIdentity.provider == provider,
                OAuthIdentity.provider_subject == identity_data["subject"],
            )
            .first()
        )
        if not existing:
            raise
        user = db.query(User).filter(User.id == existing.user_id).first()
        if not user or not user.is_active:
            raise HTTPException(status_code=403, detail="Account deactivated")
    db.refresh(user)
    return user


@router.get("/oauth/{provider}/start")
@limiter.limit("30/minute")
def oauth_start(provider: str, request: Request, next: Optional[str] = Query(default=None)):
    """Begin a server-side OAuth/OIDC authorization-code flow."""
    config, client_id, _ = _oauth_config(provider)
    safe_next = _safe_next_path(next)
    state_token = create_access_token(
        {
            "sub": f"oauth:{provider}",
            "purpose": "oauth_state",
            "provider": provider,
            "next": safe_next,
            "nonce": secrets.token_urlsafe(24),
        },
        expires_delta=timedelta(minutes=OAUTH_STATE_TTL_MINUTES),
    )
    params = {
        "client_id": client_id,
        "redirect_uri": _oauth_callback_url(provider),
        "response_type": "code",
        "scope": config["scope"],
        "state": state_token,
    }
    if provider == "google":
        params["include_granted_scopes"] = "true"
    response = RedirectResponse(f"{config['authorize_url']}?{urlencode(params)}", status_code=302)
    _set_oauth_cookie(
        response,
        key=OAUTH_STATE_COOKIE,
        value=state_token,
        max_age=OAUTH_STATE_TTL_MINUTES * 60,
        path="/auth/oauth/",
    )
    return response


@router.get("/oauth/{provider}/callback")
@limiter.limit("30/minute")
def oauth_callback(
    provider: str,
    request: Request,
    code: Optional[str] = Query(default=None, max_length=2048),
    state: Optional[str] = Query(default=None, max_length=4096),
    error: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
):
    """Validate the provider callback and mint a short-lived exchange cookie."""
    login_error_url = f"{PUBLIC_APP_URL}/login?oauth_error=provider"
    if error or not code or not state:
        return RedirectResponse(login_error_url, status_code=302)
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE)
    if not cookie_state or not secrets.compare_digest(cookie_state, state):
        raise HTTPException(status_code=400, detail="Invalid OAuth state")
    payload = verify_token(state)
    if payload.get("purpose") != "oauth_state" or payload.get("provider") != provider:
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    config, client_id, client_secret = _oauth_config(provider)
    try:
        identity_data = _provider_identity(provider, code, config, client_id, client_secret)
        user = _oauth_user(db, provider, identity_data)
    except HTTPException:
        raise
    except (requests.RequestException, ValueError, TypeError, KeyError):
        logger.exception("OAuth callback failed for provider=%s", provider)
        response = RedirectResponse(login_error_url, status_code=302)
        _clear_oauth_cookie(response, key=OAUTH_STATE_COOKIE, path="/auth/oauth/")
        return response

    exchange_token = create_access_token(
        {
            "sub": user.email,
            "user_id": user.id,
            "role": user.role,
            "session_version": user.session_version or 1,
            "purpose": "oauth_exchange",
            "provider": provider,
            "nonce": secrets.token_urlsafe(24),
        },
        expires_delta=timedelta(minutes=OAUTH_EXCHANGE_TTL_MINUTES),
    )
    callback_query = urlencode({
        "oauth": "complete",
        "provider": provider,
        "next": _safe_next_path(payload.get("next")),
    })
    response = RedirectResponse(f"{PUBLIC_APP_URL}/login?{callback_query}", status_code=302)
    _clear_oauth_cookie(response, key=OAUTH_STATE_COOKIE, path="/auth/oauth/")
    _set_oauth_cookie(
        response,
        key=OAUTH_EXCHANGE_COOKIE,
        value=exchange_token,
        max_age=OAUTH_EXCHANGE_TTL_MINUTES * 60,
        path="/auth/oauth/exchange",
        shared=True,
    )
    log_from_request(
        db,
        request,
        action="oauth_login",
        user_id=user.id,
        resource="users",
        resource_id=str(user.id),
        details={"provider": provider},
    )
    return response


@router.post("/oauth/exchange", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("10/minute")
def oauth_exchange(request: Request, response: Response, db: Session = Depends(get_db)):
    """Exchange the HttpOnly callback cookie for the normal WTP session pair."""
    exchange_token = request.cookies.get(OAUTH_EXCHANGE_COOKIE)
    if not exchange_token:
        raise HTTPException(status_code=401, detail="OAuth exchange expired")
    payload = verify_token(exchange_token)
    if payload.get("purpose") != "oauth_exchange":
        raise HTTPException(status_code=401, detail="Invalid OAuth exchange")
    user_id = payload.get("user_id")
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not user.is_active or not token_matches_session(payload, user):
        raise HTTPException(status_code=401, detail="OAuth exchange expired")

    token_data = {
        "sub": user.email,
        "user_id": user.id,
        "role": user.role,
        "session_version": user.session_version or 1,
    }
    access_token = create_access_token(token_data)
    refresh_token = create_refresh_token(token_data)
    _set_session_cookie(response, access_token)
    _clear_oauth_cookie(
        response,
        key=OAUTH_EXCHANGE_COOKIE,
        path="/auth/oauth/exchange",
        shared=True,
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=_issue_refresh_token(request, response, refresh_token),
        expires_in=ACCESS_TOKEN_EXPIRE_HOURS * 3600,
        role=user.role,
    )


@router.post("/refresh", response_model=TokenResponse, response_model_exclude_none=True)
@limiter.limit("10/minute")
def refresh(
    body: RefreshRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Exchange a valid refresh token for a new access + refresh token pair.

    The presented refresh token's ``jti`` is checked against the revocation
    list (logout, password change, manual revocation). On success the
    presented token is rotated — the old jti is added to the revocation
    list so it can't be reused.
    """
    # Prefer the cookie when an older browser also supplies a migration token.
    browser_token = request.cookies.get(BROWSER_REFRESH_COOKIE) if _uses_browser_session(request) else None
    token = browser_token or body.refresh_token
    if not token:
        raise HTTPException(status_code=401, detail="Refresh token missing")
    payload = verify_token(token)

    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Expected a refresh token")

    if is_refresh_token_revoked(payload, db):
        raise HTTPException(status_code=401, detail="Refresh token has been revoked")

    email = payload.get("sub")
    if not email:
        raise HTTPException(status_code=401, detail="Token missing subject")

    user = db.query(User).filter(User.email == email).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="User not found or deactivated")
    if not token_matches_session(payload, user):
        raise HTTPException(status_code=401, detail="Session has been invalidated")

    # Rotate: revoke the presented token before issuing a new pair so a
    # stolen refresh token can only be used once.
    revoke_refresh_token(payload, db, reason="rotated")

    token_data = {
        "sub": user.email, "user_id": user.id, "role": user.role,
        "session_version": user.session_version or 1,
    }
    access_token = create_access_token(token_data)
    new_refresh = create_refresh_token(token_data)

    log_from_request(db, request, action="token_refresh", user_id=user.id, resource="users", resource_id=str(user.id))

    _set_session_cookie(response, access_token)

    return TokenResponse(
        access_token=access_token,
        refresh_token=_issue_refresh_token(request, response, new_refresh),
        expires_in=ACCESS_TOKEN_EXPIRE_HOURS * 3600,
        role=user.role,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("30/minute")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Clear the session cookies and revoke the browser refresh token."""
    if _uses_browser_session(request):
        token = request.cookies.get(BROWSER_REFRESH_COOKIE)
        if token:
            try:
                payload = verify_token(token)
            except HTTPException:
                pass
            else:
                if payload.get("type") == "refresh":
                    revoke_refresh_token(payload, db, reason="logout")
        response.delete_cookie(BROWSER_REFRESH_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    _clear_session_cookie(response)
    return None


# ─────────────────────────────────────────────────────────────────────
# Forgot / reset password
# ─────────────────────────────────────────────────────────────────────

class ForgotPasswordRequest(BaseModel):
    email: EmailStr = Field(..., description="Email associated with the account")


class ForgotPasswordResponse(BaseModel):
    ok: bool = True
    message: str = (
        "If an account exists for that email, a reset link has been sent. "
        "Check your inbox (and spam folder)."
    )


class ResetPasswordRequest(BaseModel):
    token: str = Field(..., description="Reset token from the emailed link")
    new_password: str = Field(..., min_length=8, max_length=128)


class ResetPasswordResponse(BaseModel):
    ok: bool = True


class EmailVerificationConfirmRequest(BaseModel):
    token: str = Field(..., min_length=32, max_length=512)


class EmailVerificationResponse(BaseModel):
    ok: bool = True
    message: str = "If the account is eligible, a verification link will be sent."


EMAIL_VERIFICATION_TTL_HOURS = int(os.getenv("WTP_EMAIL_VERIFICATION_TTL_HOURS", "24"))


def _email_verification_delivery_enabled() -> bool:
    return os.getenv("WTP_EMAIL_VERIFICATION_DELIVERY_ENABLED", "").lower() in {"1", "true", "yes"}


def _issue_email_verification(db: Session, user: User) -> tuple[str, EmailVerificationToken]:
    """Replace outstanding proofs and return the only raw copy of the token."""
    now = datetime.now(timezone.utc)
    db.query(EmailVerificationToken).filter(
        EmailVerificationToken.user_id == user.id,
        EmailVerificationToken.consumed_at.is_(None),
    ).update({EmailVerificationToken.consumed_at: now}, synchronize_session=False)
    raw_token = secrets.token_urlsafe(48)
    record = EmailVerificationToken(
        user_id=user.id,
        token_hash=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
        expires_at=now + timedelta(hours=EMAIL_VERIFICATION_TTL_HOURS),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return raw_token, record


@router.post("/email-verification/request", response_model=EmailVerificationResponse)
@limiter.limit("5/hour")
def request_email_verification(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a one-time proof for the authenticated account's email."""
    if user.email_verified_at is not None:
        return EmailVerificationResponse()

    delivery_enabled = _email_verification_delivery_enabled()
    if not delivery_enabled:
        log_from_request(
            db, request, action="email_verification_delivery_disabled",
            user_id=user.id, resource="users", resource_id=str(user.id),
        )
        return EmailVerificationResponse()

    raw_token, record = _issue_email_verification(db, user)
    sent = False
    try:
        from services.email import send_email
        verify_url = f"{PUBLIC_APP_URL}/verify-email?{urlencode({'token': raw_token})}"
        sent = send_email(
            to=[user.email], subject=f"Verify your {PUBLIC_APP_NAME} email",
            html=(
                f"<p>Confirm that this email belongs to your {escape(PUBLIC_APP_NAME)} account.</p>"
                f'<p><a href="{escape(verify_url, quote=True)}">Verify email</a></p>'
                f"<p>This link expires in {EMAIL_VERIFICATION_TTL_HOURS} hours.</p>"
            ),
        )
    except Exception as exc:
        logger.warning("email verification delivery raised: %s", exc)
    log_from_request(
        db, request,
        action="email_verification_sent" if sent else "email_verification_delivery_failed",
        user_id=user.id, resource="email_verification_tokens", resource_id=str(record.id),
    )
    return EmailVerificationResponse()


@router.post("/email-verification/confirm")
@limiter.limit("10/hour")
def confirm_email_verification(
    body: EmailVerificationConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Atomically consume an unexpired proof and mark the account verified."""
    now = datetime.now(timezone.utc)
    token_hash = hashlib.sha256(body.token.encode("utf-8")).hexdigest()
    record = db.query(EmailVerificationToken).filter(
        EmailVerificationToken.token_hash == token_hash,
        EmailVerificationToken.consumed_at.is_(None),
        EmailVerificationToken.expires_at > now,
    ).first()
    if record is None:
        raise HTTPException(status_code=400, detail="Invalid or expired verification token")

    consumed = db.query(EmailVerificationToken).filter(
        EmailVerificationToken.id == record.id,
        EmailVerificationToken.consumed_at.is_(None),
    ).update({EmailVerificationToken.consumed_at: now}, synchronize_session=False)
    if consumed != 1:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid or expired verification token")
    user = db.query(User).filter(User.id == record.user_id, User.is_active == 1).first()
    if user is None:
        db.rollback()
        raise HTTPException(status_code=400, detail="Invalid or expired verification token")
    if user.email_verified_at is None:
        user.email_verified_at = now
    db.commit()
    log_from_request(
        db, request, action="email_verified", user_id=user.id,
        resource="users", resource_id=str(user.id),
    )
    return {"ok": True, "email_verified": True}


@router.post("/forgot-password", response_model=ForgotPasswordResponse)
@limiter.limit("5/hour")
def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Send a password-reset email if the address matches an active account.

    Always returns 200 with the same generic message, regardless of whether
    the email exists. This prevents the endpoint from doubling as a
    user-enumeration oracle.
    """
    email = body.email.lower().strip()
    user = db.query(User).filter(User.email == email, User.is_active == 1).first()

    if user:
        # Mint a 30-min reset token. Sub is the user_id (str) so the
        # consumer can look the user up without re-querying by email.
        from services.jwt_auth import create_password_reset_token
        token = create_password_reset_token(user.id, user.email, user.session_version or 1)
        reset_url = f"{PUBLIC_APP_URL}/reset-password?{urlencode({'token': token})}"

        # Compose the email. Plain HTML, no template engine needed.
        app_name_html = escape(PUBLIC_APP_NAME)
        greeting = f"Hi {escape(user.display_name)}" if user.display_name else "Hi"
        html = f"""
        <p>{greeting},</p>
        <p>You (or someone with your email) asked to reset your {app_name_html}
        password. Click the link below to set a new one. The link expires
        in 30 minutes.</p>
        <p><a href=\"{reset_url}\" style=\"display:inline-block;padding:10px 18px;background:#caa427;color:#000;text-decoration:none;border-radius:6px;font-weight:600;\">Reset password</a></p>
        <p>Or copy this URL into your browser: <br><code>{reset_url}</code></p>
        <p style=\"color:#666;font-size:13px;\">If you didn't ask for this,
        you can safely ignore this email — your password won't change.</p>
        <p style=\"color:#666;font-size:12px;\">— {app_name_html}</p>
        """
        try:
            from services.email import send_email
            sent = send_email(
                to=[user.email],
                subject=f"Reset your {PUBLIC_APP_NAME} password",
                html=html,
            )
            log_from_request(
                db, request,
                action="password_reset_requested" if sent else "password_reset_email_failed",
                user_id=user.id,
                resource="users", resource_id=str(user.id),
            )
        except Exception as e:
            logger.warning("forgot_password email send raised: %s", e)

    # Same response either way to defeat enumeration.
    return ForgotPasswordResponse()


@router.post("/reset-password", response_model=ResetPasswordResponse)
@limiter.limit("10/hour")
def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    """Consume a password-reset token and set a new password."""
    from services.jwt_auth import decode_password_reset_token

    payload = decode_password_reset_token(body.token)
    user_id = int(payload.get("sub")) if payload.get("sub") else None
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user = db.query(User).filter(User.id == user_id, User.is_active == 1).first()
    if not user:
        raise HTTPException(status_code=401, detail="Account not found")
    if not token_matches_session(payload, user):
        raise HTTPException(status_code=401, detail="Invalid or expired token")

    user.hashed_password = pwd_context.hash(body.new_password)
    user.session_version = (user.session_version or 1) + 1
    db.add(user)
    db.commit()

    log_from_request(
        db, request,
        action="password_reset",
        user_id=user.id,
        resource="users", resource_id=str(user.id),
    )

    # Reset clears any session cookie the user might have had —
    # they should log in again with the new password.
    _clear_session_cookie(response)

    return ResetPasswordResponse()


def _confirm_current_password(user: User, password: str) -> None:
    if not pwd_context.verify(password, user.hashed_password):
        raise HTTPException(status_code=403, detail="Current password is incorrect")


@router.post("/privacy/export")
@limiter.limit("5/hour")
def export_my_account(
    body: PrivacyPasswordRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the authenticated caller's portable account record."""
    _confirm_current_password(user, body.password)
    log_from_request(
        db, request, action="privacy_export", user_id=user.id,
        resource="users", resource_id=str(user.id),
    )
    return export_user_data(db, user.id)


@router.post("/privacy/anonymize")
@limiter.limit("3/hour")
def anonymize_my_account(
    body: AccountAnonymizeRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Irreversibly anonymize only the authenticated caller's account."""
    if body.confirmation != "ANONYMIZE MY ACCOUNT":
        raise HTTPException(status_code=400, detail="Exact confirmation is required")
    _confirm_current_password(user, body.password)
    log_from_request(
        db, request, action="account_anonymization_requested", user_id=user.id,
        resource="users", resource_id=str(user.id),
    )
    result = anonymize_user(db, user.id)
    if result.errors:
        raise HTTPException(status_code=500, detail="Account anonymization failed")
    _clear_session_cookie(response)
    return {"status": "anonymized", "completed_at": result.completed_at}


@router.post("/admin/users/{user_id}/suspend", response_model=AdminAccountStateResponse)
@limiter.limit("30/hour")
def suspend_user_account(
    user_id: int,
    body: AdminAccountActionRequest,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Suspend another account and invalidate every session and API key."""
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Administrators cannot suspend their own account")
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if not target.is_active:
        raise HTTPException(status_code=409, detail="Account is already inactive")

    now = datetime.now(timezone.utc)
    target.is_active = 0
    target.suspended_at = now
    target.suspension_reason = body.reason.strip()
    target.session_version = (target.session_version or 1) + 1
    revoked_keys = db.query(APIKeyRecord).filter(
        APIKeyRecord.user_id == target.id,
        APIKeyRecord.is_active == 1,
    ).update({APIKeyRecord.is_active: 0}, synchronize_session=False)
    log_from_request(
        db, request, action="account_suspended", user_id=admin.id,
        resource="users", resource_id=str(target.id),
        details={"reason": target.suspension_reason, "revoked_api_keys": revoked_keys},
    )
    db.refresh(target)
    return AdminAccountStateResponse(
        user_id=target.id, is_active=False,
        session_version=target.session_version,
        suspended_at=target.suspended_at.isoformat() if target.suspended_at else None,
    )


@router.post("/admin/users/{user_id}/reactivate", response_model=AdminAccountStateResponse)
@limiter.limit("30/hour")
def reactivate_user_account(
    user_id: int,
    body: AdminAccountActionRequest,
    request: Request,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    """Reactivate only an explicitly suspended account with fresh sessions."""
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="Administrators cannot reactivate their own account")
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    if target.is_active:
        raise HTTPException(status_code=409, detail="Account is already active")
    if target.suspended_at is None or target.hashed_password == "ANONYMIZED":
        raise HTTPException(status_code=409, detail="Account was not administratively suspended")

    previous_reason = target.suspension_reason
    target.is_active = 1
    target.suspended_at = None
    target.suspension_reason = None
    target.session_version = (target.session_version or 1) + 1
    log_from_request(
        db, request, action="account_reactivated", user_id=admin.id,
        resource="users", resource_id=str(target.id),
        details={"reason": body.reason.strip(), "previous_suspension_reason": previous_reason},
    )
    db.refresh(target)
    return AdminAccountStateResponse(
        user_id=target.id, is_active=True,
        session_version=target.session_version, suspended_at=None,
    )


@router.get("/activity")
def get_my_activity(
    response: Response,
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from services.account_activity import list_account_activity

    response.headers["Cache-Control"] = "private, no-store"
    return list_account_activity(db, user.id, limit, offset)


@router.post("/username")
@router.post("/profile")
def update_profile(
    body: ProfileUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        username = validate_username(body.username)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    conflict = db.query(User.id).filter(
        User.username == username,
        User.id != user.id,
    ).first()
    if conflict:
        raise HTTPException(status_code=409, detail="Username is already taken")

    if body.zip_code and not re.fullmatch(r"[0-9]{5}", body.zip_code):
        raise HTTPException(status_code=422, detail="ZIP code must be exactly 5 digits.")
    if body.display_name is not None:
        user.display_name = body.display_name.strip() or None
    if body.zip_code is not None:
        user.zip_code = body.zip_code or None
    user.username = username
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Username is already taken") from exc
    log_from_request(
        db,
        request,
        action="profile_updated" if body.display_name is not None or body.zip_code is not None else "username_updated",
        user_id=user.id,
        resource="users",
        resource_id=str(user.id),
    )
    return {"username": username}


@router.get("/me", response_model=UserInfoResponse)
def get_me(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the authenticated user's profile.

    Side effect — refresh the cross-subdomain `wtp_session` cookie on
    the way out. Users who logged in BEFORE the cookie wiring shipped
    only have their JWT in localStorage on the main host; their
    browser has no cookie scoped to .wethepeople.place, so visits
    to verify.wethepeople.place / journal.wethepeople.place
    show the auth wall even though their main-site session is valid.
    Re-minting the cookie here on every /auth/me call (idempotent —
    same token, same domain, same expiry) heals those pre-existing
    sessions on the next time the user opens the main site, with no
    "log out and back in" prompt.
    """
    # Re-mint the cookie using whatever token authenticated this call.
    # `_resolve_token_from_request` accepts the Authorization header
    # OR the existing cookie — either way, refreshing back into the
    # cookie store is idempotent and extends the cookie's max-age.
    token = _resolve_token_from_request(None, request)
    # `oauth2_scheme` already extracted the header token for the
    # dependency injection above; if `_resolve_token_from_request`
    # came up empty, fall back to reading the raw header so we don't
    # silently skip the cookie refresh.
    if token is None:
        auth_header = request.headers.get("Authorization") or ""
        if auth_header.lower().startswith("bearer "):
            token = auth_header.split(" ", 1)[1].strip() or None
    if token:
        try:
            _set_session_cookie(response, token)
        except Exception as exc:
            logger.debug("session cookie refresh skipped: %s", exc)

    key_count = db.query(APIKeyRecord).filter(
        APIKeyRecord.user_id == user.id, APIKeyRecord.is_active == 1
    ).count()

    return UserInfoResponse(
        id=user.id,
        email=user.email,
        role=user.role,
        display_name=user.display_name,
        username=user.username,
        zip_code=user.zip_code,
        is_active=bool(user.is_active),
        created_at=user.created_at.isoformat() if user.created_at else "",
        last_login=user.last_login.isoformat() if user.last_login else None,
        api_key_count=key_count,
        email_verified=user.email_verified_at is not None,
    )


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(user: User = Depends(get_current_user)):
    """Return the authenticated user's signup preferences."""
    return PreferencesResponse(
        zip_code=user.zip_code,
        digest_opt_in=bool(user.digest_opt_in),
        alert_opt_in=bool(user.alert_opt_in),
    )


@router.post("/preferences", response_model=PreferencesResponse)
@limiter.limit("20/minute")
def update_preferences(
    body: PreferencesRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update signup/notification preferences. Only provided fields are updated."""
    changed: dict = {}

    if body.zip_code is not None:
        if body.zip_code == "":
            user.zip_code = None
            changed["zip_code"] = None
        else:
            zip_digits = "".join(ch for ch in body.zip_code if ch.isdigit())
            if len(zip_digits) != 5:
                raise HTTPException(status_code=422, detail="ZIP code must be exactly 5 digits")
            user.zip_code = zip_digits
            changed["zip_code"] = zip_digits

    if body.digest_opt_in is not None:
        user.digest_opt_in = 1 if body.digest_opt_in else 0
        changed["digest_opt_in"] = bool(body.digest_opt_in)

    if body.alert_opt_in is not None:
        user.alert_opt_in = 1 if body.alert_opt_in else 0
        changed["alert_opt_in"] = bool(body.alert_opt_in)

    db.commit()
    db.refresh(user)

    log_from_request(
        db, request,
        action="preferences_update",
        user_id=user.id,
        resource="users",
        resource_id=str(user.id),
        details=changed,
    )

    return PreferencesResponse(
        zip_code=user.zip_code,
        digest_opt_in=bool(user.digest_opt_in),
        alert_opt_in=bool(user.alert_opt_in),
    )


# ---------------------------------------------------------------------------
# Onboarding (Phase 2 personalization)
# ---------------------------------------------------------------------------


def _parse_lifestyle_categories(raw: Optional[str]) -> List[str]:
    """Parse the lifestyle_categories TEXT column into a list. Tolerates
    JSON-encoded lists, comma-separated strings, and None."""
    if not raw:
        return []
    raw = raw.strip()
    if raw.startswith("["):
        try:
            data = json.loads(raw)
            if isinstance(data, list):
                return [str(x) for x in data if x]
        except (ValueError, TypeError):
            pass
    return [s.strip() for s in raw.split(",") if s.strip()]


@router.get("/personalization", response_model=PersonalizationStateResponse)
def get_personalization_state(user: User = Depends(get_current_user)):
    """Return the authenticated user's personalization state.

    Used by the frontend to decide whether to show the onboarding
    modal: if `completed` is False, prompt the user; otherwise
    render personalized story content using these fields.
    """
    completed_at = user.personalization_completed_at
    return PersonalizationStateResponse(
        completed=completed_at is not None,
        zip_code=user.zip_code,
        home_state=user.home_state,
        lifestyle_categories=_parse_lifestyle_categories(user.lifestyle_categories),
        current_concern=user.current_concern,
        personalization_completed_at=(
            completed_at.isoformat() if completed_at else None
        ),
    )


@router.post("/onboarding", response_model=OnboardingResponse)
@limiter.limit("10/minute")
def submit_onboarding(
    body: OnboardingRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Capture onboarding answers + stamp personalization_completed_at.

    Validates zip → home_state, validates the lifestyle categories
    against the allowlist, validates the current concern. Repeat
    submissions overwrite the prior state (users can re-onboard if
    they move or their priorities change).
    """
    # Zip → state. Reuses the same lookup the rep-finder uses.
    from routers.politics_people import _zip_to_state

    zip_digits = "".join(ch for ch in body.zip_code if ch.isdigit())
    if len(zip_digits) != 5:
        raise HTTPException(status_code=422, detail="ZIP code must be exactly 5 digits")

    home_state = _zip_to_state(zip_digits)
    if not home_state:
        # Soft-fail: store the zip but leave state null. The frontend
        # can prompt for explicit state if rep lookup later fails.
        logger.info(
            "onboarding: could not resolve state from zip %s for user %s",
            zip_digits, user.id,
        )

    # Validate lifestyle categories against the allowlist.
    cleaned_categories: List[str] = []
    for cat in body.lifestyle_categories:
        c = (cat or "").strip().lower()
        if c not in ONBOARDING_LIFESTYLE_CATEGORIES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Unknown lifestyle category {cat!r}. Allowed: "
                    f"{', '.join(ONBOARDING_LIFESTYLE_CATEGORIES)}"
                ),
            )
        if c not in cleaned_categories:
            cleaned_categories.append(c)
    if not cleaned_categories:
        raise HTTPException(status_code=422, detail="At least one lifestyle category required")

    # Validate the concern.
    concern = (body.current_concern or "").strip().lower()
    if concern not in ONBOARDING_CONCERNS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Unknown current_concern {body.current_concern!r}. Allowed: "
                f"{', '.join(ONBOARDING_CONCERNS)}"
            ),
        )

    # Persist. We DON'T overwrite existing prefs.zip_code if the user
    # already had one — onboarding can refine but not unset.
    user.zip_code = zip_digits
    user.home_state = home_state
    user.lifestyle_categories = json.dumps(cleaned_categories)
    user.current_concern = concern
    user.personalization_completed_at = datetime.now(timezone.utc)

    try:
        db.commit()
        db.refresh(user)
    except Exception as exc:
        db.rollback()
        logger.error("onboarding commit failed for user %s: %s", user.id, exc)
        raise HTTPException(status_code=500, detail="Failed to save onboarding")

    log_from_request(
        db, request,
        action="onboarding_submit",
        user_id=user.id,
        resource="users",
        resource_id=str(user.id),
        details={
            "zip": zip_digits,
            "state": home_state,
            "categories": cleaned_categories,
            "concern": concern,
        },
    )

    return OnboardingResponse(
        zip_code=zip_digits,
        home_state=home_state,
        lifestyle_categories=cleaned_categories,
        current_concern=concern,
        personalization_completed_at=user.personalization_completed_at.isoformat(),
    )


# ---------------------------------------------------------------------------
# Public zip to state lookup
# ---------------------------------------------------------------------------
# The journal frontend persists onboarding to localStorage for
# anonymous readers (the disengaged-audience thesis: zero-friction
# personalization without account creation). When the user submits a
# zip we still need to resolve the two-letter state so the rep widget
# can render. This endpoint exposes the existing _zip_to_state helper
# without requiring auth. It returns nothing more than a 2-letter
# postal code for a 5-digit input, which is public-data anyway.

class ZipStateResponse(BaseModel):
    """Returned by GET /auth/personalization/zip-state."""
    zip_code: str
    state: Optional[str] = None


@router.get("/personalization/zip-state", response_model=ZipStateResponse)
@limiter.limit("60/minute")
def public_zip_to_state(
    request: Request,
    zip: str = Query(..., min_length=5, max_length=10, description="5-digit US ZIP"),
):
    """Resolve a 5-digit ZIP code to a 2-letter US state.

    Public, anonymous-friendly. Used by the journal site's
    PersonalizationProvider to enrich localStorage-only onboarding so
    anonymous readers still get the "your representatives" widget.
    Reuses the same lookup the rep-finder uses, so no new data path.
    """
    from routers.politics_people import _zip_to_state

    zip_digits = "".join(ch for ch in (zip or "") if ch.isdigit())
    if len(zip_digits) != 5:
        raise HTTPException(status_code=422, detail="ZIP code must be exactly 5 digits")

    home_state = _zip_to_state(zip_digits)
    return ZipStateResponse(zip_code=zip_digits, state=home_state)


# ---------------------------------------------------------------------------
# API key management
# ---------------------------------------------------------------------------

@router.post("/api-keys", response_model=APIKeyResponse, status_code=201)
def create_api_key(
    body: CreateAPIKeyRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Create a new API key for the authenticated user.

    The raw key is returned ONCE in the response — store it securely.
    """
    # Validate scopes
    invalid = set(body.scopes) - VALID_SCOPES
    if invalid:
        raise HTTPException(status_code=400, detail=f"Invalid scopes: {', '.join(invalid)}")

    # Only admins can create keys with 'admin' scope
    if "admin" in body.scopes and user.role != "admin":
        raise HTTPException(status_code=403, detail="Only admins can create keys with 'admin' scope")

    # Generate a random 48-char key prefixed with 'wtp_'
    raw_key = "wtp_" + secrets.token_urlsafe(36)
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()

    expires_at = None
    if body.expires_in_days is not None:
        expires_at = datetime.now(timezone.utc) + timedelta(days=body.expires_in_days)

    record = APIKeyRecord(
        user_id=user.id,
        key_hash=key_hash,
        name=body.name,
        scopes=json.dumps(body.scopes),
        expires_at=expires_at,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    log_from_request(
        db, request,
        action="api_key_create",
        user_id=user.id,
        resource="api_keys",
        resource_id=str(record.id),
        details={"name": body.name, "scopes": body.scopes},
    )

    return APIKeyResponse(
        id=record.id,
        name=record.name,
        scopes=body.scopes,
        raw_key=raw_key,
        created_at=record.created_at.isoformat() if record.created_at else "",
        expires_at=record.expires_at.isoformat() if record.expires_at else None,
    )


@router.get("/api-keys", response_model=List[APIKeyListItem])
def list_api_keys(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """List all API keys belonging to the authenticated user."""
    records = (
        db.query(APIKeyRecord)
        .filter(APIKeyRecord.user_id == user.id)
        .order_by(APIKeyRecord.created_at.desc())
        .all()
    )
    items = []
    for r in records:
        try:
            scopes = json.loads(r.scopes) if isinstance(r.scopes, str) else r.scopes
        except (json.JSONDecodeError, TypeError):
            scopes = []
        items.append(APIKeyListItem(
            id=r.id,
            name=r.name,
            scopes=scopes,
            created_at=r.created_at.isoformat() if r.created_at else "",
            expires_at=r.expires_at.isoformat() if r.expires_at else None,
            is_active=bool(r.is_active),
        ))
    return items


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_api_key(
    key_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Revoke (deactivate) an API key.  Admins can revoke any key."""
    record = db.query(APIKeyRecord).filter(APIKeyRecord.id == key_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="API key not found")

    # Only the owner or an admin can revoke
    if record.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized to revoke this key")

    record.is_active = 0
    db.commit()

    log_from_request(
        db, request,
        action="api_key_revoke",
        user_id=user.id,
        resource="api_keys",
        resource_id=str(key_id),
    )

    return None


# ── Watchlist ──────────────────────────────────────────────────────────


class WatchlistAddRequest(BaseModel):
    entity_type: str  # politician, company, bill, sector
    entity_id: str
    entity_name: str = ""
    sector: Optional[str] = None


@router.post("/watchlist", status_code=201, response_model=WatchlistAddResponse)
def add_to_watchlist(
    body: WatchlistAddRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Add an entity to the user's watchlist. Requires Member (free) tier or above."""
    from models.auth_models import UserWatchlistItem

    existing = db.query(UserWatchlistItem).filter(
        UserWatchlistItem.user_id == user.id,
        UserWatchlistItem.entity_type == body.entity_type,
        UserWatchlistItem.entity_id == body.entity_id,
    ).first()
    if existing:
        return {"status": "already_watching", "id": existing.id}

    item = UserWatchlistItem(
        user_id=user.id,
        entity_type=body.entity_type,
        entity_id=body.entity_id,
        entity_name=body.entity_name,
        sector=body.sector,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": "already_watching"}
    db.refresh(item)
    return {"status": "added", "id": item.id}


@router.get("/watchlist", response_model=WatchlistListResponse)
def get_watchlist(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all entities the user is tracking."""
    from models.auth_models import UserWatchlistItem

    items = (
        db.query(UserWatchlistItem)
        .filter(UserWatchlistItem.user_id == user.id)
        .order_by(UserWatchlistItem.created_at.desc())
        .all()
    )
    return {
        "total": len(items),
        "items": [
            {
                "id": item.id,
                "entity_type": item.entity_type,
                "entity_id": item.entity_id,
                "entity_name": item.entity_name,
                "sector": item.sector,
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in items
        ],
    }


@router.delete("/watchlist/{item_id}", status_code=204)
def remove_from_watchlist(
    item_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Remove an entity from the user's watchlist."""
    from models.auth_models import UserWatchlistItem

    item = db.query(UserWatchlistItem).filter(
        UserWatchlistItem.id == item_id,
        UserWatchlistItem.user_id == user.id,
    ).first()
    if not item:
        raise HTTPException(status_code=404, detail="Watchlist item not found")
    db.delete(item)
    db.commit()
    return None


@router.get("/watchlist/check", response_model=WatchlistCheckResponse)
def check_watchlist(
    entity_type: str = Query(...),
    entity_id: str = Query(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Quick check if an entity is in the user's watchlist."""
    from models.auth_models import UserWatchlistItem

    exists = db.query(UserWatchlistItem).filter(
        UserWatchlistItem.user_id == user.id,
        UserWatchlistItem.entity_type == entity_type,
        UserWatchlistItem.entity_id == entity_id,
    ).first()
    return {"watching": exists is not None, "item_id": exists.id if exists else None}


# ── Stripe Checkout ────────────────────────────────────────────────────

# Maps a (plan, billing) selection to:
#   1. The env var holding the Stripe price ID
#   2. The role the webhook should set on `checkout.session.completed`
#   3. Whether the plan requires a .edu email (student gating)
#
# Adding a new plan = add a row here, set the env var, push a Stripe
# product+price in the dashboard, restart. Webhook auto-handles it.
PLAN_PRICES = {
    ("student", "monthly"):    {"env": "STRIPE_WTP_STUDENT_MONTHLY_PRICE_ID",    "role": "student",    "requires_edu": True},
    ("student", "annual"):     {"env": "STRIPE_WTP_STUDENT_ANNUAL_PRICE_ID",     "role": "student",    "requires_edu": True},
    ("pro", "monthly"):        {"env": "STRIPE_WTP_PRO_MONTHLY_PRICE_ID",        "role": "pro",        "requires_edu": False},
    ("pro", "annual"):         {"env": "STRIPE_WTP_PRO_ANNUAL_PRICE_ID",         "role": "pro",        "requires_edu": False},
    ("newsroom", "monthly"):   {"env": "STRIPE_WTP_NEWSROOM_MONTHLY_PRICE_ID",   "role": "newsroom",   "requires_edu": False},
    ("newsroom", "annual"):    {"env": "STRIPE_WTP_NEWSROOM_ANNUAL_PRICE_ID",    "role": "newsroom",   "requires_edu": False},
    ("enterprise", "monthly"): {"env": "STRIPE_WTP_ENTERPRISE_PRICE_ID",         "role": "enterprise", "requires_edu": False},
}


def _is_edu_email(email: str) -> bool:
    """Lightweight .edu check — accepts <user>@<anything>.edu and
    common international academic suffixes (.ac.uk, .edu.au, etc.).
    For finer-grained verification (student-ID upload, SheerID), revisit
    once the student tier has actual paying users."""
    if not email or "@" not in email:
        return False
    domain = email.rsplit("@", 1)[1].lower()
    return domain.endswith(".edu") or domain.endswith(".ac.uk") or ".edu." in domain or ".ac." in domain


class CheckoutRequest(BaseModel):
    plan: str = Field(..., pattern="^(student|pro|newsroom|enterprise)$")
    billing: str = Field("monthly", pattern="^(monthly|annual)$")


@router.post("/checkout")
def create_checkout(
    body: CheckoutRequest,
    user: User = Depends(get_current_user),
    request: Request = None,
):
    """Create a Stripe Checkout session for any subscription plan.

    The `plan` field must be one of: student, pro, newsroom, enterprise.
    The `billing` field must be one of: monthly, annual. Enterprise is
    monthly-only via self-serve; annual enterprise is hand-sold.

    Student plans require a .edu (or international academic) email.
    """
    import stripe

    spec = PLAN_PRICES.get((body.plan, body.billing))
    if spec is None:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown plan/billing combo: {body.plan}/{body.billing}",
        )

    if spec["requires_edu"] and not _is_edu_email(user.email):
        raise HTTPException(
            status_code=403,
            detail={
                "error": "edu_required",
                "message": "The Student plan requires a .edu email. Sign in with your school email or choose another plan.",
            },
        )

    stripe_key = os.getenv("STRIPE_SECRET_KEY")
    price_id = os.getenv(spec["env"])
    if not stripe_key or not price_id:
        raise HTTPException(
            status_code=503,
            detail=f"Plan '{body.plan}/{body.billing}' not yet configured (missing {spec['env']})",
        )

    stripe.api_key = stripe_key
    origin = os.getenv("WTP_PUBLIC_ORIGIN", "https://wethepeople.place").rstrip("/")

    try:
        session = stripe.checkout.Session.create(
            mode="subscription",
            payment_method_types=["card"],
            line_items=[{"price": price_id, "quantity": 1}],
            # Stripe Tax: assumes the tax-id collection feature is on at
            # the dashboard level (recommended). When enabled, Stripe
            # auto-applies the correct US sales-tax / EU VAT to each
            # invoice; nothing extra needed here.
            automatic_tax={"enabled": True},
            success_url=f"{origin}/account?upgraded={body.plan}",
            cancel_url=f"{origin}/api?cancelled=true",
            client_reference_id=str(user.id),
            customer_email=user.email,
            allow_promotion_codes=True,
            subscription_data={
                "trial_period_days": 7 if body.plan == "enterprise" else 0,
                "metadata": {
                    "user_id": str(user.id),
                    "project": "wethepeople",
                    "plan": body.plan,
                    "billing": body.billing,
                    "role": spec["role"],
                },
            },
            metadata={
                "user_id": str(user.id),
                "project": "wethepeople",
                "plan": body.plan,
                "billing": body.billing,
                "role": spec["role"],
            },
        )
        return {"checkout_url": session.url, "plan": body.plan, "billing": body.billing}
    except stripe.error.StripeError as e:
        logger.error("Stripe checkout failed: %s", e)
        raise HTTPException(status_code=502, detail="Payment service error")


# Backwards-compat: the old enterprise-only endpoint stays so any
# existing UI button doesn't 404 mid-deploy. New code should call
# POST /auth/checkout with body={plan: "enterprise", billing: "monthly"}.
@router.post("/checkout/enterprise")
def create_enterprise_checkout(
    user: User = Depends(get_current_user),
    request: Request = None,
):
    """[Deprecated] Use POST /auth/checkout with body={plan:"enterprise"}."""
    return create_checkout(
        CheckoutRequest(plan="enterprise", billing="monthly"),
        user=user,
        request=request,
    )


# ── Quota endpoint ─────────────────────────────────────────────────────


@router.get("/quota")
def get_quota(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the authenticated user's Veritas verification quota.

    Frontend uses this to render the 'X of N today' counter on the
    Veritas page. Doesn't decrement the quota — that only happens on
    actual /claims/verify calls.
    """
    from services.rbac import get_daily_limit, TIER_DISPLAY
    from services.rate_limit_store import get_rate_limit_status

    role = user.role or "free"
    daily_limit = get_daily_limit(role)
    tier_meta = TIER_DISPLAY.get(role, TIER_DISPLAY["free"])

    if daily_limit == 0:
        return {
            "tier": role,
            "tier_label": tier_meta["label"],
            "daily_limit": 0,
            "used_today": 0,
            "remaining_today": -1,  # -1 sentinel for "unlimited"
            "reset_seconds": 0,
        }

    key_for_limit = f"user:{user.id}"
    try:
        used, remaining, reset_seconds = get_rate_limit_status(
            ip=key_for_limit,
            endpoint="claims",
            max_requests=daily_limit,
            window_seconds=86400,
            db=db,
        )
    except Exception as e:
        logger.warning("get_rate_limit_status failed for user %s: %s", user.id, e)
        used, remaining, reset_seconds = 0, daily_limit, 86400

    return {
        "tier": role,
        "tier_label": tier_meta["label"],
        "daily_limit": daily_limit,
        "used_today": used,
        "remaining_today": remaining,
        "reset_seconds": reset_seconds,
    }


@router.get("/pricing")
def get_pricing():
    """Public pricing tier metadata. No auth required.

    Lets the frontend render the pricing page from server-driven data
    so the numbers can't drift across the API, the docs, and the UI.
    """
    from services.rbac import TIER_DISPLAY
    return {"tiers": TIER_DISPLAY}


@router.post("/webhook/stripe")
@limiter.limit("30/minute")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    """Handle Stripe webhook events to upgrade/downgrade user roles."""
    import stripe

    stripe_key = os.getenv("STRIPE_SECRET_KEY")
    webhook_secret = os.getenv("STRIPE_WEBHOOK_SECRET", "")
    if not stripe_key:
        raise HTTPException(status_code=503, detail="Stripe not configured")

    stripe.api_key = stripe_key
    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")

    if not webhook_secret:
        raise HTTPException(status_code=503, detail="Stripe webhook secret not configured")

    try:
        event = stripe.Webhook.construct_event(payload, sig, webhook_secret)
    except Exception as e:
        logger.error("Stripe webhook verification failed: %s", e)
        raise HTTPException(status_code=400, detail="Invalid webhook")

    # Each event branch runs in its own try/except so a downstream failure
    # in (say) downgrade processing can't 500 us *after* the upgrade
    # commit already happened — that would have caused Stripe to retry
    # and re-apply the role unnecessarily, plus mask the underlying
    # error. Each commit is a leaf operation; rollback on its branch only.
    try:
        event_type = event.get("type", "") if isinstance(event, dict) else getattr(event, "type", "")
        event_data = event.get("data", {}) if isinstance(event, dict) else getattr(event, "data", {})
        event_obj = event_data.get("object", {}) if isinstance(event_data, dict) else getattr(event_data, "object", {})
    except Exception as e:
        logger.error("Stripe webhook event parse error: %s", e)
        raise HTTPException(status_code=400, detail="Invalid webhook payload")

    if event_type == "checkout.session.completed":
        try:
            session = event_obj
            user_id = session.get("client_reference_id") or session.get("metadata", {}).get("user_id")
            # Resolve target role from session metadata (set in
            # create_checkout). Fall back to "enterprise" only when no
            # role was attached — preserves the legacy single-tier path
            # for any in-flight checkouts created before this rollout.
            target_role = (
                session.get("metadata", {}).get("role")
                or "enterprise"
            )
            if target_role not in ("student", "pro", "newsroom", "enterprise"):
                logger.warning("Stripe checkout completed with unknown role '%s'", target_role)
                target_role = "enterprise"
            if user_id:
                user = db.query(User).filter(User.id == int(user_id)).first()
                if user:
                    user.role = target_role
                    db.commit()
                    logger.info(
                        "User %s upgraded to %s via Stripe (session=%s)",
                        user.email, target_role, session.get("id"),
                    )
        except Exception as e:
            logger.error("Stripe upgrade handler failed: %s", e)
            db.rollback()
            # Return 500 so Stripe retries — upgrade is idempotent.
            raise HTTPException(status_code=500, detail="Upgrade processing failed")

    elif event_type in ("customer.subscription.deleted", "customer.subscription.updated"):
        try:
            sub = event_obj
            user_id = sub.get("metadata", {}).get("user_id")
            if user_id:
                user = db.query(User).filter(User.id == int(user_id)).first()
                if user and sub.get("status") in ("canceled", "unpaid", "past_due"):
                    user.role = "free"
                    db.commit()
                    logger.info("User %s downgraded to free (sub %s)", user.email, sub.get("status"))
        except Exception as e:
            logger.error("Stripe downgrade handler failed: %s", e)
            db.rollback()
            raise HTTPException(status_code=500, detail="Downgrade processing failed")

    elif event_type == "invoice.payment_failed":
        try:
            invoice = event_obj
            customer_email = invoice.get("customer_email")
            if customer_email:
                user = db.query(User).filter(User.email == customer_email).first()
                if user:
                    # Surface to operators via WARNING — a real
                    # payment_failed event suggests dunning is needed.
                    # If we ever wire an alert channel, hook it here.
                    logger.warning(
                        "Payment failed for user %s (customer=%s, invoice=%s)",
                        user.email, invoice.get("customer"), invoice.get("id"),
                    )
        except Exception as e:
            logger.error("Stripe payment_failed handler error: %s", e)
            # Don't block the webhook on logging failure.

    return {"status": "ok"}
