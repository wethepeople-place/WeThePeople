"""Web contract for Civic Guide related PoliticsGram links."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_civic_guide_renders_related_internal_links():
    component = (ROOT / "frontend/src/components/ChatAgent.tsx").read_text(encoding="utf-8")
    api = (ROOT / "frontend/src/api/guide.ts").read_text(encoding="utf-8")

    assert "Related on PoliticsGram" in component
    assert "links: response.links" in component
    assert "handleAction({ type: \"navigate\", path: link.path" in component
    assert "export interface GuideLink" in api
    assert "links: GuideLink[]" in api
    assert "message.text.slice(0, 2000)" in component
    assert "guideErrorMessage(payload)" in api
