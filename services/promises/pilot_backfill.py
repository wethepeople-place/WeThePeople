"""Official-site promise extraction pilot.

This module intentionally stops at a review artifact.  It never inserts or
updates rows in the public ``promises`` table.  A later, explicit approval
step can consume the reviewed artifact.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Sequence
from urllib.parse import urljoin, urlparse, urldefrag
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup


CONGRESS_LEGISLATORS_URL = (
    "https://unitedstates.github.io/congress-legislators/legislators-current.json"
)
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
USER_AGENT = "WeThePeople Promise Research/1.0 (+https://wethepeople.place)"
READER_PREFIX = "https://r.jina.ai/"
READER_MIN_INTERVAL_SECONDS = 3.2
READER_TIMEOUT_SECONDS = 25

SUPPORTED_TYPES = {"official_policy_commitment", "specific_promise"}
DEFAULT_CATEGORIES = {
    "agriculture",
    "budget",
    "civil_rights",
    "criminal_justice",
    "defense",
    "economy",
    "education",
    "energy",
    "environment",
    "ethics",
    "foreign_policy",
    "government_reform",
    "healthcare",
    "housing",
    "immigration",
    "infrastructure",
    "labor",
    "national_security",
    "public_safety",
    "rural_development",
    "social_security",
    "technology",
    "transportation",
    "veterans",
    "other",
}


@dataclass(frozen=True)
class PilotCandidate:
    bioguide_id: str
    display_name: str
    person_id: str | None = None


@dataclass(frozen=True)
class SourceDocument:
    url: str
    title: str
    text: str
    content_hash: str
    retrieval_method: str = "direct"

    @property
    def word_count(self) -> int:
        return len(self.text.split())


PILOT_CANDIDATES: tuple[PilotCandidate, ...] = (
    PilotCandidate("S001150", "Adam B. Schiff", "adam_b_schiff"),
    PilotCandidate("C001035", "Susan M. Collins", "susan_m_collins"),
    PilotCandidate("W000790", "Raphael G. Warnock", "raphael_g_warnock"),
    PilotCandidate("L000599", "Michael Lawler", "michael_lawler"),
    PilotCandidate("R000606", "Jamie Raskin", "jamie_raskin"),
)

# A balanced, review-only expansion batch.  Every added member had zero
# published promises when selected on 2026-12-05.  The first five entries are
# the original pilot so comparisons across runs remain possible.
REVIEW_BATCH_CANDIDATES: tuple[PilotCandidate, ...] = PILOT_CANDIDATES + (
    PilotCandidate("S000033", "Bernard Sanders", "bernard_sanders"),
    PilotCandidate("B001288", "Cory A. Booker", "cory_a_booker"),
    PilotCandidate("M001153", "Lisa Murkowski", "lisa_murkowski"),
    PilotCandidate("S001184", "Tim Scott", "tim_scott"),
    PilotCandidate("G000574", "Ruben Gallego", "ruben_gallego"),
    PilotCandidate("J000294", "Hakeem S. Jeffries", "hakeem_s_jeffries"),
    PilotCandidate("O000173", "Ilhan Omar", "ilhan_omar"),
    PilotCandidate("M000194", "Nancy Mace", "nancy_mace"),
    PilotCandidate("D000032", "Byron Donalds", "byron_donalds"),
    PilotCandidate("F000466", "Brian K. Fitzpatrick", "brian_k_fitzpatrick"),
    PilotCandidate("J000298", "Pramila Jayapal", "pramila_jayapal"),
    PilotCandidate("K000394", "Andy Kim", "andy_kim"),
    PilotCandidate("B001230", "Tammy Baldwin", "tammy_baldwin"),
    PilotCandidate("L000577", "Mike Lee", "mike_lee"),
    PilotCandidate("S001217", "Rick Scott", "rick_scott"),
    PilotCandidate("K000377", "Mark Kelly", "mark_kelly"),
    PilotCandidate("P000145", "Alex Padilla", "alex_padilla"),
    PilotCandidate("G000600", "Marie Gluesenkamp Perez", "marie_gluesenkamp_perez"),
    PilotCandidate("R000614", "Chip Roy", "chip_roy"),
    PilotCandidate("M001184", "Thomas Massie", "thomas_massie"),
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def normalize_for_match(value: str) -> str:
    value = normalize_space(value).lower()
    return re.sub(r"[^a-z0-9 ]+", "", value)


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize_space(text).encode("utf-8")).hexdigest()


def _member_name(member: dict) -> str:
    name = member.get("name") or {}
    if name.get("official_full"):
        return normalize_space(name["official_full"])
    return normalize_space(
        " ".join(
            str(name.get(key) or "")
            for key in ("first", "middle", "last", "suffix")
        )
    )


def load_current_members(session: requests.Session) -> dict[str, dict]:
    response = session.get(CONGRESS_LEGISLATORS_URL, timeout=45)
    response.raise_for_status()
    members = response.json()
    return {
        str(member.get("id", {}).get("bioguide") or "").upper(): member
        for member in members
        if member.get("id", {}).get("bioguide")
    }


def official_url_for(member: dict) -> str | None:
    terms = member.get("terms") or []
    for term in reversed(terms):
        if term.get("url"):
            return str(term["url"]).strip()
    return None


def _same_official_host(candidate_url: str, official_url: str) -> bool:
    candidate = (urlparse(candidate_url).hostname or "").lower()
    official = (urlparse(official_url).hostname or "").lower()
    if not candidate or not official:
        return False
    return candidate == official or candidate.endswith("." + official) or official.endswith("." + candidate)


def _candidate_link_score(label: str, url: str) -> int:
    haystack = f"{label} {urlparse(url).path}".lower().replace("-", " ").replace("_", " ")
    if any(
        word in haystack
        for word in (
            "contact",
            "privacy",
            "subscribe",
            "newsletter",
            "event",
            "internship",
            "press release",
            "press releases",
            "newsroom",
            "news",
            "votes and legislation",
        )
    ):
        return -100
    weights = (
        ("issues", 100),
        ("issue", 100),
        ("priorities", 95),
        ("policy", 90),
        ("what i believe", 90),
        ("legislative agenda", 85),
        ("key issues", 85),
    )
    return max((score for keyword, score in weights if keyword in haystack), default=0)


def _extract_links(html: str, page_url: str, official_url: str) -> list[tuple[int, str]]:
    soup = BeautifulSoup(html, "html.parser")
    scored: dict[str, int] = {}
    for anchor in soup.find_all("a", href=True):
        href = str(anchor.get("href") or "").strip()
        if not href or href.startswith(("mailto:", "tel:", "javascript:")):
            continue
        absolute = urldefrag(urljoin(page_url, href))[0]
        if not absolute.startswith(("http://", "https://")):
            continue
        if not _same_official_host(absolute, official_url):
            continue
        score = _candidate_link_score(anchor.get_text(" ", strip=True), absolute)
        if score > 0:
            scored[absolute] = max(score, scored.get(absolute, 0))
    return sorted(((score, url) for url, score in scored.items()), key=lambda item: (-item[0], item[1]))


def _clean_document(html_text: str, url: str) -> SourceDocument | None:
    soup = BeautifulSoup(html_text, "html.parser")
    title = normalize_space(soup.title.get_text(" ", strip=True) if soup.title else "")
    for element in soup.select("script, style, noscript, svg, form, nav, header, footer, aside"):
        element.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    text = normalize_space(root.get_text(" ", strip=True))
    if len(text.split()) < 80:
        return None
    text = text[:30_000]
    return SourceDocument(url=url, title=title, text=text, content_hash=content_hash(text))


def _extract_reader_links(markdown: str, page_url: str, official_url: str) -> list[tuple[int, str]]:
    scored: dict[str, int] = {}
    for label, href in re.findall(r"\[([^\]]+)\]\(([^)\s]+)", markdown):
        absolute = urldefrag(urljoin(page_url, html.unescape(href)))[0]
        if not absolute.startswith(("http://", "https://")):
            continue
        if not _same_official_host(absolute, official_url):
            continue
        score = _candidate_link_score(label, absolute)
        if score > 0:
            scored[absolute] = max(score, scored.get(absolute, 0))
    return sorted(((score, url) for url, score in scored.items()), key=lambda item: (-item[0], item[1]))


def _clean_reader_document(markdown: str, url: str) -> SourceDocument | None:
    title_match = re.search(r"^Title:\s*(.+)$", markdown, flags=re.MULTILINE)
    title = normalize_space(title_match.group(1) if title_match else "")
    marker = "Markdown Content:"
    body = markdown.split(marker, 1)[1] if marker in markdown else markdown
    body = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", body)
    body = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", body)
    body = re.sub(r"(?m)^\s{0,3}#{1,6}\s*", "", body)
    body = re.sub(r"[|*_~`>]+", " ", body)
    text = normalize_space(body)
    if len(text.split()) < 80:
        return None
    text = text[:30_000]
    return SourceDocument(
        url=url,
        title=title,
        text=text,
        content_hash=content_hash(text),
        retrieval_method="reader_proxy",
    )


class OfficialSiteCrawler:
    def __init__(
        self,
        session: requests.Session | None = None,
        *,
        delay_seconds: float = 1.0,
        fetcher: Callable[[str], str] | None = None,
        reader_min_interval_seconds: float = READER_MIN_INTERVAL_SECONDS,
    ) -> None:
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})
        self.delay_seconds = max(0.0, delay_seconds)
        self.fetcher = fetcher
        self.reader_min_interval_seconds = max(0.0, reader_min_interval_seconds)
        self._last_reader_request_at = 0.0
        self._robots: dict[str, RobotFileParser] = {}

    def _allowed(self, url: str) -> bool:
        if self.fetcher:
            return True
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots:
            robots_url = urljoin(origin, "/robots.txt")
            parser = RobotFileParser(robots_url)
            try:
                # RobotFileParser.read() uses Python's default urllib user
                # agent. Several Senate CDNs reject that agent with 403,
                # which RobotFileParser interprets as a site-wide disallow.
                # Fetch with our transparent project user agent instead, then
                # let RobotFileParser evaluate the returned rules.
                response = self.session.get(robots_url, timeout=15)
                if 400 <= response.status_code < 500:
                    # RFC 9309 section 2.3.1.3 defines 4xx robots responses
                    # as unavailable and permits access to other resources.
                    parser.allow_all = True
                else:
                    response.raise_for_status()
                    parser.parse(response.text.splitlines())
            except Exception:
                # RFC 9309 section 2.3.1.4 requires complete disallow when
                # robots.txt is unreachable because of server/network errors.
                parser.disallow_all = True
            self._robots[origin] = parser
        try:
            return self._robots[origin].can_fetch(USER_AGENT, url)
        except Exception:
            return True

    def _fetch(self, url: str) -> str:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        if self.fetcher:
            return self.fetcher(url)
        response = self.session.get(url, timeout=30, allow_redirects=True)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "html" not in content_type.lower():
            raise ValueError(f"not an HTML page: {url}")
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        return response.text

    @staticmethod
    def _reader_eligible(exc: Exception) -> bool:
        response = getattr(exc, "response", None)
        return isinstance(exc, requests.HTTPError) and getattr(response, "status_code", None) in {
            401,
            403,
            429,
        }

    def _fetch_reader(self, source_url: str) -> str:
        if self.fetcher:
            raise ValueError("reader fallback is disabled for injected fetchers")
        elapsed = time.monotonic() - self._last_reader_request_at
        wait_seconds = self.reader_min_interval_seconds - elapsed
        if wait_seconds > 0:
            time.sleep(wait_seconds)
        response = self.session.get(
            f"{READER_PREFIX}{source_url}",
            timeout=READER_TIMEOUT_SECONDS,
            allow_redirects=True,
            headers={"Accept": "text/plain"},
        )
        self._last_reader_request_at = time.monotonic()
        response.raise_for_status()
        return response.text

    def _fetch_page(self, url: str) -> tuple[str, str]:
        try:
            return self._fetch(url), "html"
        except Exception as exc:
            if not self._reader_eligible(exc):
                raise
            return self._fetch_reader(url), "reader"

    def _sitemap_candidates(self, official_url: str) -> list[str]:
        sitemap_queue = [urljoin(official_url, "/sitemap.xml")]
        visited: set[str] = set()
        candidates: dict[str, int] = {}

        while sitemap_queue and len(visited) < 8:
            sitemap_url = sitemap_queue.pop(0)
            if sitemap_url in visited:
                continue
            visited.add(sitemap_url)
            try:
                if self.fetcher:
                    sitemap_text = self.fetcher(sitemap_url)
                else:
                    response = self.session.get(sitemap_url, timeout=30, allow_redirects=True)
                    if response.status_code in {401, 403, 429}:
                        sitemap_text = self._fetch_reader(sitemap_url)
                    else:
                        response.raise_for_status()
                        sitemap_text = response.text
            except Exception:
                continue

            locations = [
                html.unescape(value.strip())
                for value in re.findall(r"<loc>\s*(.*?)\s*</loc>", sitemap_text, flags=re.IGNORECASE)
            ]
            for location in locations:
                if not _same_official_host(location, official_url):
                    continue
                if urlparse(location).path.lower().endswith(".xml"):
                    if location not in visited and location not in sitemap_queue:
                        sitemap_queue.append(location)
                    continue
                score = _candidate_link_score("", location)
                if score > 0:
                    candidates[location] = max(score, candidates.get(location, 0))

        return [
            url
            for url, _ in sorted(candidates.items(), key=lambda item: (-item[1], item[0]))
        ]

    def crawl(self, official_url: str, *, max_pages: int = 6) -> tuple[list[SourceDocument], list[dict]]:
        documents: list[SourceDocument] = []
        failures: list[dict] = []
        visited: set[str] = set()

        try:
            home_body, home_kind = self._fetch_page(official_url)
        except Exception as exc:
            return [], [{"url": official_url, "error": str(exc)[:300]}]

        home_links = (
            _extract_reader_links(home_body, official_url, official_url)
            if home_kind == "reader"
            else _extract_links(home_body, official_url, official_url)
        )
        queue = [url for _, url in home_links]
        if not queue:
            queue.extend(self._sitemap_candidates(official_url))
        # Do not extract commitments from a general homepage unless it is itself
        # labelled as an issues/priorities page.
        if _candidate_link_score("", official_url) > 0:
            queue.insert(0, official_url)

        while queue and len(documents) < max_pages:
            url = queue.pop(0)
            if url in visited:
                continue
            visited.add(url)
            try:
                if url == official_url:
                    body, kind = home_body, home_kind
                else:
                    body, kind = self._fetch_page(url)
                document = (
                    _clean_reader_document(body, url)
                    if kind == "reader"
                    else _clean_document(body, url)
                )
                if document:
                    documents.append(document)
                # Issue index pages often link to the useful topic pages.
                child_links = (
                    _extract_reader_links(body, url, official_url)
                    if kind == "reader"
                    else _extract_links(body, url, official_url)
                )
                for _, child in child_links:
                    if child not in visited and child not in queue:
                        queue.append(child)
            except Exception as exc:
                failures.append({"url": url, "error": str(exc)[:300]})

        return documents, failures


def _source_bundle(candidate: PilotCandidate, documents: Sequence[SourceDocument]) -> str:
    chunks = []
    for index, document in enumerate(documents, start=1):
        chunks.append(
            f"SOURCE {index}\nURL: {document.url}\nTITLE: {document.title}\nTEXT:\n{document.text}"
        )
    return (
        f"PERSON: {candidate.display_name}\n"
        "Extract no more than 8 distinct current commitments from the official sources below.\n\n"
        + "\n\n---\n\n".join(chunks)
    )


PROMPT = """You are extracting public policy commitments for a nonpartisan civic record.

