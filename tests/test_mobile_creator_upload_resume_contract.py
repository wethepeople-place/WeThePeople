"""Static contract for interruption-safe native creator uploads."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCREEN = ROOT / "mobile" / "src" / "screens" / "CreatorVideoUploadScreen.tsx"
DRAFT = ROOT / "mobile" / "src" / "storage" / "creatorUploadDraft.ts"
LIFECYCLE = ROOT / "mobile" / "src" / "api" / "creatorUploadLifecycle.ts"
TUS_CLIENT = ROOT / "mobile" / "src" / "api" / "creatorVideos.ts"


def test_upload_draft_survives_restart_without_api_video_proxy():
    screen = SCREEN.read_text(encoding="utf-8")
    draft = DRAFT.read_text(encoding="utf-8")
    tus_client = TUS_CLIENT.read_text(encoding="utf-8")

    assert "persistCreatorUploadDraftFile" in screen
    assert "loadCreatorUploadDraft" in screen
    assert "saveCreatorUploadDraft" in screen
    assert "Paths.document" in draft
    assert "AsyncStorage" in draft

    # Resume re-checks private API state, then TUS HEAD/PATCH still goes
    # directly to the provider capability. The PoliticsGram API receives no
    # media body.
    assert "refreshCreatorVideoUpload(activeSession.id)" in screen
    assert "uploadVideoWithTus(activeSession.uploadUrl, file" in screen
    assert "method: 'HEAD'" in tus_client
    assert "method: 'PATCH'" in tus_client
    assert "application/offset+octet-stream" in tus_client


def test_signed_capability_is_short_lived_local_state_and_is_cleaned_up():
    screen = SCREEN.read_text(encoding="utf-8")
    draft = DRAFT.read_text(encoding="utf-8")

    assert "upload_url: string | null" in draft
    assert "upload_expires_at: string | null" in draft
    assert "Date.parse(activeSession.expiresAt) <= Date.now()" in screen
    assert "clearCreatorUploadDraft(user.id)" in screen
    assert "deleteCreatorUploadDraftFile(file.uri)" in screen
    assert "console.log" not in draft
    assert "wethepeople.place" not in draft
    assert "wethepeople.place" not in screen


def test_discard_cancels_private_asset_before_removing_local_copy():
    screen = SCREEN.read_text(encoding="utf-8")
    lifecycle = LIFECYCLE.read_text(encoding="utf-8")

    cancel_index = screen.index("cancelCreatorVideoUpload(session.id)")
    clear_index = screen.index("clearCreatorUploadDraft(user.id)", cancel_index)
    delete_index = screen.index("deleteCreatorUploadDraftFile(file.uri)", clear_index)

    assert cancel_index < clear_index < delete_index
    assert "method: 'DELETE'" in lifecycle
    assert "/creator/videos/uploads/" in lifecycle
