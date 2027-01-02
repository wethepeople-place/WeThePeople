"""Public route descriptions for AI Brain. Never read private page content."""
import re
from typing import NamedTuple


class Page(NamedTuple):
    name: str
    purpose: str
    first: str
    next_step: str


def current_path(value: object) -> str:
    # Older clients include search parameters, including password reset tokens.
    if not isinstance(value, str):
        return ""
    path = value.split("?", 1)[0].split("#", 1)[0]
    if not re.fullmatch(r"/[a-zA-Z0-9._/-]{0,159}", path) or "//" in path or ".." in path:
        return ""
    return path.rstrip("/") or "/"


_PAGES = {
    "/": Page("home feed", "It brings together community posts, videos and updates from government records.",
              "Pick a post about an issue you care about.", "Check who posted it and follow any source links before sharing it."),
    "/watch/:id": Page("post viewer", "This opens a particular post or video in the feed.",
                       "Read the caption and check who posted it.", "Look for a source link or open the discussion to see other perspectives."),
    "/agenda": Page("People’s Agenda", "It groups public issues so you can explore priorities and proposals.",
                    "Choose a topic you care about.", "Open the issue and compare the proposed solutions."),
    "/agenda/proposals/:id": Page("agenda proposal", "Someone has proposed a topic for the community agenda.",
                                  "Read what the proposal asks for.", "Consider who would be affected and what evidence supports the proposal."),
    "/issues/:id": Page("issue page", "It brings together evidence and possible actions around one public issue.",
                        "Read the overview to see what is at stake.", "Compare the evidence behind the proposed solutions."),
    "/politics/bill/:id": Page("bill page", "A bill is a proposed law. This record tracks its progress through Congress.",
                               "Read the summary and check the latest action.", "Check the sponsor and any recorded votes before contacting your representative."),
    "/politics/legislation": Page("legislation tracker", "It lists bills and their progress through Congress.",
                                  "Search for a topic or bill number.", "Open a bill to see its summary, sponsor and latest action."),
    "/politics/people": Page("public officials directory", "This is where you can look up elected officials.",
                             "Search for an official by name.", "Open a profile to check votes and sponsored bills."),
    "/politics/people/:id": Page("public official’s profile", "It brings together records about one official.",
                                 "Check the office and district first.", "Compare their recorded votes with their public commitments."),
    "/politics/find-rep": Page("representative lookup", "It helps identify the officials who represent your area.",
                               "Enter your location in the page’s lookup form.", "Check the district before choosing an office to contact."),
    "/promises": Page("promise tracker", "It collects public commitments by candidate.",
                      "Choose a candidate.", "Open a commitment and compare the original statement with the evidence."),
    "/promises/:id": Page("candidate’s promises", "These are commitments attributed to one candidate.",
                          "Choose a promise that matters to you.", "Check its original source and the evidence for its status."),
    "/promises/:id/:id": Page("promise record", "It tracks one commitment and the evidence about its outcome.",
                              "Read the original statement.", "Compare it with the recorded outcome and supporting sources."),
    "/influence/network": Page("influence network", "It maps documented connections between public officials, organizations and money.",
                               "Choose a person or organization.", "Inspect the records behind a connection before drawing conclusions."),
    "/act": Page("action hub", "It brings together ways to participate in civic decisions.",
                 "Choose a goal, like contacting a representative.", "Review the details before sending anything."),
    "/politics": Page("politics dashboard", "It connects officials, legislation and government activity.",
                      "Choose an official or a bill.", "Check the latest recorded action and its date."),
    "/politics/vote/:id": Page("vote record", "This records a vote on a specific question.",
                               "Check the question and result.", "Look up how your representative voted."),
    "/influence": Page("influence dashboard", "It connects financial records with political activity.",
                       "Start with an organization or public official.", "Compare the dates and sources of the records."),
    "/influence/money-flow": Page("money flow page", "It traces reported political spending between organizations and recipients.",
                                  "Choose a connection to explore.", "Check the amount, date and source of the payment."),
    "/forecasts": Page("community forecasts page", "People share predictions about public events.",
                       "Choose a question and read when it closes.", "Check what evidence will determine the result."),
    "/elections": Page("elections page", "It helps you explore races and prepare to vote.",
                       "Start with your state.", "Check election dates and requirements with your official election office."),
    "/act/petitions": Page("petitions page", "People use petitions to ask for a specific change.",
                           "Choose a petition and read its request.", "Check who can make that change before deciding whether to sign."),
    "/members/:id": Page("member profile", "This page represents one member of the community.",
                         "Check the member’s name and profile information.", "Review their public activity for more context."),
    "/login": Page("sign-in page", "This is where you access your account.",
                   "Use the sign-in form on the page.", "Keep passwords and verification codes out of this chat."),
    "/reset-password": Page("password reset page", "This page lets you choose a new password.",
                            "Use the reset form on the page.", "Keep your reset link and password private."),
    "/jobs": Page("federal jobs directory", "It helps you find federal job openings.",
                  "Search by role or location.", "Read the official USAJOBS listing for requirements and deadlines."),
    "/messages": Page("messages page", "This is your private inbox. AI Brain cannot read your conversations.",
                      "Choose a conversation to see its history.", "Check the recipient before sending a reply."),
    "/account": Page("account page", "This is where you manage your profile and settings.",
                     "Choose the setting you want to change.", "Review any changes before saving."),
    "/saved": Page("saved items page", "It collects content you saved for later.",
                   "Choose a saved item.", "Open the original to check for updates."),
    "/search": Page("search page", "It helps you find records and content across PoliticsGram.",
                    "Try a name, topic or bill number.", "Open a result and check its source."),
}
_PAGES["/influence/network/:id/:id"] = _PAGES["/influence/network"]


def describe_page(path: str) -> Page | None:
    if path in _PAGES:
        return _PAGES[path]
    parts = path.split("/")
    if len(parts) == 3 and parts[1] in {
        "finance", "health", "technology", "energy", "defense", "transportation",
        "chemicals", "agriculture", "education", "telecom",
    }:
        return Page(f"{parts[1]} sector page", "It organizes public records about this industry.",
                    "Check the company or institution named in the record.",
                    "Compare the dates and sources before drawing conclusions.")
    for i in range(len(parts) - 1, 1, -1):
        parts[i] = ":id"
        match = _PAGES.get("/".join(parts))
        if match:
            return match
    return None


def page_shortcut(question: str, path: str) -> dict | None:
    """Match only page orientation requests. Leave substantive questions to the data tools."""
    page = describe_page(path)
    if not page:
        return None
    prompt = question.casefold().strip(" .?!")
    intro = f"You’re on the PoliticsGram {page.name}."
    if prompt in {"explain what i am looking at on this page in simple terms", "explain this page",
                  "what page am i on", "what is this page"}:
        lines = [intro, page.purpose, page.first]
    elif prompt == "help me use this page. what should i do first":
        lines = [intro, page.first, page.next_step]
    elif prompt == "what can i do next from this page":
        lines = [page.first, page.next_step]
    else:
        return None
    return {"answer": "\n".join(lines)}
