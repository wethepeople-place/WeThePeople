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
    assert "refreshCreatorVideoUpload(session.id, signal)" in screen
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
    assert "clearCreatorUploadDraft(ownerId)" in screen
    assert "deleteCreatorUploadDraftFile(file.uri)" in screen
    assert "console.log" not in draft


def test_discard_cancels_private_asset_before_removing_local_copy():
    screen = SCREEN.read_text(encoding="utf-8")
    lifecycle = LIFECYCLE.read_text(encoding="utf-8")

    cancel_index = screen.index("cancelCreatorVideoUpload(session.id, signal)")
    clear_index = screen.index("clearCreatorUploadDraft(ownerId)", cancel_index)
    delete_index = screen.index("deleteCreatorUploadDraftFile(file.uri)", clear_index)

    assert cancel_index < clear_index < delete_index
    assert "method: 'DELETE'" in lifecycle
    assert "/creator/videos/uploads/" in lifecycle


def test_mobile_draft_state_and_cancellation_follow_the_signed_in_owner():
    screen = SCREEN.read_text(encoding="utf-8")
    client = TUS_CLIENT.read_text(encoding="utf-8")
    assert "key={ownerId === null ? 'signed-out' : ownerId}" in screen
    assert "loadCreatorUploadDraft(ownerId)" in screen
    assert "saveCreatorUploadDraft(ownerId" in screen
    assert "return () => controller.abort()" in screen
    assert "uploadVideoWithTus(activeSession.uploadUrl, file, setProgress, signal)" in screen
    assert "submitCreatorVideoUpload(activeSession.id, signal)" in screen
    assert "requireActiveUpload(signal)" in client
    picked = screen.split("setFile(durableFile);", 1)[1].split("} catch (pickError", 1)[0]
    assert "setRightsConfirmed(false)" in picked


def test_mobile_waits_for_local_checkpoints_before_authorizing_and_writing_bytes():
    screen = SCREEN.read_text(encoding="utf-8")
    upload = screen.split("  const upload = async () => {", 1)[1]
    assert upload.index("stopAutosave();") < upload.index("await checkpoint(session, preparation, progress)")
    assert upload.index("await checkpoint(session, preparation, progress)") < upload.index("await createCreatorVideoUpload(")
    checkpoint = upload.index("await checkpoint(activeSession, nextStage, currentStatus.processing_progress)")
    assert checkpoint < upload.index("await uploadVideoWithTus(")
    assert "if (signal.aborted) return;" in upload[checkpoint:upload.index("await uploadVideoWithTus(")]
    assert "Free device storage and try again." in upload
