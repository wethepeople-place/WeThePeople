from pathlib import Path


MOBILE_CLIENT = (
    Path(__file__).resolve().parents[1]
    / "mobile"
    / "src"
    / "api"
    / "creatorVideos.ts"
)


def test_mobile_tus_client_accepts_current_cloudflare_upload_host_and_legacy_fallback():
    source = MOBILE_CLIENT.read_text(encoding="utf-8")

    assert "'upload.cloudflarestream.com'" in source
    assert "'upload.videodelivery.net'" in source
    assert "parsed.protocol !== 'https:'" in source
    assert "TRUSTED_PROVIDER_UPLOAD_HOSTS.has(parsed.hostname.toLowerCase())" in source


def test_mobile_video_bytes_still_bypass_the_politicsgram_api():
    source = MOBILE_CLIENT.read_text(encoding="utf-8")

    assert "await expoFetch(uploadUrl" in source
    assert "body: file.slice(offset, end, 'application/offset+octet-stream')" in source
    assert "await currentOffset(uploadUrl)" in source
