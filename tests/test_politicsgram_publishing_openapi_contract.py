import json
from pathlib import Path


CONTRACT = Path(__file__).resolve().parents[1] / "docs" / "publishing-api" / "openapi.json"


def _contract():
    return json.loads(CONTRACT.read_text(encoding="utf-8"))


def _operations(document):
    for path, item in document["paths"].items():
        for method, operation in item.items():
            if method.lower() in {"get", "post", "put", "patch", "delete"}:
                yield path, method.lower(), operation


def test_contract_is_domain_independent_and_matches_private_pilot_base():
    document = _contract()
    serialized = json.dumps(document).lower()

    assert document["openapi"].startswith("3.1")
    assert document["servers"] == [
        {
            "url": "/v1/creator/videos",
            "description": "Relative path on the configured API origin",
        }
    ]
    assert "https://" not in serialized
    assert "http://" not in serialized
    assert document["x-release-state"] == "private-pilot"
    assert document["x-domain-cutover"].startswith("blocked-")


def test_contract_covers_the_proven_creator_video_lifecycle():
    document = _contract()
    assert set(document["paths"]) == {
        "/uploads",
        "/imports",
        "/uploads/{upload_id}",
        "/uploads/{upload_id}/refresh",
        "/uploads/{upload_id}/submit",
        "/published/{upload_id}/playback",
    }

    operation_ids = [
        operation["operationId"] for _, _, operation in _operations(document)
    ]
    assert len(operation_ids) == len(set(operation_ids))
    assert {
        "createDirectCreatorUpload",
        "createRemoteCreatorImport",
        "listCreatorUploads",
        "getCreatorUpload",
        "editCreatorUploadDraft",
        "refreshCreatorUpload",
        "submitCreatorUpload",
        "cancelCreatorUpload",
        "getPublishedCreatorPlayback",
    } == set(operation_ids)


def test_private_partner_auth_uses_current_revocable_api_key_scopes():
    document = _contract()
    security = document["components"]["securitySchemes"]["CreatorApiKey"]

    assert security["type"] == "apiKey"
    assert security["in"] == "header"
    assert security["name"] == "X-WTP-API-KEY"
    assert set(security["x-scopes"]) == {"creator:upload", "creator:publish"}
    assert "/oauth/token" not in document["paths"]

    for path, _, operation in _operations(document):
        if path == "/published/{upload_id}/playback":
            assert operation["security"] == []
            continue
        assert operation["security"] == [{"CreatorApiKey": []}]
        assert set(operation["x-required-scopes"]) <= {
            "creator:upload",
            "creator:publish",
        }


def test_direct_upload_never_sends_video_bytes_or_persists_capability_url():
    document = _contract()
    request = document["components"]["schemas"]["CreateDirectUploadRequest"]
    upload = document["components"]["schemas"]["CreatorVideoUpload"]

    assert request["additionalProperties"] is False
    assert set(request["properties"]) == {
        "client_upload_id",
        "caption",
        "issue_slug",
        "rights_confirmed",
        "scheduled_for",
        "size_bytes",
        "mime_type",
    }
    assert "file" not in request["properties"]
    assert "bytes" not in request["properties"]
    assert request["properties"]["rights_confirmed"]["const"] is True
    assert upload["properties"]["upload_url"]["writeOnly"] is True
    assert "Never persisted" in upload["properties"]["upload_url"]["description"]


def test_remote_import_is_explicitly_private_and_secret_minimizing():
    document = _contract()
    operation = document["paths"]["/imports"]["post"]
    request = document["components"]["schemas"]["CreateRemoteImportRequest"]
    upload = document["components"]["schemas"]["CreatorVideoUpload"]

    assert operation["x-implementation-status"] == "live-private-pilot-unaccepted"
    assert operation["x-idempotency"] == "client_upload_id"
    assert "never logged or persisted" in operation["x-sensitive-input-policy"]
    assert "media_url" in request["required"]
    assert request["properties"]["rights_confirmed"]["const"] is True
    assert "Temporary public HTTPS URL" in request["properties"]["media_url"]["description"]
    source_description = upload["properties"]["source_host"]["description"].lower()
    assert "never persisted" in source_description
    assert "query credentials" in source_description


def test_ready_draft_edit_accepts_only_caption_and_nullable_schedule():
    document = _contract()
    operation = document["paths"]["/uploads/{upload_id}"]["patch"]
    assert operation["x-required-scopes"] == ["creator:publish"]
    assert "409" in operation["responses"]
    request = document["components"]["schemas"]["EditCreatorUploadDraftRequest"]
    assert request["additionalProperties"] is False
    assert request["minProperties"] == 1
    assert set(request["properties"]) == {"caption", "scheduled_for"}
    assert request["properties"]["scheduled_for"]["type"] == ["string", "null"]


def test_submission_contract_is_fail_closed_and_does_not_overclaim_audio_review():
    document = _contract()
    policy = document["paths"]["/uploads/{upload_id}/submit"]["post"][
        "x-moderation-policy"
    ]

    assert policy["initial_state"] == "pending_review"
    assert policy["human_fallback"] is True
    assert policy["creator_self_approval"] is False
    assert {
        "uncertain result",
        "malformed response",
        "model outage",
        "provider outage",
        "unsupported issue",
        "publication capacity full",
    } == set(policy["fail_closed"])
    assert policy["audio_full_motion_review"].startswith("required before broad rollout")


def test_unimplemented_partner_capabilities_remain_declared_but_disabled():
    document = _contract()
    assert set(document["x-planned-disabled-capabilities"]) == {
        "approved-partner-registry",
        "signed-outbound-webhooks",
        "oauth-authorization-code-with-pkce",
    }
    assert not any(path.startswith("/webhooks") for path in document["paths"])
    assert not any(path.startswith("/oauth") for path in document["paths"])
