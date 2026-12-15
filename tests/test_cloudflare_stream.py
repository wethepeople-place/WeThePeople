import hashlib
import hmac
import json
from datetime import datetime, timezone

import pytest

from services.cloudflare_stream import (
    CloudflareStreamClient,
    CloudflareStreamError,
    CloudflareStreamSecurityError,
    CloudflareStreamUnavailableError,
)


NOW = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)


class FakeResponse:
    def __init__(self, *, status_code=200, headers=None, payload=None, content=b""):
        self.status_code = status_code
        self.headers = headers or {}
        self._payload = payload or {}
        self.content = content
        self.ok = 200 <= status_code < 300

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)


def client(session, secret="webhook-secret"):
    return CloudflareStreamClient(
        account_id="account-123",
        api_token="private-token",
        webhook_secret=secret,
        session=session,
        now=lambda: NOW,
    )


def test_resumable_authorization_is_private_bounded_and_origin_scoped():
    location = "https://upload.cloudflarestream.com/tus/signed-upload-capability"
    session = FakeSession([
        FakeResponse(headers={"Location": location, "Stream-Media-ID": "video-opaque-123"})
    ])
    authorization = client(session).create_resumable_upload(
        user_id=42,
        expected_bytes=8_000_000,
        max_duration_seconds=180,
        playback_origins=("https://politicsgram.com", "https://www.politicsgram.com"),
    )

    assert authorization.provider_uid == "video-opaque-123"
    assert authorization.upload_url == location
    method, url, kwargs = session.calls[0]
    assert method == "POST" and url.endswith("/stream?direct_user=true")
    assert kwargs["headers"]["Tus-Resumable"] == "1.0.0"
    assert kwargs["headers"]["Upload-Length"] == "8000000"
    assert kwargs["headers"]["Upload-Creator"] != "42"
    metadata = kwargs["headers"]["Upload-Metadata"]
    assert "requiresignedurls" in metadata
    assert "maxDurationSeconds" in metadata
    assert "politicsgram.com" not in metadata  # encoded, not leaked as raw header metadata
    assert kwargs["headers"]["Authorization"] == "Bearer private-token"
    assert "private-token" not in repr(authorization)


def test_resumable_authorization_keeps_legacy_upload_host_fallback():
    location = "https://upload.videodelivery.net/tus/video-legacy-123"
    session = FakeSession([FakeResponse(headers={"Location": location})])
    authorization = client(session).create_resumable_upload(
        user_id=42,
        expected_bytes=1_000,
        max_duration_seconds=180,
        playback_origins=("https://politicsgram.com",),
    )
    assert authorization.provider_uid == "video-legacy-123"


def test_resumable_authorization_rejects_untrusted_upload_host():
    location = "https://uploads.example.test/tus/signed-upload-capability"
    session = FakeSession([
        FakeResponse(headers={"Location": location, "Stream-Media-ID": "video-opaque-123"})
    ])
    with pytest.raises(CloudflareStreamUnavailableError, match="cloudflare_stream_missing_upload_location"):
        client(session).create_resumable_upload(
            user_id=42,
            expected_bytes=1_000,
            max_duration_seconds=180,
            playback_origins=("https://politicsgram.com",),
        )


def test_video_snapshot_normalizes_ready_and_error_states():
    ready = FakeResponse(payload={"result": {
        "uid": "video-1",
        "readyToStream": True,
        "status": {"state": "ready", "pctComplete": "100.0"},
        "duration": 31.5,
        "input": {"width": 1080, "height": 1920},
    }})
    error = FakeResponse(payload={"result": {
        "uid": "video-2",
        "readyToStream": False,
        "status": {"state": "error", "pctComplete": "42", "errReasonCode": "ERR_MALFORMED_VIDEO"},
    }})
    stream = client(FakeSession([ready, error]))
    first = stream.get_video("video-1")
    second = stream.get_video("video-2")
    assert first.ready_to_stream is True and first.progress == 100
    assert (first.duration_seconds, first.width, first.height) == (31.5, 1080, 1920)
    assert second.ready_to_stream is False
    assert second.failure_code == "ERR_MALFORMED_VIDEO"


