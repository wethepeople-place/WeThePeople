import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / "integrations" / "postiz-politicsgram"


def test_bundle_is_pinned_private_and_domain_independent():
    manifest = json.loads((BUNDLE / "POSTIZ_PATCH_MANIFEST.json").read_text())
    assert manifest["upstream_repository"] == "gitroomhq/postiz-app"
    assert len(manifest["upstream_commit"]) == 40
    assert len(manifest["politicsgram_contract_commit"]) == 40
    assert manifest["politicsgram_openapi_path"] == "docs/publishing-api/openapi.json"
    assert manifest["release_state"] == "private-pilot-unpublished"

    combined = "\n".join(
        path.read_text()
        for path in BUNDLE.iterdir()
        if path.is_file()
    ).lower()
    assert "wethepeople.place" not in combined
    assert "politicsgram.com" not in combined


def test_provider_uses_remote_import_without_secret_workflow_state():
    provider = (BUNDLE / "politicsgram.provider.ts").read_text()
    assert "const API_PATH = '/v1/creator/videos'" in provider
    assert "'/imports'" in provider
    assert "'X-WTP-API-KEY': connection.apiKey" in provider
    assert "client_upload_id: this.idempotencyKey(post.id)" in provider
    assert "media_url: post.media[0].path" in provider
    assert "this.assertRemoteMediaUrl(post.media[0].path)" in provider
    assert "/refresh`" in provider
    assert "/submit`" in provider

    pending_block = provider.split(
        "const pendingData: PoliticsGramPendingData =", 1
    )[1].split("};", 1)[0]
    assert "apiKey" not in pending_block
    assert "media_url" not in pending_block
    assert "path" not in pending_block


def test_rights_idempotency_and_failure_contract_are_explicit():
    provider = (BUNDLE / "politicsgram.provider.ts").read_text()
    dto = (BUNDLE / "politicsgram.dto.ts").read_text()
    readme = (BUNDLE / "README.md").read_text()

    assert "@Equals(true" in dto
    assert "rights_confirmed: true" in provider
    assert "postiz:${stable}" in provider
    assert "publication_status === 'rejected'" in provider
    assert "publication_status === 'cancelled'" in provider
    assert "upload_status === 'failed'" in provider
    assert "read-before-submit retry guard" in readme


def test_manifest_names_current_postiz_registration_points():
    manifest = json.loads((BUNDLE / "POSTIZ_PATCH_MANIFEST.json").read_text())
    edits = "\n".join(manifest["registration_edits"])
    assert "integration.manager.ts" in edits
    assert "all.providers.settings.ts" in edits
    assert "show.all.providers.tsx" in edits
