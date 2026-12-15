"""Small, fail-closed Cloudflare Stream client for creator uploads.

The client deliberately returns upload capability URLs only to the caller. It
never logs or persists them. Runtime use remains behind the creator-video
feature flag in ``routers.creator_videos``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Mapping
from urllib.parse import urlparse

import requests

from utils.secrets import get_secret


class CloudflareStreamError(RuntimeError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


class CloudflareStreamConfigurationError(CloudflareStreamError):
    pass


class CloudflareStreamUnavailableError(CloudflareStreamError):
    pass


class CloudflareStreamSecurityError(CloudflareStreamError):
    pass


@dataclass(frozen=True)
class DirectUploadAuthorization:
    provider_uid: str
    upload_url: str
    expires_at: datetime


@dataclass(frozen=True)
class StreamVideoSnapshot:
    provider_uid: str
    state: str
    ready_to_stream: bool
    progress: int
    failure_code: str | None
    duration_seconds: float | None
    width: int | None
    height: int | None
    size_bytes: int | None = None


@dataclass(frozen=True)
class StreamWebhook:
    event_id: str
    occurred_at: datetime
    snapshot: StreamVideoSnapshot


@dataclass(frozen=True)
class StreamPlaybackToken:
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class StreamCaption:
    language: str
    status: str
    generated: bool
    label: str | None = None


GENERATED_CAPTION_LANGUAGES = frozenset({
    "cs", "nl", "en", "fr", "de", "it", "ja", "ko", "pl", "pt", "ru", "es",
})
MAX_CAPTION_BYTES = 10_000_000


def _utc(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def _b64(value: str) -> str:
    return base64.b64encode(value.encode("utf-8")).decode("ascii")


def _safe_progress(value: object) -> int:
    try:
        return max(0, min(100, int(float(str(value or 0)))))
    except (TypeError, ValueError):
        return 0


def _safe_number(value: object) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _safe_dimension(value: object) -> int | None:
    try:
        result = int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    return result if result and result > 0 else None


class CloudflareStreamClient:
    API_ROOT = "https://api.cloudflare.com/client/v4"

    def __init__(
        self,
        *,
        account_id: str,
        api_token: str,
        webhook_secret: str = "",
        session: requests.Session | None = None,
        now=lambda: datetime.now(timezone.utc),
    ):
        if not account_id or len(account_id) > 64:
            raise CloudflareStreamConfigurationError("invalid_cloudflare_account")
        if not api_token:
            raise CloudflareStreamConfigurationError("missing_cloudflare_stream_token")
        self.account_id = account_id
        self._api_token = api_token
        self._webhook_secret = webhook_secret.encode("utf-8") if webhook_secret else b""
        self._session = session or requests.Session()
        self._now = now

    @classmethod
    def from_environment(cls) -> "CloudflareStreamClient":
        account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", "").strip()
        return cls(
            account_id=account_id,
            api_token=get_secret("CLOUDFLARE_STREAM_API_TOKEN", required=True),
            webhook_secret=get_secret("CLOUDFLARE_STREAM_WEBHOOK_SECRET"),
        )

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        headers = dict(kwargs.pop("headers", {}))
        headers["Authorization"] = f"Bearer {self._api_token}"
        try:
            response = self._session.request(
                method,
                f"{self.API_ROOT}/accounts/{self.account_id}{path}",
                headers=headers,
                timeout=(5, 20),
                **kwargs,
            )
        except requests.RequestException as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_unavailable") from exc
        if response.status_code == 429:
            raise CloudflareStreamUnavailableError("cloudflare_stream_rate_limited")
        if response.status_code in {401, 403}:
            raise CloudflareStreamConfigurationError("cloudflare_stream_not_authorized")
        if not response.ok:
            raise CloudflareStreamUnavailableError("cloudflare_stream_request_failed")
        return response

    @staticmethod
    def _creator_reference(user_id: int) -> str:
        # This identifier is intentionally opaque and contains no email,
        # username, filename, ZIP code, or other creator profile data.
        return hashlib.sha256(f"politicsgram-creator:{user_id}".encode()).hexdigest()[:48]

    def create_resumable_upload(
        self,
        *,
        user_id: int,
        expected_bytes: int,
        max_duration_seconds: int,
        playback_origins: tuple[str, ...],
        expires_in_seconds: int = 900,
    ) -> DirectUploadAuthorization:
        if not 0 < expected_bytes <= 2_147_483_648:
            raise CloudflareStreamError("invalid_upload_size")
        if not 0 < max_duration_seconds <= 180:
            raise CloudflareStreamError("invalid_duration_limit")
        if not 60 <= expires_in_seconds <= 900:
            raise CloudflareStreamError("invalid_upload_expiry")
        normalized_origins: list[str] = []
        for origin in playback_origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
                raise CloudflareStreamError("invalid_playback_origin")
            normalized_origins.append(parsed.hostname)
        if not normalized_origins:
            raise CloudflareStreamError("missing_playback_origin")

        expires_at = _utc(self._now()) + timedelta(seconds=expires_in_seconds)
        metadata = [
            f"maxDurationSeconds {_b64(str(max_duration_seconds))}",
            "requiresignedurls",
            f"allowedorigins {_b64(','.join(sorted(set(normalized_origins))))}",
            f"expiry {_b64(expires_at.isoformat().replace('+00:00', 'Z'))}",
            f"encodingmode {_b64('previewFirst')}",
        ]
        response = self._request(
            "POST",
            "/stream?direct_user=true",
            headers={
                "Tus-Resumable": "1.0.0",
                "Upload-Length": str(expected_bytes),
                "Upload-Creator": self._creator_reference(user_id),
                "Upload-Metadata": ",".join(metadata),
            },
        )
        location = response.headers.get("Location", "").strip()
        parsed_location = urlparse(location)
        allowed_upload_hosts = {"upload.cloudflarestream.com", "upload.videodelivery.net"}
        if (
            parsed_location.scheme != "https"
            or parsed_location.hostname not in allowed_upload_hosts
            or parsed_location.username
            or parsed_location.password
        ):
            raise CloudflareStreamUnavailableError("cloudflare_stream_missing_upload_location")

        # Current Cloudflare TUS responses use upload.cloudflarestream.com and
        # return the durable video UID separately from the signed upload URL.
        # Keep the legacy videodelivery.net path fallback for older responses.
        provider_uid = response.headers.get("Stream-Media-ID", "").strip()
        if not provider_uid and parsed_location.hostname == "upload.videodelivery.net":
            provider_uid = parsed_location.path.rstrip("/").split("/")[-1]
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", provider_uid):
            raise CloudflareStreamUnavailableError("cloudflare_stream_missing_video_uid")
        return DirectUploadAuthorization(provider_uid, location, expires_at)

    def import_video_from_url(
        self,
        *,
        user_id: int,
        media_url: str,
        max_duration_seconds: int,
        playback_origins: tuple[str, ...],
    ) -> StreamVideoSnapshot:
        """Ask Stream to copy a creator video from a short-lived HTTPS URL.

        The source URL is sent directly to Cloudflare and must never be logged
        or persisted because social-publishing tools commonly sign it with a
        bearer token in the query string.
        """
        source = urlparse(media_url)
        if source.scheme != "https" or not source.hostname or source.username or source.password:
            raise CloudflareStreamError("invalid_remote_video_url")
        if not 0 < max_duration_seconds <= 180:
            raise CloudflareStreamError("invalid_duration_limit")

        normalized_origins: list[str] = []
        for origin in playback_origins:
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise CloudflareStreamError("invalid_playback_origin")
            normalized_origins.append(parsed.hostname)
        if not normalized_origins:
            raise CloudflareStreamError("missing_playback_origin")

        response = self._request(
            "POST",
            "/stream/copy",
            json={
                "input": media_url,
                "creator": self._creator_reference(user_id),
                "requireSignedURLs": True,
                "allowedOrigins": sorted(set(normalized_origins)),
                "encodingMode": "previewFirst",
            },
        )
        try:
            payload = response.json()["result"]
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_response") from exc
        snapshot = self._snapshot(payload)
        if not snapshot.provider_uid or len(snapshot.provider_uid) > 128:
            raise CloudflareStreamUnavailableError("cloudflare_stream_missing_video_uid")
        # URL-copy does not accept maxDurationSeconds in its create body.
        # Apply it immediately through the documented video-edit endpoint,
        # then retain the application-side duration/size deletion guard.
        try:
            self._request(
                "POST",
                f"/stream/{snapshot.provider_uid}",
                json={"maxDurationSeconds": max_duration_seconds},
            )
        except CloudflareStreamError:
            try:
                self.delete_video(snapshot.provider_uid)
            except CloudflareStreamError:
                pass
            raise
        return snapshot

    def get_video(self, provider_uid: str) -> StreamVideoSnapshot:
        if not provider_uid or len(provider_uid) > 128:
            raise CloudflareStreamError("invalid_cloudflare_video_uid")
        response = self._request("GET", f"/stream/{provider_uid}")
        try:
            payload = response.json()["result"]
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_response") from exc
        return self._snapshot(payload)

    def delete_video(self, provider_uid: str) -> None:
        if not provider_uid or len(provider_uid) > 128:
            raise CloudflareStreamError("invalid_cloudflare_video_uid")
        self._request("DELETE", f"/stream/{provider_uid}")

    def create_playback_token(
        self, provider_uid: str, *, expires_in_seconds: int = 900
    ) -> StreamPlaybackToken:
        """Create a short-lived, non-downloadable playback token.

        The provider API path is intentionally the low-volume launch path. A
        local Stream signing key can replace it without changing the public
        PoliticsGram playback contract when traffic warrants it.
        """
        if not provider_uid or len(provider_uid) > 128:
            raise CloudflareStreamError("invalid_cloudflare_video_uid")
        if not 60 <= expires_in_seconds <= 3600:
            raise CloudflareStreamError("invalid_playback_expiry")
        expires_at = _utc(self._now()) + timedelta(seconds=expires_in_seconds)
        response = self._request(
            "POST",
            f"/stream/{provider_uid}/token",
            json={"exp": int(expires_at.timestamp()), "downloadable": False},
        )
        try:
            token = str(response.json()["result"]["token"])
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_token_response") from exc
        if not token or len(token) > 8192:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_token_response")
        return StreamPlaybackToken(token=token, expires_at=expires_at)

    @staticmethod
    def _caption(payload: Mapping[str, object]) -> StreamCaption:
        language = str(payload.get("language") or "").lower()
        status = str(payload.get("status") or "").lower()
        if language not in GENERATED_CAPTION_LANGUAGES or status not in {"ready", "inprogress", "error"}:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_caption_response")
        return StreamCaption(
            language=language,
            status=status,
            generated=bool(payload.get("generated")),
            label=str(payload.get("label") or "") or None,
        )

    @staticmethod
    def _caption_language(language: str) -> str:
        normalized = str(language or "").strip().lower()
        if normalized not in GENERATED_CAPTION_LANGUAGES:
            raise CloudflareStreamError("unsupported_generated_caption_language")
        return normalized

    def list_captions(self, provider_uid: str) -> list[StreamCaption]:
        if not provider_uid or len(provider_uid) > 128:
            raise CloudflareStreamError("invalid_cloudflare_video_uid")
        response = self._request("GET", f"/stream/{provider_uid}/captions")
        try:
            payload = response.json()["result"]
            if not isinstance(payload, list):
                raise TypeError
            return [self._caption(item) for item in payload if isinstance(item, Mapping)]
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_caption_response") from exc

    def generate_caption(self, provider_uid: str, language: str = "en") -> StreamCaption:
        if not provider_uid or len(provider_uid) > 128:
            raise CloudflareStreamError("invalid_cloudflare_video_uid")
        normalized = self._caption_language(language)
        response = self._request(
            "POST",
            f"/stream/{provider_uid}/captions/{normalized}/generate",
        )
        try:
            payload = response.json()["result"]
            if not isinstance(payload, Mapping):
                raise TypeError
            return self._caption(payload)
        except (ValueError, KeyError, TypeError) as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_caption_response") from exc

    def get_caption_vtt(self, provider_uid: str, language: str = "en") -> str:
        if not provider_uid or len(provider_uid) > 128:
            raise CloudflareStreamError("invalid_cloudflare_video_uid")
        normalized = self._caption_language(language)
        response = self._request(
            "GET",
            f"/stream/{provider_uid}/captions/{normalized}/vtt",
        )
        body = response.content
        if not isinstance(body, bytes) or len(body) > MAX_CAPTION_BYTES:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_caption_file")
        try:
            text = body.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_caption_file") from exc
        if not text.lstrip().startswith("WEBVTT"):
            raise CloudflareStreamUnavailableError("cloudflare_stream_invalid_caption_file")
        return text

    @staticmethod
    def _snapshot(payload: Mapping[str, object]) -> StreamVideoSnapshot:
        provider_uid = str(payload.get("uid") or "")
        status = payload.get("status") if isinstance(payload.get("status"), Mapping) else {}
        state = str(status.get("state") or "").lower()
        ready = bool(payload.get("readyToStream")) and state == "ready"
        failure_code = str(status.get("errReasonCode") or status.get("errorReasonCode") or "") or None
        input_value = payload.get("input") if isinstance(payload.get("input"), Mapping) else {}
        return StreamVideoSnapshot(
            provider_uid=provider_uid,
            state=state,
            ready_to_stream=ready,
            progress=_safe_progress(status.get("pctComplete")),
            failure_code=failure_code,
            duration_seconds=_safe_number(payload.get("duration")),
            width=_safe_dimension(input_value.get("width")),
            height=_safe_dimension(input_value.get("height")),
            size_bytes=(
                int(payload["size"])
                if isinstance(payload.get("size"), (int, float)) and int(payload["size"]) >= 0
                else None
            ),
        )

    def verify_webhook(
        self, headers: Mapping[str, str], raw_body: bytes, observed_at: datetime | None = None
    ) -> StreamWebhook:
        if not self._webhook_secret:
            raise CloudflareStreamConfigurationError("missing_cloudflare_webhook_secret")
        if len(raw_body) > 1_000_000:
            raise CloudflareStreamSecurityError("invalid_webhook_envelope")
        signature = next(
            (value for key, value in headers.items() if key.lower() == "webhook-signature"), ""
        )
        parts = dict(part.split("=", 1) for part in signature.split(",") if "=" in part)
        try:
            timestamp = int(parts["time"])
            supplied = parts["sig1"]
        except (KeyError, ValueError) as exc:
            raise CloudflareStreamSecurityError("invalid_webhook_signature") from exc
        occurred_at = datetime.fromtimestamp(timestamp, tz=timezone.utc)
        now = _utc(observed_at or self._now())
        if abs((now - occurred_at).total_seconds()) > 300:
            raise CloudflareStreamSecurityError("stale_webhook")
        source = str(timestamp).encode("ascii") + b"." + raw_body
        expected = hmac.new(self._webhook_secret, source, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, supplied):
            raise CloudflareStreamSecurityError("invalid_webhook_signature")
        try:
            payload = json.loads(raw_body)
        except (ValueError, TypeError) as exc:
            raise CloudflareStreamSecurityError("invalid_webhook_payload") from exc
        if not isinstance(payload, dict):
            raise CloudflareStreamSecurityError("invalid_webhook_payload")
        snapshot = self._snapshot(payload)
        if not snapshot.provider_uid:
            raise CloudflareStreamSecurityError("invalid_webhook_payload")
        event_id = hashlib.sha256(source).hexdigest()
        return StreamWebhook(event_id, occurred_at, snapshot)

