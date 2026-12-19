from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP_CONFIG = ROOT / "mobile" / "app.config.ts"
API_CLIENT = ROOT / "mobile" / "src" / "api" / "client.ts"
ENV_EXAMPLE = ROOT / "mobile" / ".env.example"


def test_mobile_release_origins_are_domain_independent():
    sources = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (APP_CONFIG, API_CLIENT, ENV_EXAMPLE)
    ).lower()

    assert "wethepeople.place" not in sources
    assert "politicsgram.com" not in sources
    assert "wtp_api_url" in sources
    assert "wtp_public_web_url" in sources


def test_release_config_fails_closed_without_private_https_origins():
    config = APP_CONFIG.read_text(encoding="utf-8")

    assert "WTP_REQUIRE_REMOTE_ORIGINS" in config
    assert "EAS_BUILD_PROFILE" in config
    assert "EAS_BUILD_PLATFORM" in config
    assert 'parsed.protocol !== "https:"' in config
    assert "must be set for a PoliticsGram release build" in config
    assert "must contain an origin only" in config


def test_runtime_fallback_is_local_development_only():
    client = API_CLIENT.read_text(encoding="utf-8")
    env_example = ENV_EXAMPLE.read_text(encoding="utf-8")

    assert "DEVELOPMENT_API = 'http://127.0.0.1:8006'" in client
    assert "return DEVELOPMENT_API" in client
    assert "WTP_API_URL=http://127.0.0.1:8006" in env_example
    assert "WTP_PUBLIC_WEB_URL=http://127.0.0.1:5173" in env_example
