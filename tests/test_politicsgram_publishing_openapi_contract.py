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


def test_contract_is_domain_independent_and_has_unique_operations():
    document = _contract()
    serialized = json.dumps(document).lower()
    assert document["openapi"].startswith("3.1")
    assert "wethepeople.place" not in serialized
    assert "politicsgram.com" not in serialized
    assert all(server["url"].startswith("/") for server in document["servers"])

    operation_ids = [operation["operationId"] for _, _, operation in _operations(document)]
    assert len(operation_ids) == len(set(operation_ids))


def test_contract_covers_oauth_upload_post_and_webhook_lifecycle():
    document = _contract()
    assert set(document["paths"]) == {
        "/oauth/token",
        "/uploads",
        "/uploads/{upload_id}",
        "/uploads/{upload_id}/cancel",
        "/posts",
        "/posts/{post_id}",
        "/posts/{post_id}/cancel",
        "/webhooks/subscriptions",
        "/webhooks/subscriptions/{subscription_id}",
    }

    flows = document["components"]["securitySchemes"]["PartnerOAuth"]["flows"]
    assert {"authorizationCode", "clientCredentials"} <= set(flows)
    assert set(flows["clientCredentials"]["scopes"]) == {
        "publishing:read",
        "publishing:uploads",
        "publishing:posts",
        "publishing:webhooks",
    }
    assert document["x-release-state"] == "private-contract-only"
    assert "postiz" in document["x-partner-integrations"]


def test_mutations_require_idempotency_and_rate_limit_contract():
    document = _contract()
    mutations = [
        (path, method, operation)
        for path, method, operation in _operations(document)
        if method in {"post", "patch", "delete"} and path != "/oauth/token"
    ]
    for path, method, operation in mutations:
        refs = {parameter.get("$ref") for parameter in operation.get("parameters", [])}
        assert "#/components/parameters/IdempotencyKey" in refs, (path, method)
        assert "429" in operation["responses"], (path, method)

    rate_limited = document["components"]["responses"]["RateLimited"]
    assert set(rate_limited["headers"]) == {
        "RateLimit-Limit",
        "RateLimit-Remaining",
        "RateLimit-Reset",
        "Retry-After",
    }


def test_direct_upload_request_cannot_contain_video_bytes():
    document = _contract()
    create_upload = document["components"]["schemas"]["CreateUploadRequest"]
    assert create_upload["additionalProperties"] is False
    assert set(create_upload["properties"]) == {
        "file_name",
        "mime_type",
        "size_bytes",
        "duration_seconds_hint",
    }
    upload = document["components"]["schemas"]["Upload"]
    assert upload["properties"]["provider"]["const"] == "cloudflare_stream"
    assert upload["properties"]["upload_protocol"]["const"] == "tus"
    assert "never to the API origin" in upload["properties"]["upload_url"]["description"]


def test_posts_include_rights_drafts_scheduling_captions_and_thumbnails():
    document = _contract()
    create_post = document["components"]["schemas"]["CreatePostRequest"]
    assert create_post["properties"]["rights_confirmed"]["const"] is True
    assert set(create_post["properties"]["publication_mode"]["enum"]) == {
        "draft",
        "submit_for_review",
        "schedule",
    }
    assert {"caption", "thumbnail_time_seconds", "scheduled_for"} <= set(
        create_post["properties"]
    )

    post = document["components"]["schemas"]["Post"]
    assert {"pending_review", "scheduled", "published", "rejected", "cancelled"} <= set(
        post["properties"]["publication_status"]["enum"]
    )


def test_webhooks_are_signed_retry_safe_and_cover_failures():
    document = _contract()
    webhook = document["webhooks"]["publishingEvent"]["post"]
    headers = {parameter["name"] for parameter in webhook["parameters"]}
    assert headers == {
        "PoliticsGram-Webhook-Id",
        "PoliticsGram-Webhook-Timestamp",
        "PoliticsGram-Webhook-Signature",
    }
    envelope = document["components"]["schemas"]["WebhookEnvelope"]
    assert "HMAC-SHA256" in envelope["description"]
    events = set(document["components"]["schemas"]["WebhookEventType"]["enum"])
    assert {"upload.processing", "upload.ready", "upload.failed"} <= events
    assert {"post.scheduled", "post.published", "post.rejected", "post.cancelled"} <= events

