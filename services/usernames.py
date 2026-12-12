"""Username normalization, validation, and allocation helpers."""

from __future__ import annotations

import re
import unicodedata

from sqlalchemy.orm import Session

from models.auth_models import User


USERNAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{2,29}$")
RESERVED_USERNAMES = {
    "account",
    "admin",
    "api",
    "help",
    "login",
    "messages",
    "moderator",
    "privacy",
    "signup",
    "support",
    "system",
    "terms",
    "wethepeople",
}


def normalize_username(value: str | None) -> str:
    return (value or "").strip().lower().lstrip("@")


def validate_username(value: str | None) -> str:
    username = normalize_username(value)
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError(
            "Username must be 3–30 characters, start with a letter, "
            "and contain only lowercase letters, numbers, or underscores"
        )
    if username in RESERVED_USERNAMES:
        raise ValueError("That username is reserved")
    return username


def username_base(value: str | None) -> str:
    ascii_value = unicodedata.normalize("NFKD", value or "").encode("ascii", "ignore").decode()
    candidate = re.sub(r"[^a-z0-9]+", "_", ascii_value.lower()).strip("_")
    candidate = re.sub(r"^[^a-z]+", "", candidate)
    if len(candidate) < 3:
        candidate = "member"
    return candidate[:30].rstrip("_") or "member"


def allocate_unique_username(
    db: Session,
    preferred: str | None,
    *,
    exclude_user_id: int | None = None,
) -> str:
    base = username_base(preferred)
    candidate = base
    suffix = 2
    while True:
        query = db.query(User.id).filter(User.username == candidate)
        if exclude_user_id is not None:
            query = query.filter(User.id != exclude_user_id)
        if query.first() is None and candidate not in RESERVED_USERNAMES:
            return candidate
        marker = f"_{suffix}"
        candidate = f"{base[: 30 - len(marker)].rstrip('_')}{marker}"
        suffix += 1
