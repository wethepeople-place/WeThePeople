from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
NAV = (ROOT / "frontend" / "src" / "components" / "CivicJourneyNav.tsx").read_text(encoding="utf-8")
TOP_NAV = (ROOT / "frontend" / "src" / "components" / "SectorHeader.tsx").read_text(encoding="utf-8")
PANEL = (ROOT / "frontend" / "src" / "components" / "RepresentativeActPanel.tsx").read_text(encoding="utf-8")
HUB = (ROOT / "frontend" / "src" / "pages" / "ActHubPage.tsx").read_text(encoding="utf-8")
PETITIONS = (ROOT / "frontend" / "src" / "components" / "CommunityPetitions.tsx").read_text(encoding="utf-8")
ISSUE_ACTIONS = (ROOT / "frontend" / "src" / "components" / "IssueActionStrip.tsx").read_text(encoding="utf-8")
DISCUSSION = (ROOT / "frontend" / "src" / "pages" / "DiscussionDetailPage.tsx").read_text(encoding="utf-8")
ROUTES = (ROOT / "frontend" / "scripts" / "generate-spa-routes.mjs").read_text(encoding="utf-8")


def test_act_has_navigation_and_static_deep_link_delivery():
    assert '<Route path="/act" element={<><PoliticsSectorHeader /><ActHubPage /></>} />' in APP
    assert '<Route path="/jobs" element={<><PoliticsSectorHeader /><JobsPage /></>} />' in APP
    assert "{ label: 'ACT', to: '/act' }" in TOP_NAV
    assert "{ label: 'ACT', to: '/act' }" not in NAV
    assert "await writeRoute(['act'], indexHtml)" in ROUTES
    assert "target_type=video" in ISSUE_ACTIONS and "target_type=issue" in ISSUE_ACTIONS
    assert "ACT on this conversation" in DISCUSSION


def test_act_contact_is_deliberate_private_and_never_auto_sends():
    for anchor in (
        "never sends messages or places calls for you",
        "Copy message",
        "Send official message",
        "Request a meeting",
        'target="_blank"',
        "I submitted it myself",
        "Receipts are private by default",
    ):
        assert anchor in PANEL
    assert "mailto:" not in PANEL
    assert "private_note: message" not in PANEL


def test_act_hub_exposes_truthful_voting_and_representative_tools():
    for anchor in (
        'aria-label="Your two-step action path"',
        "Find officials",
        "Plan my vote",
        "nothing is sent without your say",
        "<CommunityPetitions />",
    ):
        assert anchor in HUB
    for anchor in (
        "Community petitions",
        "Create petition",
        "Find an existing petition",
        "Name one clear action.",
    ):
        assert anchor in PETITIONS
    assert 'src="/elections?embed=1"' in HUB
    assert 'src="/politics/find-rep?embed=1&local=1"' in HUB
    assert HUB.index('href="#act-option-reps"') < HUB.index('href="#act-option-vote"')
    assert ">Find everyone who represents me</h2>" not in HUB
    assert ">See my next election</h2>" not in HUB
    assert "Join lawsuit" not in HUB
    assert "RSVP privately" not in HUB