Rules:
- Use only statements supported directly by the supplied official website text.
- Do not infer a commitment from biography, past accomplishments, criticism, news, votes, or bill sponsorship.
- A broad support/oppose statement is an official_policy_commitment.
- A future action or outcome with a concrete verb is a specific_promise.
- Copy a short supporting_quote exactly from the source text. Never paraphrase the quote.
- Set measurable true only when an observable action or outcome could determine follow-through.
- Do not decide whether anything is kept or broken.
- Prefer 3-8 substantive, non-duplicative commitments. Return fewer when the evidence is weak.
"""


def extract_with_openrouter(
    candidate: PilotCandidate,
    documents: Sequence[SourceDocument],
    *,
    api_key: str,
    model: str = "openai/gpt-4.1-mini",
    session: requests.Session | None = None,
) -> list[dict]:
    if not api_key.strip():
        raise ValueError("OPENROUTER_API_KEY is required")
    client = session or requests.Session()
    schema = {
        "name": "promise_commitments",
        "strict": True,
        "schema": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "commitments": {
                    "type": "array",
                    "maxItems": 8,
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "title": {"type": "string"},
                            "summary": {"type": "string"},
                            "category": {"type": "string"},
                            "commitment_type": {"type": "string", "enum": sorted(SUPPORTED_TYPES)},
                            "measurable": {"type": "boolean"},
                            "source_url": {"type": "string"},
                            "supporting_quote": {"type": "string"},
                            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        },
                        "required": [
                            "title", "summary", "category", "commitment_type", "measurable",
                            "source_url", "supporting_quote", "confidence",
                        ],
                    },
                }
            },
            "required": ["commitments"],
        },
    }
    response = client.post(
        OPENROUTER_URL,
        timeout=90,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://wethepeople.place",
            "X-Title": "WeThePeople Promise Research",
        },
        json={
            "model": model,
            "temperature": 0,
            "max_completion_tokens": 3500,
            "response_format": {"type": "json_schema", "json_schema": schema},
            "messages": [
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": _source_bundle(candidate, documents)},
            ],
        },
    )
    response.raise_for_status()
    payload = response.json()
    raw = payload["choices"][0]["message"]["content"]
    if isinstance(raw, list):
        raw = "".join(part.get("text", "") for part in raw if isinstance(part, dict))
    raw = str(raw).strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.IGNORECASE)
    parsed = json.loads(raw)
    return list(parsed.get("commitments") or [])


def _title_tokens(title: str) -> set[str]:
    return {
        token
        for token in normalize_for_match(title).split()
        if len(token) > 2 and token not in {"and", "the", "for", "with", "from"}
    }


def _is_duplicate(candidate: dict, accepted: Sequence[dict]) -> bool:
    tokens = _title_tokens(candidate.get("title", ""))
    if not tokens:
        return True
    for existing in accepted:
        other = _title_tokens(existing.get("title", ""))
        union = tokens | other
        if union and len(tokens & other) / len(union) >= 0.72:
            return True
    return False


COMMITMENT_SIGNAL = re.compile(
    r"\b(?:will|would|continue(?:s|d|ing)?\s+to|"
    r"(?:top|highest|key)\s+priorit(?:y|ies)|prioritiz(?:e|es|ing)|"
    r"remain(?:s|ed|ing)?\s+committed|committed\s+to|"
    r"(?:i|we)\s+(?:strongly\s+)?(?:support|oppose|believe|advocate)|"
    r"(?:i|we)\s+(?:am|are)\s+(?:fighting|working|planning)\s+to|"
    r"fight(?:s|ing)?\s+to|work(?:s|ing)?\s+to|"
    r"must|need(?:s)?\s+to|should|plan(?:s|ning)?\s+to|goal\s+is)\b",
    re.IGNORECASE,
)


BOILERPLATE_ONLY = re.compile(
    r"^.{0,100}for more information concerning (?:my |our )?work and views",
    re.IGNORECASE,
)


def validate_commitments(raw: Iterable[dict], documents: Sequence[SourceDocument]) -> tuple[list[dict], list[dict]]:
    by_url = {document.url: document for document in documents}
    accepted: list[dict] = []
    rejected: list[dict] = []

    for item in raw:
        reason = None
        if not isinstance(item, dict):
            reason = "not_an_object"
        else:
            title = normalize_space(str(item.get("title") or ""))
            summary = normalize_space(str(item.get("summary") or ""))
            quote = normalize_space(str(item.get("supporting_quote") or ""))
            source_url = str(item.get("source_url") or "").strip()
            commitment_type = str(item.get("commitment_type") or "")
            try:
                confidence = float(item.get("confidence"))
            except (TypeError, ValueError):
                confidence = 0.0

            document = by_url.get(source_url)
            if not title or len(title) > 180:
                reason = "invalid_title"
            elif not summary or len(summary) > 700:
                reason = "invalid_summary"
            elif commitment_type not in SUPPORTED_TYPES:
                reason = "invalid_commitment_type"
            elif confidence < 0.82:
                reason = "low_confidence"
            elif document is None:
                reason = "unknown_source_url"
            elif not quote or normalize_for_match(quote) not in normalize_for_match(document.text):
                reason = "supporting_quote_not_found"
            elif BOILERPLATE_ONLY.search(quote):
                reason = "boilerplate_not_commitment"
            elif not COMMITMENT_SIGNAL.search(quote):
                reason = "no_commitment_signal"
            elif _is_duplicate({"title": title}, accepted):
                reason = "duplicate"

            if reason:
                rejected.append({"reason": reason, "item": item})
                continue

            category = normalize_for_match(str(item.get("category") or "other")).replace(" ", "_")
            if category not in DEFAULT_CATEGORIES:
                category = "other"
            accepted.append(
                {
                    "title": title,
                    "summary": summary,
                    "category": category,
                    "commitment_type": commitment_type,
                    "measurable": bool(item.get("measurable")),
                    "source_url": source_url,
                    "supporting_quote": quote[:500],
                    "confidence": round(confidence, 3),
                    "review_status": "needs_review",
                }
            )

    return accepted, rejected


def build_review_artifact(
    candidates: Sequence[PilotCandidate],
    *,
    current_members: dict[str, dict],
    crawler: OfficialSiteCrawler,
    extractor: Callable[[PilotCandidate, Sequence[SourceDocument]], list[dict]],
    model: str,
    max_pages: int = 6,
) -> dict:
    results = []
    for candidate in candidates:
        member = current_members.get(candidate.bioguide_id.upper())
        official_url = official_url_for(member or {})
        if not member or not official_url:
            results.append(
                {
                    **asdict(candidate),
                    "status": "source_not_found",
                    "official_url": official_url,
                    "pages": [],
                    "commitments": [],
                    "rejected": [],
                    "failures": [],
                }
            )
            continue

        documents, failures = crawler.crawl(official_url, max_pages=max_pages)
        raw = extractor(candidate, documents) if documents else []
        accepted, rejected = validate_commitments(raw, documents)
        results.append(
            {
                **asdict(candidate),
                "directory_name": _member_name(member),
                "status": "needs_review" if accepted else "no_supported_commitments",
                "official_url": official_url,
                "pages": [
                    {
                        "url": document.url,
                        "title": document.title,
                        "content_hash": document.content_hash,
                        "word_count": document.word_count,
                        "retrieval_method": document.retrieval_method,
                    }
                    for document in documents
                ],
                "commitments": accepted,
                "rejected": rejected,
                "failures": failures,
            }
        )

    return {
        "schema_version": 1,
        "mode": "review_only",
        "generated_at": utc_now(),
        "model": model,
        "candidate_count": len(candidates),
        "commitment_count": sum(len(result["commitments"]) for result in results),
        "candidates": results,
    }


def write_review_artifact(artifact: dict, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


