#!/usr/bin/env python3
"""Run the controlled creator-video Stage 3 production acceptance.

Secrets are accepted only through interactive prompts and retained in memory.
The evidence file contains a small allowlisted response summary; bearer tokens,
raw API keys, passwords, and signed media capabilities are never recorded.

This runner is deliberately limited to Stage 3. It does not exercise outage,
abuse, ownership-isolation, playback, or load tests.
"""

from __future__ import annotations

import argparse
import getpass
import json
import secrets
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen


DEFAULT_BASE_URL = "https://api.wethepeople.place"
SAMPLE_URL = "https://pub-2da57dbfcf5f4369863991d59747d686.r2.dev/acadia.mp4"
EXACT_SCOPES = ["creator:upload", "creator:publish"]
SAFE_CAPTION = "Controlled acceptance test of Cloudflare's harmless Acadia sample video."
SUMMARY_FIELDS = {
    "id",
    "name",
    "scopes",
    "expires_at",
    "client_upload_id",
    "upload_status",
    "publication_status",
    "moderation_status",
    "processing_progress",
    "failure_code",
    "ingest_method",
    "source_host",
    "size_bytes",
    "duration_seconds",
    "width",
    "height",
    "scheduled_for",
    "ready_at",
    "message",
    "detail",
    "role",
}
SECRET_FIELDS = {
    "raw_key",
    "access_token",
    "refresh_token",
    "password",
    "upload_url",
    "hls_url",
    "dash_url",
    "iframe_url",
    "token",
}
REQUIRED_ASSERTIONS = (
    "fresh_exactly_scoped_one_day_key",
    "official_acadia_import_accepted",
    "processing_reached_ready",
    "identical_replay_idempotent",
    "conflicting_replay_409",
    "submission_stayed_private",
    "explicit_safe_moderation",
    "asset_cancelled_and_cleanup_verified",
    "revoked_key_reuse_401",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_now() -> str:
    return utc_now().isoformat()


def safe_summary(value: Any) -> Any:
    """Return a compact allowlisted summary that cannot retain capabilities."""
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in SECRET_FIELDS:
                continue
            if key in SUMMARY_FIELDS:
                result[key] = safe_summary(item)
        return result
    if isinstance(value, list):
        return [safe_summary(item) for item in value[:10]]
    if isinstance(value, (str, int, float, bool)) or value is None:
        text = str(value) if isinstance(value, str) else value
        if isinstance(text, str) and len(text) > 300:
            return text[:297] + "..."
        return text
    return str(type(value).__name__)


@dataclass
class Evidence:
    started_at: str = field(default_factory=iso_now)
    events: list[dict[str, Any]] = field(default_factory=list)
    assertions: dict[str, dict[str, Any]] = field(default_factory=dict)
    cleanup: dict[str, Any] = field(default_factory=dict)

    def event(
        self,
        name: str,
        *,
        method: str,
        path: str,
        status: int | None,
        request_id: str | None,
        summary: Any = None,
    ) -> None:
        self.events.append(
            {
                "timestamp": iso_now(),
                "name": name,
                "method": method,
                "path": path,
                "status": status,
                "request_id": request_id,
                "summary": safe_summary(summary),
            }
        )

    def assertion(self, name: str, passed: bool, detail: str) -> None:
        self.assertions[name] = {
            "passed": bool(passed),
            "timestamp": iso_now(),
            "detail": detail,
        }

    def document(self, *, error: str | None = None) -> dict[str, Any]:
        assertions = dict(self.assertions)
        for name in REQUIRED_ASSERTIONS:
            assertions.setdefault(
                name,
                {"passed": False, "timestamp": iso_now(), "detail": "not reached"},
            )
        return {
            "schema": "wtp.creator-video.stage3-evidence.v1",
            "started_at": self.started_at,
            "finished_at": iso_now(),
            "stage": 3,
            "stage4_started": False,
            "result": "PASS" if all(assertions[name]["passed"] for name in REQUIRED_ASSERTIONS) else "FAIL",
            "error": error,
            "assertions": assertions,
            "cleanup": self.cleanup,
            "events": self.events,
        }


class ApiFailure(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None, body: Any = None):
        super().__init__(message)
        self.status = status
        self.body = body


class Client:
    def __init__(self, base_url: str, evidence: Evidence, timeout: int):
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("--base-url must be an HTTPS origin")
        self.base_url = base_url.rstrip("/") + "/"
        self.evidence = evidence
        self.timeout = timeout

    def request(
        self,
        name: str,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        bearer: str | None = None,
        api_key: str | None = None,
        expected: set[int] | None = None,
    ) -> tuple[int, Any, dict[str, str]]:
        if bearer and api_key:
            raise ValueError("Use one authentication method per request")
        body = None
        headers = {"Accept": "application/json", "User-Agent": "WTP-Stage3-Acceptance/1"}
        if json_body is not None:
            body = json.dumps(json_body, separators=(",", ":")).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if bearer:
            headers["Authorization"] = f"Bearer {bearer}"
        if api_key:
            headers["X-WTP-API-KEY"] = api_key
        request = Request(urljoin(self.base_url, path.lstrip("/")), data=body, headers=headers, method=method)
        status: int | None = None
        response_headers: dict[str, str] = {}
        payload: Any = None
        try:
            with urlopen(request, timeout=self.timeout) as response:
                status = response.status
                response_headers = {key.lower(): value for key, value in response.headers.items()}
                raw = response.read()
        except HTTPError as exc:
            status = exc.code
            response_headers = {key.lower(): value for key, value in exc.headers.items()}
            raw = exc.read()
        except (URLError, TimeoutError, OSError) as exc:
            self.evidence.event(
                name,
                method=method,
                path=path,
                status=None,
                request_id=None,
                summary={"detail": f"network_error:{type(exc).__name__}"},
            )
            raise ApiFailure(f"{name} failed before an HTTP response: {type(exc).__name__}") from exc
        if raw:
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                payload = {"detail": "non_json_response"}
        request_id = (
            response_headers.get("x-request-id")
            or response_headers.get("cf-ray")
            or response_headers.get("x-correlation-id")
        )
        self.evidence.event(
            name,
            method=method,
            path=path,
            status=status,
            request_id=request_id,
            summary=payload,
        )
        if expected is not None and status not in expected:
            detail = safe_summary(payload)
            raise ApiFailure(f"{name} returned HTTP {status}: {detail}", status=status, body=payload)
        return int(status), payload, response_headers


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def poll_ready(
    client: Client,
    upload_id: str,
    api_key: str,
    *,
    timeout: int,
    interval: int,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    latest: dict[str, Any] = {}
    while time.monotonic() < deadline:
        _, payload, _ = client.request(
            "processing_refresh",
            "POST",
            f"/v1/creator/videos/uploads/{upload_id}/refresh",
            api_key=api_key,
            expected={200},
        )
        latest = payload
        state = payload.get("upload_status")
        if state == "ready":
            return payload
        if state in {"failed", "cancelled", "deleted"}:
            raise AssertionError(f"processing entered terminal state {state!r}")
        time.sleep(interval)
    raise TimeoutError(f"processing did not reach ready within {timeout} seconds; last={safe_summary(latest)}")


def poll_moderation(
    client: Client,
    upload_id: str,
    api_key: str,
    *,
    timeout: int,
    interval: int,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    latest: dict[str, Any] = {}
    while time.monotonic() < deadline:
        _, payload, _ = client.request(
            "moderation_poll",
            "GET",
            f"/v1/creator/videos/uploads/{upload_id}",
            api_key=api_key,
            expected={200},
        )
        latest = payload
        moderation = payload.get("moderation_status")
        publication = payload.get("publication_status")
        if moderation == "approved" and publication == "scheduled":
            return payload
        if moderation == "rejected" or publication in {"rejected", "published", "cancelled"}:
            raise AssertionError(
                f"moderation reached unexpected terminal state {moderation!r}/{publication!r}"
            )
        time.sleep(interval)
    raise TimeoutError(
        f"explicit-safe moderation did not reach approved/scheduled within {timeout} seconds; "
        f"last={safe_summary(latest)}"
    )


def write_evidence(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents a rerun from replacing prior evidence.
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2, sort_keys=True)
        handle.write("\n")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--email", help="Account email; prompted when omitted")
    parser.add_argument("--issue-slug", default="uncategorized")
    parser.add_argument("--processing-timeout", type=int, default=600)
    parser.add_argument("--moderation-timeout", type=int, default=420)
    parser.add_argument("--poll-interval", type=int, default=15)
    parser.add_argument("--request-timeout", type=int, default=45)
    parser.add_argument(
        "--evidence",
        type=Path,
        default=Path("stage3-evidence") / f"creator-video-stage3-{utc_now().strftime('%Y%m%dT%H%M%SZ')}.json",
    )
    args = parser.parse_args(argv)
    for name in ("processing_timeout", "moderation_timeout", "poll_interval", "request_timeout"):
        if getattr(args, name) <= 0:
            parser.error(f"--{name.replace('_', '-')} must be positive")
    return args


def run(args: argparse.Namespace, *, password: str) -> tuple[Evidence, str | None]:
    evidence = Evidence()
    client = Client(args.base_url, evidence, args.request_timeout)
    access_token: str | None = None
    raw_key: str | None = None
    key_id: int | None = None
    upload_id: str | None = None
    key_name: str | None = None
    client_upload_id: str | None = None
    error: str | None = None
    cleanup_errors: list[str] = []
    try:
        _, login, _ = client.request(
            "login",
            "POST",
            "/auth/login",
            json_body={"email": args.email, "password": password},
            expected={200},
        )
        access_token = login.get("access_token")
        require(isinstance(access_token, str) and access_token, "login response omitted access_token")

        key_name = f"stage3-acadia-{utc_now().strftime('%Y%m%d-%H%M%S')}"
        _, created, _ = client.request(
            "key_create",
            "POST",
            "/auth/api-keys",
            bearer=access_token,
            json_body={"name": key_name, "scopes": EXACT_SCOPES, "expires_in_days": 1},
            expected={201},
        )
        raw_key = created.get("raw_key")
        key_id = created.get("id")
        require(isinstance(raw_key, str) and raw_key, "key response omitted raw_key")
        require(isinstance(key_id, int), "key response omitted numeric id")
        require(created.get("scopes") == EXACT_SCOPES, "created key scopes were not the exact requested scopes")
        require(created.get("expires_at"), "created key is missing its one-day expiry")
        evidence.assertion("fresh_exactly_scoped_one_day_key", True, f"key_id={key_id}")

        client.request(
            "key_auth_probe",
            "GET",
            "/v1/creator/videos/uploads",
            api_key=raw_key,
            expected={200},
        )

        client_upload_id = f"stage3-acadia-{utc_now().strftime('%Y%m%d%H%M%S')}-{secrets.token_hex(4)}"
        scheduled_for = (utc_now() + timedelta(days=2)).replace(microsecond=0).isoformat()
        import_body = {
            "client_upload_id": client_upload_id,
            "media_url": SAMPLE_URL,
            "caption": SAFE_CAPTION,
            "issue_slug": args.issue_slug,
            "rights_confirmed": True,
            "scheduled_for": scheduled_for,
        }
        _, imported, _ = client.request(
            "import",
            "POST",
            "/v1/creator/videos/imports",
            api_key=raw_key,
            json_body=import_body,
            expected={202},
        )
        upload_id = imported.get("id")
        require(isinstance(upload_id, str) and upload_id, "import response omitted upload id")
        evidence.assertion("official_acadia_import_accepted", True, f"upload_id={upload_id}")

        ready = poll_ready(
            client,
            upload_id,
            raw_key,
            timeout=args.processing_timeout,
            interval=args.poll_interval,
        )
        require(ready.get("processing_progress") == 100, "ready asset did not report 100% processing")
        evidence.assertion("processing_reached_ready", True, "upload_status=ready; progress=100")

        _, replay, _ = client.request(
            "identical_replay",
            "POST",
            "/v1/creator/videos/imports",
            api_key=raw_key,
            json_body=import_body,
            expected={202},
        )
        require(replay.get("id") == upload_id, "identical replay returned a different upload")
        evidence.assertion("identical_replay_idempotent", True, f"same_upload_id={upload_id}")

        conflict_body = dict(import_body)
        conflict_body["caption"] = SAFE_CAPTION + " Conflict probe."
        client.request(
            "conflicting_replay",
            "POST",
            "/v1/creator/videos/imports",
            api_key=raw_key,
            json_body=conflict_body,
            expected={409},
        )
        evidence.assertion("conflicting_replay_409", True, "HTTP 409")

        _, submitted, _ = client.request(
            "submit",
            "POST",
            f"/v1/creator/videos/uploads/{upload_id}/submit",
            api_key=raw_key,
            expected={200},
        )
        require(submitted.get("publication_status") == "pending_review", "submit did not stay private")
        require(submitted.get("moderation_status") == "pending", "submit did not enter pending moderation")
        evidence.assertion("submission_stayed_private", True, "pending_review/pending")

        moderated = poll_moderation(
            client,
            upload_id,
            raw_key,
            timeout=args.moderation_timeout,
            interval=args.poll_interval,
        )
        require(moderated.get("moderation_status") == "approved", "moderation was not explicitly approved")
        require(moderated.get("publication_status") == "scheduled", "future asset was not scheduled")
        evidence.assertion("explicit_safe_moderation", True, "approved/scheduled within bounded timeout")
    except Exception as exc:  # cleanup must run for every failure mode
        error = f"{type(exc).__name__}: {exc}"
    finally:
        # Recover identifiers after an ambiguous network failure so cleanup can
        # still find a server-side object whose response never reached us.
        if key_id is None and key_name and access_token:
            try:
                _, keys, _ = client.request(
                    "key_cleanup_recovery",
                    "GET",
                    "/auth/api-keys",
                    bearer=access_token,
                    expected={200},
                )
                matches = [item for item in keys if item.get("name") == key_name and item.get("is_active")]
                if len(matches) == 1 and isinstance(matches[0].get("id"), int):
                    key_id = matches[0]["id"]
            except Exception as exc:
                cleanup_errors.append(f"key_recovery:{type(exc).__name__}:{exc}")

        if upload_id is None and client_upload_id and raw_key:
            try:
                _, uploads, _ = client.request(
                    "asset_cleanup_recovery",
                    "GET",
                    "/v1/creator/videos/uploads",
                    api_key=raw_key,
                    expected={200},
                )
                matches = [
                    item for item in uploads.get("items", [])
                    if item.get("client_upload_id") == client_upload_id
                ]
                if len(matches) == 1 and isinstance(matches[0].get("id"), str):
                    upload_id = matches[0]["id"]
            except Exception as exc:
                cleanup_errors.append(f"asset_recovery:{type(exc).__name__}:{exc}")

        if upload_id and raw_key:
            try:
                client.request(
                    "asset_cancel",
                    "DELETE",
                    f"/v1/creator/videos/uploads/{upload_id}",
                    api_key=raw_key,
                    expected={204},
                )
                _, cancelled, _ = client.request(
                    "asset_cleanup_verify",
                    "GET",
                    f"/v1/creator/videos/uploads/{upload_id}",
                    api_key=raw_key,
                    expected={200},
                )
                require(cancelled.get("upload_status") == "cancelled", "upload row was not cancelled")
                require(cancelled.get("publication_status") == "cancelled", "publication row was not cancelled")
                evidence.cleanup["asset"] = {"passed": True, "upload_id": upload_id, "status": "cancelled"}
                evidence.assertion("asset_cancelled_and_cleanup_verified", True, f"upload_id={upload_id}")
            except Exception as exc:
                cleanup_errors.append(f"asset_cleanup:{type(exc).__name__}:{exc}")
                evidence.cleanup["asset"] = {"passed": False, "upload_id": upload_id}
                evidence.assertion("asset_cancelled_and_cleanup_verified", False, "cleanup request or verification failed")
        else:
            evidence.cleanup["asset"] = {"passed": True, "status": "not_created"}

        if key_id is not None and access_token:
            try:
                client.request(
                    "key_revoke",
                    "DELETE",
                    f"/auth/api-keys/{key_id}",
                    bearer=access_token,
                    expected={204},
                )
                evidence.cleanup["key_revocation"] = {"passed": True, "key_id": key_id}
            except Exception as exc:
                cleanup_errors.append(f"key_revoke:{type(exc).__name__}:{exc}")
                evidence.cleanup["key_revocation"] = {"passed": False, "key_id": key_id}

        if raw_key:
            try:
                client.request(
                    "revoked_key_reuse",
                    "GET",
                    "/v1/creator/videos/uploads",
                    api_key=raw_key,
                    expected={401},
                )
                evidence.cleanup["revoked_reuse"] = {"passed": True, "status": 401}
                evidence.assertion("revoked_key_reuse_401", True, "HTTP 401")
            except Exception as exc:
                cleanup_errors.append(f"revoked_reuse:{type(exc).__name__}:{exc}")
                evidence.cleanup["revoked_reuse"] = {"passed": False}
                evidence.assertion("revoked_key_reuse_401", False, "reuse did not return HTTP 401")

        if cleanup_errors:
            evidence.cleanup["errors"] = cleanup_errors
            if error is None:
                error = "cleanup verification failed"
    return evidence, error


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    email = (args.email or input("PoliticsGram account email: ")).strip()
    if not email:
        print("Email is required.", file=sys.stderr)
        return 2
    args.email = email
    password = getpass.getpass("PoliticsGram account password (not stored): ")
    if not password:
        print("Password is required.", file=sys.stderr)
        return 2
    evidence, error = run(args, password=password)
    document = evidence.document(error=error)
    try:
        write_evidence(args.evidence, document)
    except FileExistsError:
        print(f"Refusing to overwrite existing evidence file: {args.evidence}", file=sys.stderr)
        return 2
    print(f"Stage 3 {document['result']}; sanitized evidence: {args.evidence}")
    for name, result in document["assertions"].items():
        print(f"  {'PASS' if result['passed'] else 'FAIL'}  {name}: {result['detail']}")
    if error:
        print(f"Failure: {error}", file=sys.stderr)
    return 0 if document["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