def test_remote_import_is_signed_playback_bounded_and_does_not_leak_token():
    response = FakeResponse(payload={"result": {
        "uid": "remote-video-1",
        "readyToStream": False,
        "status": {"state": "downloading", "pctComplete": "0"},
    }})
    session = FakeSession([response, FakeResponse(payload={"result": {"uid": "remote-video-1"}})])
    media_url = "https://media.example.test/video.mp4?signature=private"
    snapshot = client(session).import_video_from_url(
        user_id=42,
        media_url=media_url,
        max_duration_seconds=180,
        playback_origins=("https://politicsgram.com",),
    )
    assert snapshot.provider_uid == "remote-video-1"
    method, url, kwargs = session.calls[0]
    assert method == "POST" and url.endswith("/stream/copy")
    assert kwargs["json"]["input"] == media_url
    assert kwargs["json"]["requireSignedURLs"] is True
    assert kwargs["json"]["allowedOrigins"] == ["politicsgram.com"]
    assert "maxDurationSeconds" not in kwargs["json"]
    edit_method, edit_url, edit_kwargs = session.calls[1]
    assert edit_method == "POST" and edit_url.endswith("/stream/remote-video-1")
    assert edit_kwargs["json"] == {"maxDurationSeconds": 180}
    assert "private" not in repr(snapshot)


def test_playback_token_is_short_lived_and_never_downloadable():
    session = FakeSession([FakeResponse(payload={"result": {"token": "signed-playback-token"}})])
    playback = client(session).create_playback_token("video-1", expires_in_seconds=900)
    assert playback.token == "signed-playback-token"
    assert int((playback.expires_at - NOW).total_seconds()) == 900
    method, url, kwargs = session.calls[0]
    assert method == "POST" and url.endswith("/stream/video-1/token")
    assert kwargs["json"] == {
        "exp": int((NOW.timestamp() + 900)),
        "downloadable": False,
    }


def test_generated_caption_lifecycle_and_private_vtt_fetch():
    session = FakeSession([
        FakeResponse(payload={"result": []}),
        FakeResponse(payload={"result": {
            "generated": True,
            "label": "English (auto-generated)",
            "language": "en",
            "status": "inprogress",
        }}),
        FakeResponse(payload={"result": [{
            "generated": True,
            "label": "English (auto-generated)",
            "language": "en",
            "status": "ready",
        }]}),
        FakeResponse(content=b"WEBVTT\n\n00:00.000 --> 00:01.000\nhello world\n"),
    ])
    stream = client(session)

    assert stream.list_captions("video-1") == []
    pending = stream.generate_caption("video-1", "en")
    assert pending.status == "inprogress" and pending.generated is True
    ready = stream.list_captions("video-1")
    assert ready[0].status == "ready"
    assert "hello world" in stream.get_caption_vtt("video-1", "en")

    assert session.calls[0][0] == "GET"
    assert session.calls[0][1].endswith("/stream/video-1/captions")
    assert session.calls[1][0] == "POST"
    assert session.calls[1][1].endswith("/stream/video-1/captions/en/generate")
    assert session.calls[3][1].endswith("/stream/video-1/captions/en/vtt")


def test_generated_caption_rejects_unsupported_language_and_invalid_vtt():
    stream = client(FakeSession([FakeResponse(content=b"not-vtt")]))
    with pytest.raises(CloudflareStreamError, match="unsupported_generated_caption_language"):
        stream.generate_caption("video-1", "xx")
    with pytest.raises(CloudflareStreamUnavailableError, match="cloudflare_stream_invalid_caption_file"):
        stream.get_caption_vtt("video-1", "en")


def _signed(secret: bytes, payload: dict, timestamp: int):
    raw = json.dumps(payload, separators=(",", ":")).encode()
    source = str(timestamp).encode() + b"." + raw
    signature = hmac.new(secret, source, hashlib.sha256).hexdigest()
    return raw, {"Webhook-Signature": f"time={timestamp},sig1={signature}"}


def test_webhook_verification_uses_exact_body_and_rejects_stale_or_bad_signatures():
    stream = client(FakeSession([]))
    payload = {
        "uid": "video-1",
        "readyToStream": True,
        "status": {"state": "ready", "pctComplete": "100"},
    }
    raw, headers = _signed(b"webhook-secret", payload, int(NOW.timestamp()))
    event = stream.verify_webhook(headers, raw, NOW)
    assert event.snapshot.provider_uid == "video-1"
    assert event.snapshot.ready_to_stream is True

    with pytest.raises(CloudflareStreamSecurityError, match="invalid_webhook_signature"):
        stream.verify_webhook({"Webhook-Signature": headers["Webhook-Signature"] + "bad"}, raw, NOW)
    old_raw, old_headers = _signed(b"webhook-secret", payload, int(NOW.timestamp()) - 301)
    with pytest.raises(CloudflareStreamSecurityError, match="stale_webhook"):
        stream.verify_webhook(old_headers, old_raw, NOW)

