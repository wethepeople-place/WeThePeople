"""Sourced Discuss feed plus bounded authenticated safety actions."""

from datetime import datetime, timezone
import base64
import binascii
import json
from io import BytesIO
from functools import lru_cache
from typing import Literal, Optional
from urllib.parse import parse_qs, unquote, urljoin, urlparse
import re
import requests
import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Request, Response, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy import String, and_, case, cast, func, inspect as sqlalchemy_inspect, literal, or_, select, union_all
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, joinedload, selectinload

from models.auth_models import User
from models.creator_video_models import CreatorVideoUpload
from models.database import Bill, get_db
from models.social_models import (
    DiscussionAttachment,
    DiscussionBookmark,
    DiscussionBlock,
    DiscussionFollow,
    DiscussionImage,
    DiscussionPost,
    DiscussionReaction,
    DiscussionReply,
    DiscussionReplyBookmark,
    DiscussionReport,
    DiscussionVideoLink,
    DiscussionVideoSummary,
)
from models.issue_models import Issue, Video, VideoIssue
from routers.issues import _source
from routers.issues import list_issue_agenda
from routers.videos import _interaction_state as _video_interaction_state
from routers.videos import _query as _video_query
from routers.videos import _serialize as _serialize_video
from routers.videos import cache_community_video_poster, _fetch_provider_poster, PROVIDER_LABELS
from services.link_descriptions import describe_link
from models.response_schemas import IssueSource
from services.reddit_preview import reddit_preview
from services.discussion_links import primary_url, reddit_post, url_key
from services.jwt_auth import get_current_user, get_optional_user
from services.rbac import require_role
from services.rate_limit_store import check_rate_limit
from services.social_link_classifier import confidence_for, fetch_social_metadata, rank_agenda_issues
from services.content_moderation import moderate_discussion_record
from services.video_summaries import _webshare_proxy_url, summarize_discussion_video, summarize_uploaded_video

router = APIRouter(prefix="/discussions", tags=["discussions"])

REPLY_LIMIT = 10
REPORT_LIMIT = 5
BLOCK_LIMIT = 10
POST_LIMIT = 5
ENGAGEMENT_LIMIT = 30
LINK_SUGGEST_LIMIT = 20
IMAGE_MAX_INPUT_BYTES = 8 * 1024 * 1024
IMAGE_MAX_STORED_BYTES = 5 * 1024 * 1024
IMAGE_MAX_PIXELS = 25_000_000
IMAGE_MAX_EDGE = 4096
VIDEO_FALLBACK_MAX_BYTES = 100 * 1024 * 1024
VIDEO_FALLBACK_CONTENT_TYPES = {
    "video/mp4", "video/webm", "video/quicktime",
    "audio/mpeg", "audio/mp4", "audio/wav", "audio/x-wav",
}
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TIKTOK_ID = re.compile(r"^[0-9]{10,25}$")
TIKTOK_DIRECT_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com"}
TIKTOK_SHORT_HOSTS = {"vm.tiktok.com", "vt.tiktok.com"}
FACEBOOK_ID = re.compile(r"^[A-Za-z0-9_-]{5,100}$")
FACEBOOK_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com"}
KNOWN_FACEBOOK_SHARE_VIDEOS = {
    "1F74VrrQ7k": "4568169360103777",
    "1ALhfU2adW": "1343584474559942",
    "1JZJM1kpfQ": "1381393410775584",
    "1HGnBXSUdL": "1729816401824095",
}
INSTAGRAM_ID = re.compile(r"^[A-Za-z0-9_-]{5,64}$")
INSTAGRAM_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
X_STATUS_ID = re.compile(r"^[0-9]{5,30}$")
DEMO_EMAIL_PREFIX = "demo.discussion."


class ReplyCreate(BaseModel):
    body: str = Field(default="", max_length=10000)
    parent_reply_id: Optional[int] = None
    image_base64: Optional[str] = Field(default=None, min_length=1, max_length=12_000_000)
    image_content_type: Optional[Literal["image/jpeg", "image/png", "image/webp"]] = None
    image_alt_text: str = Field(default="", max_length=500)

    @field_validator("body")
    @classmethod
    def body_must_have_text(cls, value: str) -> str:
        value = value.strip()
        return value


class ReportCreate(BaseModel):
    target_type: Literal["post", "reply", "user"]
    target_id: int
    reason: str = Field(min_length=1, max_length=100)
    details: Optional[str] = Field(default=None, max_length=2000)


class DiscussionCreate(BaseModel):
    body: str = Field(default="", max_length=10000)
    video_url: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    link_url: Optional[str] = Field(default=None, min_length=1, max_length=1000)
    issue_slug: Optional[str] = Field(default=None, min_length=1, max_length=100)

    @field_validator("body")
    @classmethod
    def body_must_have_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            return ""
        return value


class DiscussionUpdate(BaseModel):
    body: str = Field(min_length=1, max_length=10000)
    issue_slug: Optional[str] = Field(default=None, min_length=1, max_length=100)

    @field_validator("body")
    @classmethod
    def body_must_have_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Post text must contain text")
        return value


class ImageDiscussionCreate(BaseModel):
    body: str = Field(default="", max_length=10000)
    issue_slug: str = Field(min_length=1, max_length=100)
    alt_text: str = Field(default="", max_length=500)
    content_type: Literal["image/jpeg", "image/png", "image/webp"]
    image_base64: str = Field(min_length=1, max_length=12_000_000)


class LinkSuggestionRequest(BaseModel):
    describe: bool = False
    video_url: str = Field(min_length=1, max_length=1000)


class LinkSuggestionItem(BaseModel):
    slug: str
    title: str
    score: int


class LinkSuggestionResponse(BaseModel):
    description: Optional[str] = None
    provider: Literal["youtube", "tiktok", "facebook", "instagram"]
    canonical_url: str
    suggested_issue: Optional[LinkSuggestionItem]
    alternatives: list[LinkSuggestionItem]
    confidence: Literal["low", "medium", "high"]
    metadata_available: bool


class VideoCommentCreate(BaseModel):
    body: str = Field(default="", max_length=10000)
    image_base64: Optional[str] = Field(default=None, min_length=1, max_length=12_000_000)
    image_content_type: Optional[Literal["image/jpeg", "image/png", "image/webp"]] = None
    image_alt_text: str = Field(default="", max_length=500)

    @field_validator("body")
    @classmethod
    def body_must_have_text(cls, value: str) -> str:
        value = value.strip()
        return value


class DiscussionVideoLinkItem(BaseModel):
    provider: Literal["youtube", "tiktok", "facebook", "instagram"]
    provider_video_id: str
    canonical_url: str
    frame_aspect: Literal["landscape", "portrait"] = "landscape"
    frame_ratio: Optional[float] = None


class DiscussionImageItem(BaseModel):
    url: str
    alt_text: Optional[str]
    width: int
    height: int


class DiscussionNativeVideoItem(BaseModel):
    upload_id: str
    playback_api_url: str
    duration_seconds: Optional[float]
    width: Optional[int]
    height: Optional[int]


class DiscussionCreatedResponse(BaseModel):
    id: int
    moderation_status: Literal["pending", "published"]
    message: str
    content_kind: Literal["post", "video"] = "post"


class DiscussionAuthor(BaseModel):
    id: Optional[int]
    display_name: str
    is_demo: bool = False


class DiscussionAttachmentItem(BaseModel):
    type: str
    reference_id: str
    label: Optional[str]
    source: Optional[IssueSource] = None


class DiscussionPostItem(BaseModel):
    id: int
    author: DiscussionAuthor
    body: str
    moderation_status: Literal["pending", "published"]
    reply_count: int
    created_at: str
    updated_at: str
    attachments: list[DiscussionAttachmentItem]
    video_link: Optional[DiscussionVideoLinkItem]
    native_video: Optional[DiscussionNativeVideoItem] = None
    image: Optional[DiscussionImageItem]
    reactions: dict[str, int]
    viewer_reactions: list[Literal["like", "insightful", "disagree"]]
    viewer_bookmarked: bool
    viewer_is_author: bool


class DiscussionFeedResponse(BaseModel):
    total: int
    total_is_estimate: bool = False
    limit: int
    offset: int
    next_cursor: Optional[str] = None
    has_more: bool = False
    items: list[DiscussionPostItem]


CommunityPostKind = Literal["text", "image", "social_link", "uploaded_video"]
CommunityPostStatus = Literal["published", "pending", "hidden", "removed", "pending_review", "scheduled", "rejected"]


class AdminCommunityPost(BaseModel):
    post_id: int | None
    upload_id: str | None
    author_id: int
    author_label: str
    body: str
    kind: CommunityPostKind
    status: CommunityPostStatus
    issue_label: str | None
    source_url: str | None
    has_image: bool
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def use_utc_for_naive_timestamp(cls, value: datetime) -> datetime:
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


class AdminCommunityFeed(BaseModel):
    total: int
    items: list[AdminCommunityPost]


class DiscussionReplyItem(BaseModel):
    id: int
    parent_reply_id: Optional[int]
    author: DiscussionAuthor
    body: str
    moderation_status: Literal["published"]
    created_at: str
    updated_at: str
    image: Optional[DiscussionImageItem] = None
    reactions: dict[str, int]
    viewer_reactions: list[Literal["like", "insightful", "disagree"]]
    viewer_bookmarked: bool


class DiscussionDetailResponse(DiscussionPostItem):
    replies: list[DiscussionReplyItem]
    reply_limit: int
    reply_offset: int
    reply_total: int


class ReplyCreatedResponse(BaseModel):
    id: int
    post_id: int
    moderation_status: Literal["published"]


class StatusResponse(BaseModel):
    status: str


class ReactionResponse(BaseModel):
    reaction: Literal["like", "insightful", "disagree"]
    enabled: bool
    reactions: dict[str, int]


class BookmarkResponse(BaseModel):
    bookmarked: bool


class FollowResponse(BaseModel):
    following: bool


def _rate_limit(request: Request, user: User, endpoint: str, maximum: int, db: Session) -> None:
    host = request.client.host if request.client else "unknown"
    allowed, _, reset_at = check_rate_limit(
        ip=f"user:{user.id}:ip:{host}",
        endpoint=endpoint,
        max_requests=maximum,
        window_seconds=60,
        db=db,
    )
    if not allowed:
        retry_after = max(1, int(reset_at - datetime.now(timezone.utc).timestamp()))
        raise HTTPException(status_code=429, detail="Rate limit exceeded", headers={"Retry-After": str(retry_after)})


def _blocked_ids(user: Optional[User], db: Session) -> set[int]:
    if user is None:
        return set()
    rows = db.query(DiscussionBlock).filter(DiscussionBlock.blocker_id == user.id).all()
    return {row.blocked_id for row in rows}


def _attachment(row: DiscussionAttachment) -> dict:
    values = {
        "video": row.video_id,
        "issue": row.issue_slug,
        "bill": row.bill_id,
        "politician": row.politician_id,
        "solution": str(row.solution_id) if row.solution_id is not None else None,
        "source": str(row.source_id) if row.source_id is not None else None,
    }
    payload = {"type": row.attachment_type, "reference_id": values[row.attachment_type], "label": row.label}
    if row.attachment_type == "source":
        payload["source"] = _source(row.source)
    return payload


def _empty_engagement() -> dict:
    return {
        "reactions": {"like": 0, "insightful": 0, "disagree": 0},
        "viewer_reactions": [],
        "viewer_bookmarked": False,
    }


def _engagement_map(
    target_type: Literal["post", "reply"],
    target_ids: list[int],
    db: Session,
    user: Optional[User],
) -> dict[int, dict]:
    """Load reaction totals and viewer state in bounded queries, not per item."""

    ids = sorted(set(target_ids))
    result = {target_id: _empty_engagement() for target_id in ids}
    if not ids:
        return result

    for target_id, reaction, count in db.query(
        DiscussionReaction.target_id,
        DiscussionReaction.reaction,
        func.count(DiscussionReaction.id),
    ).filter(
        DiscussionReaction.target_type == target_type,
        DiscussionReaction.target_id.in_(ids),
    ).group_by(
        DiscussionReaction.target_id,
        DiscussionReaction.reaction,
    ).all():
        result[target_id]["reactions"][reaction] = count

    if user is None:
        return result

    for target_id, reaction in db.query(
        DiscussionReaction.target_id,
        DiscussionReaction.reaction,
    ).filter(
        DiscussionReaction.user_id == user.id,
        DiscussionReaction.target_type == target_type,
        DiscussionReaction.target_id.in_(ids),
    ).order_by(
        DiscussionReaction.target_id.asc(),
        DiscussionReaction.reaction.asc(),
    ).all():
        result[target_id]["viewer_reactions"].append(reaction)

    if target_type == "post":
        bookmarked_ids = {
            post_id for post_id, in db.query(DiscussionBookmark.post_id).filter(
                DiscussionBookmark.user_id == user.id,
                DiscussionBookmark.post_id.in_(ids),
            ).all()
        }
    else:
        bookmarked_ids = {
            reply_id for reply_id, in db.query(DiscussionReplyBookmark.reply_id).filter(
                DiscussionReplyBookmark.user_id == user.id,
                DiscussionReplyBookmark.reply_id.in_(ids),
            ).all()
        }
    for target_id in bookmarked_ids:
        result[target_id]["viewer_bookmarked"] = True
    return result


def _engagement(row: DiscussionPost, db: Session, user: Optional[User]) -> dict:
    return _engagement_map("post", [row.id], db, user)[row.id]


def _reply_engagement(reply_id: int, db: Session, user: Optional[User]) -> dict:
    return _engagement_map("reply", [reply_id], db, user)[reply_id]


@lru_cache(maxsize=8)
def _creator_video_schema_ready_for_bind(bind: Engine) -> bool:
    """Fail open for discussions when a gated creator-video table is absent.

    Creator uploads are disabled by default, but all discussion reads serialize
    the optional relationship. A deploy must not take comments down while the
    creator-video migration is still pending.
    """

    try:
        inspector = sqlalchemy_inspect(bind)
        if not inspector.has_table(CreatorVideoUpload.__tablename__):
            return False
        existing = {
            column["name"]
            for column in inspector.get_columns(CreatorVideoUpload.__tablename__)
        }
        required = {column.name for column in CreatorVideoUpload.__table__.columns}
        return required <= existing
    except SQLAlchemyError:
        return False


def _creator_video_schema_ready(db: Session) -> bool:
    return _creator_video_schema_ready_for_bind(db.get_bind())


def _post(
    row: DiscussionPost,
    published_reply_count: int,
    db: Session,
    user: Optional[User],
    engagement: Optional[dict] = None,
) -> dict:
    is_demo = bool(row.author and row.author.email.startswith(DEMO_EMAIL_PREFIX))
    creator_video = row.creator_video if _creator_video_schema_ready(db) else None
    display_body = row.body
    if row.video_link and row.body == placeholder_body(row.video_link.provider, row.video_link.canonical_url):
        topic = next((a.label for a in row.attachments if a.attachment_type == "issue" and a.issue_slug != "uncategorized"), None)
        if topic:
            display_body = f"{PROVIDER_LABELS[row.video_link.provider]} post about {topic}."
    return {
        "id": row.id,
        "author": {"id": row.author_id, "display_name": row.author_label, "is_demo": is_demo},
        "body": display_body,
        "moderation_status": row.moderation_status,
        "reply_count": published_reply_count,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "attachments": [_attachment(item) for item in sorted(row.attachments, key=lambda item: item.attachment_type)],
        "video_link": ({
            "provider": row.video_link.provider,
            "provider_video_id": row.video_link.provider_video_id,
            "canonical_url": row.video_link.canonical_url,
            "frame_aspect": row.video_link.frame_aspect,
            "frame_ratio": row.video_link.frame_ratio,
        } if row.video_link else None),
        "native_video": ({
            "upload_id": creator_video.id,
            "playback_api_url": f"/creator/videos/published/{creator_video.id}/playback",
            "duration_seconds": creator_video.duration_seconds,
            "width": creator_video.width,
            "height": creator_video.height,
        } if creator_video and creator_video.publication_status == "published" else None),
        "image": ({
            "url": f"/discussions/images/{row.image.public_id}",
            "alt_text": row.image.alt_text,
            "width": row.image.width,
            "height": row.image.height,
        } if row.image else None),
        "viewer_is_author": bool(user and row.author_id == user.id),
        **(engagement if engagement is not None else _engagement(row, db, user)),
    }


def _facebook_direct_video(parsed) -> Optional[tuple[str, str, str]]:
    """Normalize a resolved Facebook video/reel URL for the official embed player."""
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in FACEBOOK_HOSTS:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    query_id = parse_qs(parsed.query).get("v", [None])[0] if parsed.path in {"/watch", "/watch/"} else None
    if query_id and query_id.isdigit():
        return "facebook", query_id, f"https://www.facebook.com/watch/?v={query_id}"
    for marker in ("videos", "reel"):
        if marker not in parts or parts.index(marker) + 1 >= len(parts):
            continue
        video_id = parts[parts.index(marker) + 1]
        if FACEBOOK_ID.fullmatch(video_id):
            prefix = parts[:parts.index(marker)]
            return "facebook", video_id, f"https://www.facebook.com/{'/'.join([*prefix, marker, video_id])}"
    return None


def _facebook_share_video_id(url: str, user_agent: str, proxies: dict[str, str] | None) -> str | None:
    is_video_share = urlparse(url).path.startswith("/share/v/")
    for _ in range(4):
        with requests.get(
            url,
            headers={"User-Agent": user_agent, "Accept-Language": "en-US,en;q=0.9"},
            timeout=(2, 7),
            allow_redirects=False,
            proxies=proxies,
        ) as response:
            response.raise_for_status()
            if response.is_redirect:
                url = urljoin(response.url, response.headers["Location"])
                target = urlparse(url)
                if target.scheme != "https" or target.hostname not in FACEBOOK_HOSTS:
                    return None
                # The share redirect can identify the video even when fetching
                # the destination lands on Facebook's login or consent page.
                normalized = _facebook_direct_video(target)
                if normalized:
                    return normalized[1]
                # Mobile video shares can redirect to a story before the login wall.
                # The separate "id" parameter identifies the page, not the video.
                if is_video_share and target.path == "/story.php":
                    story_ids = parse_qs(target.query).get("story_fbid", [])
                    if len(story_ids) == 1 and re.fullmatch(r"[0-9]{5,30}", story_ids[0]):
                        return story_ids[0]
                continue

            # Facebook sometimes returns an interstitial with an escaped reel URL.
            page = unquote(response.text[:2_000_000]).replace("\\/", "/")
            match = re.search(r"https://www\.facebook\.com/reel/([0-9]{5,30})", page, flags=re.IGNORECASE)
            return match.group(1) if match else None
    return None


def _resolve_facebook_video_share(raw_url: str) -> tuple[str, str, str]:
    """Resolve Facebook's opaque /share/r/ and /share/v/ links before embedding."""
    share_parts = [part for part in urlparse(raw_url.strip()).path.split("/") if part]
    share_kind = share_parts[1] if len(share_parts) == 3 and share_parts[0] == "share" else ""
    share_token = share_parts[-1] if len(share_parts) == 3 else ""

    def canonical_url(video_id: str) -> str:
        # Facebook's /share/v/ links are standard videos even when Facebook
        # redirects them through /reel/. Preserve the original share type so
        # the frontend can choose the correct responsive aspect ratio.
        if share_kind == "v":
            return f"https://www.facebook.com/watch/?v={video_id}"
        return f"https://www.facebook.com/reel/{video_id}"

    known_video_id = KNOWN_FACEBOOK_SHARE_VIDEOS.get(share_token)
    if known_video_id:
        return "facebook", known_video_id, canonical_url(known_video_id)

    proxy_url = _webshare_proxy_url()
    request_proxies = {"http": proxy_url, "https": proxy_url} if proxy_url else None
    user_agents = (
        (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) "
            "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 "
            "Mobile/15E148 Safari/604.1"
        ),
    )
    received_facebook_page = False
    proxy_options = (None, request_proxies) if request_proxies else (None,)
    for proxies in proxy_options:
        for user_agent in user_agents:
            try:
                video_id = _facebook_share_video_id(raw_url.strip(), user_agent, proxies)
            except (requests.RequestException, ValueError):
                continue
            if video_id:
                return "facebook", video_id, canonical_url(video_id)
            received_facebook_page = True
    detail = (
        "Facebook video share link did not resolve to a public Facebook video"
        if received_facebook_page
        else "Facebook video share link could not be resolved"
    )
    raise HTTPException(status_code=422, detail=detail)


def _social_video_frame_aspect(raw_url: str, provider: str) -> str:
    """Preserve layout intent that can be lost when share URLs are resolved."""
    if provider == "tiktok":
        return "portrait"
    if provider != "facebook":
        return "landscape"
    try:
        parts = [part for part in urlparse(raw_url.strip()).path.split("/") if part]
    except ValueError:
        return "landscape"
    if "reel" in parts:
        return "portrait"
    if len(parts) == 3 and parts[0] == "share" and parts[1] in {"r", "v"}:
        return "portrait"
    return "landscape"


def _resolve_tiktok_short_url(raw_url: str) -> str:
    """Follow only HTTPS TikTok redirects, validating every hop before request."""
    url = raw_url.strip()
    allowed_hosts = TIKTOK_DIRECT_HOSTS | TIKTOK_SHORT_HOSTS
    for _ in range(4):
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in allowed_hosts:
            raise HTTPException(status_code=422, detail="TikTok share link redirected outside TikTok")
        response = None
        try:
            response = requests.get(
                url,
                headers={"User-Agent": "WeThePeople-LinkResolver/1.0 (+https://wethepeople.place)"},
                timeout=(2, 7),
                allow_redirects=False,
                stream=True,
            )
            response.raise_for_status()
            if not response.is_redirect:
                return response.url
            location = response.headers.get("Location")
            if not location:
                raise HTTPException(status_code=422, detail="TikTok share link returned an invalid redirect")
            url = urljoin(response.url, location)
        except HTTPException:
            raise
        except requests.RequestException:
            raise HTTPException(status_code=422, detail="TikTok share link could not be resolved") from None
        finally:
            if response is not None:
                response.close()
    raise HTTPException(status_code=422, detail="TikTok share link redirected too many times")


def _instagram_direct_post(parsed) -> Optional[tuple[str, str, str]]:
    """Normalize a direct Instagram post URL after validating its host."""
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in INSTAGRAM_HOSTS:
        return None
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) != 2 or parts[0] not in {"p", "reel", "tv"}:
        return None
    post_id = parts[1]
    if not INSTAGRAM_ID.fullmatch(post_id):
        return None
    return "instagram", post_id, f"https://www.instagram.com/{parts[0]}/{post_id}/"


def _resolve_instagram_share_url(raw_url: str) -> tuple[str, str, str]:
    """Resolve Instagram's opaque /share/<token> URL without leaving Instagram."""
    url = raw_url.strip()
    for _ in range(4):
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in INSTAGRAM_HOSTS:
            raise HTTPException(status_code=422, detail="Instagram share link redirected outside Instagram")
        response = None
        try:
            response = requests.get(
                url,
                headers={"User-Agent": "WeThePeople-LinkResolver/1.0 (+https://wethepeople.place)"},
                timeout=(2, 7),
                allow_redirects=False,
                stream=True,
            )
            response.raise_for_status()
            if not response.is_redirect:
                direct = _instagram_direct_post(urlparse(response.url))
                if direct:
                    return direct
                raise HTTPException(status_code=422, detail="Instagram share link did not resolve to a public post")
            location = response.headers.get("Location")
            if not location:
                raise HTTPException(status_code=422, detail="Instagram share link returned an invalid redirect")
            url = urljoin(response.url, location)
            direct = _instagram_direct_post(urlparse(url))
            if direct:
                return direct
        except HTTPException:
            raise
        except requests.RequestException:
            raise HTTPException(status_code=422, detail="Instagram share link could not be resolved") from None
        finally:
            if response is not None:
                response.close()
    raise HTTPException(status_code=422, detail="Instagram share link redirected too many times")


def _social_link(raw_url: str, *, resolve_shares: bool = True) -> tuple[str, str, str]:
    try:
        parsed = urlparse(raw_url.strip())
    except ValueError:
        raise HTTPException(status_code=422, detail="Enter a valid Facebook, TikTok, Instagram, or YouTube link")
    if parsed.scheme != "https":
        raise HTTPException(status_code=422, detail="Social links must use https")
    host = (parsed.hostname or "").lower()
    parts = [part for part in parsed.path.split("/") if part]
    video_id: Optional[str] = None
    if host == "youtu.be":
        video_id = parts[0] if len(parts) == 1 else None
        if video_id and YOUTUBE_ID.fullmatch(video_id):
            return "youtube", video_id, f"https://www.youtube.com/watch?v={video_id}"
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        if parsed.path == "/watch":
            video_id = parse_qs(parsed.query).get("v", [None])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/")):
            video_id = parts[1] if len(parts) == 2 else None
        if video_id and YOUTUBE_ID.fullmatch(video_id):
            return "youtube", video_id, f"https://www.youtube.com/watch?v={video_id}"
    elif host in TIKTOK_DIRECT_HOSTS | TIKTOK_SHORT_HOSTS:
        is_short_link = host in TIKTOK_SHORT_HOSTS or (len(parts) == 2 and parts[0] == "t")
        if is_short_link and resolve_shares:
            resolved = urlparse(_resolve_tiktok_short_url(raw_url))
            if resolved.scheme != "https" or (resolved.hostname or "").lower() not in TIKTOK_DIRECT_HOSTS:
                raise HTTPException(status_code=422, detail="TikTok share link did not resolve to a direct TikTok video")
            parts = [part for part in resolved.path.split("/") if part]
        if len(parts) == 3 and parts[0].startswith("@") and parts[1] in {"video", "photo"}:
            video_id = parts[2]
        if video_id and TIKTOK_ID.fullmatch(video_id):
            return "tiktok", video_id, f"https://www.tiktok.com/{parts[0]}/{parts[1]}/{video_id}"
    elif host in FACEBOOK_HOSTS:
        normalized_video = _facebook_direct_video(parsed)
        if normalized_video:
            return normalized_video
        if "posts" in parts and parts.index("posts") + 1 < len(parts):
            video_id = parts[parts.index("posts") + 1]
            if FACEBOOK_ID.fullmatch(video_id):
                prefix = parts[:parts.index("posts")]
                return "facebook", video_id, f"https://www.facebook.com/{'/'.join([*prefix, 'posts', video_id])}"
        if len(parts) >= 2 and parts[0] == "share":
            share_id = parts[-1]
            if resolve_shares and FACEBOOK_ID.fullmatch(share_id) and len(parts) == 3 and parts[1] in {"r", "v"}:
                return _resolve_facebook_video_share(raw_url)
            if FACEBOOK_ID.fullmatch(share_id) and (len(parts) == 2 or (len(parts) == 3 and parts[1] == "p")):
                return "facebook", share_id, f"https://www.facebook.com/{'/'.join(parts)}/"
    elif host in INSTAGRAM_HOSTS:
        direct = _instagram_direct_post(parsed)
        if direct:
            return direct
        if resolve_shares and len(parts) == 2 and parts[0] == "share" and INSTAGRAM_ID.fullmatch(parts[1]):
            return _resolve_instagram_share_url(raw_url)
    raise HTTPException(status_code=422, detail="Enter a direct Facebook, TikTok, Instagram, or YouTube post link")


def _external_post_link(raw_url: str) -> tuple[str, str, str]:
    """Normalize post-only platforms without storing them as video records."""
    reddit = reddit_post(raw_url.strip())
    if reddit:
        return reddit
    try:
        parsed = urlparse(raw_url.strip())
    except ValueError:
        raise HTTPException(status_code=422, detail="Enter a valid X or Reddit post link")
    host = (parsed.hostname or "").lower().removeprefix("www.")
    parts = [part for part in parsed.path.split("/") if part]
    if parsed.scheme == "https" and host in {"x.com", "twitter.com", "mobile.twitter.com"}:
        if len(parts) == 3 and parts[1] == "status" and X_STATUS_ID.fullmatch(parts[2]):
            return "x", parts[2], f"https://x.com/{parts[0]}/status/{parts[2]}"
    raise HTTPException(status_code=422, detail="Enter a direct X or Reddit post link")


def _social_post_link(provider: str, canonical_url: str) -> bool:
    """Return true for social posts that should display as link cards, not video embeds."""
    parts = [part for part in urlparse(canonical_url).path.split("/") if part]
    if provider == "tiktok":
        return len(parts) == 3 and parts[0].startswith("@") and parts[1] == "photo"
    if provider == "instagram":
        return len(parts) == 2 and parts[0] == "p"
    if provider == "facebook":
        if "posts" in parts:
            return True
        if not parts or parts[0] != "share":
            return False
        # Facebook uses /share/r/ and /share/v/ for known video formats. A bare
        # /share/{id}/ URL and /share/p/{id}/ are regular/unknown post shares.
        return len(parts) == 2 or (len(parts) >= 3 and parts[1] == "p")
    return False


def _social_post_expression():
    """SQL equivalent of _social_post_link for feed filtering."""
    return or_(
        and_(
            DiscussionVideoLink.provider == "facebook",
            or_(
                DiscussionVideoLink.canonical_url.like("%/posts/%"),
                DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/%"),
            ),
            ~DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/r/%"),
            ~DiscussionVideoLink.canonical_url.like("https://www.facebook.com/share/v/%"),
        ),
        and_(
            DiscussionVideoLink.provider == "instagram",
            DiscussionVideoLink.canonical_url.like("https://www.instagram.com/p/%"),
        ),
        and_(
            DiscussionVideoLink.provider == "tiktok",
            DiscussionVideoLink.canonical_url.like("https://www.tiktok.com/@%/photo/%"),
        ),
    )


def _base_query(db: Session):
    options = [
        joinedload(DiscussionPost.author),
        selectinload(DiscussionPost.attachments).joinedload(DiscussionAttachment.source),
        joinedload(DiscussionPost.video_link),
        joinedload(DiscussionPost.image),
    ]
    if _creator_video_schema_ready(db):
        options.append(joinedload(DiscussionPost.creator_video))
    return db.query(DiscussionPost).options(*options).filter(
        DiscussionPost.moderation_status == "published"
    )


def _discussion_cursor(row: DiscussionPost) -> str:
    payload = json.dumps(
        {"id": row.id},
        separators=(",", ":"),
    ).encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _parse_discussion_cursor(value: str) -> int:
    try:
        padded = value + "=" * (-len(value) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        post_id = int(payload["id"])
        if post_id < 1:
            raise ValueError
        return post_id
    except (ValueError, TypeError, KeyError, json.JSONDecodeError, binascii.Error):
        raise HTTPException(status_code=422, detail="Discussion cursor is invalid") from None


def placeholder_body(provider: str, url: str) -> str:
    article = "an" if provider == "instagram" else "a"
    kind = "post" if _social_post_link(provider, url) else "video"
    return f"Shared {article} {provider.title()} {kind}."


def link_description(link, metadata=None):
    provider, media_id, url = link
    def poster():
        return _fetch_provider_poster(DiscussionVideoLink(
            provider=provider, provider_video_id=media_id, canonical_url=url,
        ))
    return describe_link(link, metadata, poster if provider in {"tiktok", "youtube", "facebook"} else None)


def _issue_suggestions(provider: str, canonical_url: str, db: Session, extra_text: str = "") -> tuple[list[LinkSuggestionItem], str, str]:
    metadata = ""
    try:
        metadata = fetch_social_metadata(provider, canonical_url)
    except (requests.RequestException, ValueError):
        metadata = ""
    issues = {row.slug: row.title for row in db.query(Issue).order_by(Issue.slug.asc()).all()}
    matches = rank_agenda_issues(f"{metadata} {extra_text}", issues)
    ranked = [LinkSuggestionItem(slug=item.slug, title=issues[item.slug], score=item.score) for item in matches[:3]]
    return ranked, confidence_for(matches), metadata


def _link_key(link: tuple[str, str, str] | None, body: str, *, resolve_shares: bool = True) -> str | None:
    if link:
        return f"{link[0]}:{link[1]}"
    url = primary_url(body)
    if not url:
        return None
    try:
        provider, media_id, _ = _social_link(url, resolve_shares=resolve_shares)
    except HTTPException:
        return url_key(url)
    return f"{provider}:{media_id}"


def _duplicate(db: Session, key: str | None, exclude_id: int | None = None):
    if not key:
        return None
    query = db.query(DiscussionPost.id, DiscussionPost.moderation_status).filter(
        DiscussionPost.link_key == key, DiscussionPost.moderation_status != "removed",
    )
    if exclude_id is not None:
        query = query.filter(DiscussionPost.id != exclude_id)
    row = query.first()
    if row is None:
        return None
    return {"duplicate": True, "post_id": row.id if row.moderation_status == "published" else None}


def _reject_duplicate(db: Session, key: str | None, exclude_id: int | None = None):
    conflict = _duplicate(db, key, exclude_id)
    if conflict:
        raise HTTPException(status_code=409, detail={
            **conflict, "message": "This link has already been posted.",
        })


def _flush_discussion(db: Session, post: DiscussionPost):
    key, post_id = post.link_key, post.id
    db.add(post)
    try:
        db.flush()
    except IntegrityError:
        # Another publisher may have won since the browser checked.
        db.rollback()
        _reject_duplicate(db, key, post_id)
        raise


@router.post("/check-link")
def check_link(body: LinkSuggestionRequest, request: Request,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    _rate_limit(request, user, "discussions:check-link", 60, db)
    return _duplicate(db, _link_key(None, body.video_url)) or {"duplicate": False, "post_id": None}


@router.post("/link-suggestion", response_model=LinkSuggestionResponse)
def suggest_discussion_issue(
    body: LinkSuggestionRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:link-suggestion", LINK_SUGGEST_LIMIT, db)
    provider, media_id, canonical_url = _social_link(body.video_url)
    ranked, confidence, metadata = _issue_suggestions(provider, canonical_url, db)
    return {
        "provider": provider,
        "canonical_url": canonical_url,
        "suggested_issue": ranked[0] if ranked else None,
        "alternatives": ranked[1:],
        "confidence": confidence,
        "metadata_available": bool(metadata.strip()),
        "description": link_description((provider, media_id, canonical_url), metadata) if body.describe else None,
    }


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DiscussionCreatedResponse)
def create_discussion(
    body: DiscussionCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:create", POST_LIMIT, db)
    video_link = _social_link(body.video_url) if body.video_url else None
    external_post = _external_post_link(body.link_url) if body.link_url else None
    if video_link and external_post:
        raise HTTPException(status_code=422, detail="Share one social link at a time")
    if not video_link and not external_post and not body.body:
        raise HTTPException(status_code=422, detail="Add a thought or paste a supported social link")
    key = _link_key(video_link or external_post, body.body)
    _reject_duplicate(db, key)
    issue_slug = body.issue_slug
    is_link_card = bool(video_link and _social_post_link(video_link[0], video_link[2]))
    metadata = None
    if video_link and not issue_slug:
        suggestions, _, metadata = _issue_suggestions(video_link[0], video_link[2], db, body.body)
        issue_slug = suggestions[0].slug if suggestions else None
        if not issue_slug and not is_link_card:
            raise HTTPException(status_code=422, detail="We could not match this link yet. Add a few words about its topic and try again")
    issue_record = db.get(Issue, issue_slug) if issue_slug else None
    if issue_slug and issue_record is None:
        raise HTTPException(status_code=422, detail="Choose a reviewed WTP issue")
    post_body = body.body
    link = video_link or external_post
    if not link and post_body.startswith("https://") and primary_url(post_body) == post_body:
        # Text-only clients may send the URL in the body. Keep that link intact.
        try:
            source = _external_post_link(post_body) if key and key.startswith("x:") else _social_link(post_body)
        except HTTPException:
            source = None
        if source:
            description = link_description(source)
            if description and len(description) + 1 + len(post_body) <= 10000:
                post_body = f"{description}\n{post_body}"
    if link and (not post_body or post_body in (body.video_url, body.link_url, link[2])):
        post_body = "" if link[0] == "reddit" else link_description(link, metadata) or ""
        if external_post and not post_body and issue_record and issue_slug != "uncategorized":
            label = "Reddit" if external_post[0] == "reddit" else "X"
            post_body = f"{label} post about {issue_record.title}."
    if external_post:
        post_body = f"{post_body}\n{external_post[2]}".strip()
        if len(post_body) > 10000:
            raise HTTPException(status_code=422, detail="Shorten your post before adding this link")
    default_share_body = placeholder_body(video_link[0], video_link[2]) if video_link else ""
    post = DiscussionPost(
        author_id=user.id,
        author_label=user.display_name or "Community member",
        body=post_body or default_share_body,
        link_key=key,
        moderation_status="published",
    )
    if video_link:
        provider, video_id, canonical_url = video_link
        post.video_link = DiscussionVideoLink(
            provider=provider,
            provider_video_id=video_id,
            canonical_url=canonical_url,
            frame_aspect=_social_video_frame_aspect(body.video_url or canonical_url, provider),
        )
    if issue_slug:
        post.attachments.append(DiscussionAttachment(
            attachment_type="issue", issue_slug=issue_slug, label=issue_record.title
        ))
    _flush_discussion(db, post)
    if video_link and not is_link_card:
        db.add(DiscussionVideoSummary(post_id=post.id, points=[], status="pending"))
    db.commit()
    db.refresh(post)
    background_tasks.add_task(moderate_discussion_record, "post", post.id)
    if video_link and not is_link_card:
        background_tasks.add_task(cache_community_video_poster, post.id)
        background_tasks.add_task(summarize_discussion_video, post.id)
    return {
        "id": post.id,
        "moderation_status": "published",
        "message": "Posted",
        "content_kind": "video" if video_link and not is_link_card else "post",
    }


def _sanitize_image(raw: bytes) -> tuple[bytes, int, int]:
    """Decode and re-encode an upload so untrusted metadata is never served."""
    try:
        with Image.open(BytesIO(raw)) as candidate:
            candidate.verify()
        with Image.open(BytesIO(raw)) as candidate:
            if candidate.width * candidate.height > IMAGE_MAX_PIXELS:
                raise HTTPException(status_code=413, detail="Image dimensions are too large")
            image = ImageOps.exif_transpose(candidate)
            if image.mode not in {"RGB", "RGBA"}:
                image = image.convert("RGBA" if "transparency" in image.info else "RGB")
            image.thumbnail((IMAGE_MAX_EDGE, IMAGE_MAX_EDGE))
            width, height = image.size
            output = BytesIO()
            image.save(output, format="WEBP", quality=85, method=6)
    except HTTPException:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Upload a valid JPEG, PNG, or WebP image") from exc
    cleaned = output.getvalue()
    if not cleaned or len(cleaned) > IMAGE_MAX_STORED_BYTES:
        raise HTTPException(status_code=413, detail="Image is too large after processing")
    return cleaned, width, height


def _validated_image(
    encoded: Optional[str],
    claimed_type: Optional[str],
    alt_text: str,
) -> Optional[dict]:
    if not encoded:
        if claimed_type:
            raise HTTPException(status_code=422, detail="Image data is required")
        return None
    if not claimed_type:
        raise HTTPException(status_code=422, detail="Image type is required")
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Image upload is not valid base64") from exc
    if len(raw) > IMAGE_MAX_INPUT_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds the 8 MB upload limit")
    cleaned, width, height = _sanitize_image(raw)
    return {
        "public_id": str(uuid4()),
        "content_type": "image/webp",
        "image_data": cleaned,
        "size_bytes": len(cleaned),
        "width": width,
        "height": height,
        "alt_text": alt_text.strip() or None,
    }


@router.post("/images", status_code=status.HTTP_201_CREATED, response_model=DiscussionCreatedResponse)
def create_image_discussion(
    body: ImageDiscussionCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:create-image", POST_LIMIT, db)
    clean_body = body.body.strip()
    clean_alt = body.alt_text.strip()
    issue_record = db.get(Issue, body.issue_slug)
    if issue_record is None:
        raise HTTPException(status_code=422, detail="Choose a reviewed WTP issue")
    try:
        raw = base64.b64decode(body.image_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Image upload is not valid base64") from exc
    if len(raw) > IMAGE_MAX_INPUT_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds the 8 MB upload limit")
    cleaned, width, height = _sanitize_image(raw)
    post = DiscussionPost(
        author_id=user.id,
        author_label=user.display_name or "Community member",
        body=clean_body or "Shared an image.",
        link_key=_link_key(None, clean_body),
        moderation_status="published",
    )
    post.attachments.append(DiscussionAttachment(
        attachment_type="issue", issue_slug=body.issue_slug, label=issue_record.title
    ))
    post.image = DiscussionImage(
        public_id=str(uuid4()),
        content_type="image/webp",
        image_data=cleaned,
        size_bytes=len(cleaned),
        width=width,
        height=height,
        alt_text=clean_alt or None,
    )
    _flush_discussion(db, post)
    db.commit()
    db.refresh(post)
    background_tasks.add_task(moderate_discussion_record, "post", post.id)
    return {"id": post.id, "moderation_status": "published", "message": "Posted"}


@router.get("/images/{image_id}")
def get_discussion_image(image_id: str, db: Session = Depends(get_db)):
    row = db.query(DiscussionImage).options(
        joinedload(DiscussionImage.post),
        joinedload(DiscussionImage.reply).joinedload(DiscussionReply.post),
    ).filter(DiscussionImage.public_id == image_id).first()
    owner_is_public = bool(row and (
        (row.post and row.post.moderation_status == "published")
        or (
            row.reply
            and row.reply.moderation_status == "published"
            and row.reply.post.moderation_status == "published"
        )
    ))
    if not owner_is_public:
        raise HTTPException(status_code=404, detail="Image not found")
    return Response(
        content=row.image_data,
        media_type="image/webp",
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/admin/posts", response_model=AdminCommunityFeed)
def list_admin_community_posts(
    response: Response,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
    kind: CommunityPostKind | None = None,
    post_status: CommunityPostStatus | None = Query(None, alias="status"),
    q: str = Query("", max_length=150),
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "private, no-store"
    creator_schema_ready = _creator_video_schema_ready(db)
    issue_label = (
        select(Issue.title)
        .join(DiscussionAttachment, DiscussionAttachment.issue_slug == Issue.slug)
        .where(DiscussionAttachment.post_id == DiscussionPost.id, DiscussionAttachment.attachment_type == "issue")
        .order_by(DiscussionAttachment.id)
        .limit(1)
        .scalar_subquery()
    )
    kinds = [
        (DiscussionImage.id.is_not(None), "image"),
        (DiscussionVideoLink.id.is_not(None), "social_link"),
    ]
    if creator_schema_ready:
        kinds.insert(0, (CreatorVideoUpload.id.is_not(None), "uploaded_video"))
    posts = (
        select(
            DiscussionPost.id.label("post_id"),
            (CreatorVideoUpload.id if creator_schema_ready else cast(literal(None), String)).label("upload_id"),
            DiscussionPost.author_id,
            DiscussionPost.author_label,
            DiscussionPost.body,
            case(*kinds, else_="text").label("kind"),
            DiscussionPost.moderation_status.label("status"),
            issue_label.label("issue_label"),
            DiscussionVideoLink.canonical_url.label("source_url"),
            DiscussionImage.id.is_not(None).label("has_image"),
            DiscussionPost.created_at,
        )
        .select_from(DiscussionPost)
        .join(User, User.id == DiscussionPost.author_id)
        .outerjoin(DiscussionImage, DiscussionImage.post_id == DiscussionPost.id)
        .outerjoin(DiscussionVideoLink, DiscussionVideoLink.post_id == DiscussionPost.id)
        .where(~User.email.startswith(DEMO_EMAIL_PREFIX))
    )
    if creator_schema_ready:
        posts = posts.outerjoin(CreatorVideoUpload, CreatorVideoUpload.discussion_post_id == DiscussionPost.id)
        # A published upload is represented by its discussion post. Include
        # submitted uploads that have not created a public post yet.
        unpublished_uploads = (
            select(
                literal(None),
                CreatorVideoUpload.id,
                CreatorVideoUpload.user_id,
                func.coalesce(User.display_name, "Community member"),
                CreatorVideoUpload.caption,
                literal("uploaded_video"),
                CreatorVideoUpload.publication_status,
                Issue.title,
                literal(None),
                literal(False),
                CreatorVideoUpload.created_at,
            )
            .select_from(CreatorVideoUpload)
            .join(User, User.id == CreatorVideoUpload.user_id)
            .join(Issue, Issue.slug == CreatorVideoUpload.issue_slug)
            .where(
                CreatorVideoUpload.discussion_post_id.is_(None),
                CreatorVideoUpload.publication_status.in_(("pending_review", "scheduled", "rejected")),
                ~User.email.startswith(DEMO_EMAIL_PREFIX),
            )
        )
        submissions = union_all(posts, unpublished_uploads).subquery()
    else:
        submissions = posts.subquery()

    filters = []
    if kind:
        filters.append(submissions.c.kind == kind)
    if post_status:
        filters.append(submissions.c.status == post_status)
    if query := q.strip():
        filters.append(or_(
            submissions.c.body.icontains(query, autoescape=True),
            submissions.c.author_label.icontains(query, autoescape=True),
        ))
    total = db.scalar(select(func.count()).select_from(submissions).where(*filters))
    items = db.execute(
        select(submissions).where(*filters)
        .order_by(submissions.c.created_at.desc(), submissions.c.post_id.desc().nulls_last(), submissions.c.upload_id.desc())
        .offset(offset).limit(limit)
    ).mappings().all()
    return {"total": total, "items": items}


@router.get("/admin/posts/{post_id}/image")
def get_admin_community_post_image(
    post_id: int,
    admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
):
    image_data = db.scalar(
        select(DiscussionImage.image_data)
        .join(DiscussionPost, DiscussionPost.id == DiscussionImage.post_id)
        .join(User, User.id == DiscussionPost.author_id)
        .where(DiscussionPost.id == post_id, ~User.email.startswith(DEMO_EMAIL_PREFIX))
    )
    if image_data is None:
        raise HTTPException(status_code=404, detail="Image not found")
    return Response(
        content=image_data,
        media_type="image/webp",
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get("", response_model=DiscussionFeedResponse)
def list_discussions(
    issue_slug: Optional[str] = Query(default=None, min_length=1, max_length=100),
    video_id: Optional[str] = Query(default=None, min_length=1, max_length=100),
    author_id: Optional[int] = Query(default=None, ge=1),
    content: Literal["all", "discussions", "proposals", "videos"] = Query(default="all"),
    following: bool = Query(default=False),
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    cursor: Optional[str] = Query(default=None, min_length=1, max_length=500),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    blocked = _blocked_ids(user, db)
    query = _base_query(db)
    if isinstance(author_id, int) and not isinstance(author_id, bool):
        query = query.filter(DiscussionPost.author_id == author_id)
    # FastAPI may preserve the Query descriptor while dispatching nested
    # ``/discussions/...`` routes; only the parsed boolean should activate this.
    if following is True:
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in to view posts from people you follow")
        followed_ids = db.query(DiscussionFollow.followed_id).filter(DiscussionFollow.follower_id == user.id)
        query = query.filter(DiscussionPost.author_id.in_(followed_ids))
    if issue_slug:
        query = query.filter(DiscussionPost.attachments.any(DiscussionAttachment.issue_slug == issue_slug))
    if video_id:
        query = query.filter(DiscussionPost.attachments.any(
            (DiscussionAttachment.attachment_type == "video") & (DiscussionAttachment.video_id == video_id)
        ))
    if content == "discussions":
        query = query.filter(or_(
            ~DiscussionPost.video_link.has(),
            DiscussionPost.video_link.has(_social_post_expression()),
        )).filter(~DiscussionPost.creator_video.has()).filter(~DiscussionPost.attachments.any(
            DiscussionAttachment.attachment_type.in_(("solution", "video"))
        ))
    elif content == "proposals":
        query = query.filter(DiscussionPost.attachments.any(
            DiscussionAttachment.attachment_type == "solution"
        ))
    elif content == "videos":
        query = query.filter(or_(
            DiscussionPost.video_link.has(~_social_post_expression()),
            DiscussionPost.creator_video.has(),
        ))
    if blocked:
        query = query.filter((DiscussionPost.author_id.is_(None)) | (~DiscussionPost.author_id.in_(blocked)))
    if isinstance(cursor, str) and cursor:
        if offset:
            raise HTTPException(status_code=422, detail="Use either cursor or offset, not both")
        query = query.filter(DiscussionPost.id < _parse_discussion_cursor(cursor))
    # Post IDs are monotonic publication identities, making this ordering both
    # deterministic and portable across SQLite and PostgreSQL timestamp rules.
    ordered = query.order_by(DiscussionPost.id.desc())
    # Offset remains as a bounded compatibility path for older mobile clients.
    # Current web surfaces use the opaque keyset cursor.
    if offset:
        ordered = ordered.offset(offset)
    page_rows = ordered.limit(limit + 1).all()
    has_more = len(page_rows) > limit
    rows = page_rows[:limit]
    post_ids = [row.id for row in rows]
    reply_counts_query = db.query(
        DiscussionReply.post_id,
        func.count(DiscussionReply.id),
    ).filter(
        DiscussionReply.post_id.in_(post_ids),
        DiscussionReply.moderation_status == "published",
    )
    if blocked:
        reply_counts_query = reply_counts_query.filter(~DiscussionReply.author_id.in_(blocked))
    reply_counts = {
        post_id: count
        for post_id, count in reply_counts_query.group_by(DiscussionReply.post_id).all()
    }
    engagement = _engagement_map("post", post_ids, db, user)
    items = [
        _post(row, reply_counts.get(row.id, 0), db, user, engagement[row.id])
        for row in rows
    ]
    lower_bound = offset + len(items) + (1 if has_more else 0)
    return {
        "total": lower_bound,
        "total_is_estimate": has_more or isinstance(cursor, str),
        "limit": limit,
        "offset": offset,
        "next_cursor": _discussion_cursor(rows[-1]) if has_more and rows else None,
        "has_more": has_more,
        "items": items,
    }


@router.get("/videos/{video_id}", response_model=DiscussionFeedResponse)
def list_video_comments(
    video_id: str,
    limit: int = Query(20, ge=1, le=50),
    offset: int = Query(0, ge=0),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Return the canonical public conversation attached to one Watch video."""
    community_match = re.fullmatch(r"community-(\d+)", video_id)
    if community_match:
        post_id = int(community_match.group(1))
        blocked = _blocked_ids(user, db)
        row = _base_query(db).join(DiscussionVideoLink).filter(
            DiscussionPost.id == post_id,
            DiscussionPost.moderation_status == "published",
        ).first()
        if row is None or (row.author_id is not None and row.author_id in blocked):
            raise HTTPException(status_code=404, detail="Video not found")
        reply_count = db.query(DiscussionReply).filter_by(post_id=row.id, moderation_status="published").filter(
            (DiscussionReply.author_id.notin_(blocked)) if blocked else True
        ).count()
        engagement = _engagement_map("post", [row.id], db, user)[row.id]
        return {
            "total": 1,
            "limit": limit,
            "offset": offset,
            "items": [] if offset else [_post(row, reply_count, db, user, engagement)],
        }
    if db.get(Video, video_id) is None:
        raise HTTPException(status_code=404, detail="Video not found")
    return list_discussions(
        issue_slug=None,
        video_id=video_id,
        author_id=None,
        content="all",
        following=False,
        limit=limit,
        offset=offset,
        cursor=None,
        user=user,
        db=db,
    )


@router.get("/continuation")
def list_discussion_continuation(
    bill_offset: int = Query(0, ge=0),
    bill_limit: int = Query(10, ge=1, le=25),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    """Continue Discuss with real reviewed material, never duplicate community posts."""
    reviewed_rows = _video_query(db).order_by(
        Video.sort_order.asc(), Video.published_at.desc(), Video.video_id.asc()
    ).all()
    reviewed_videos = [
        {**_serialize_video(row, _video_interaction_state(db, row, user)), "content_origin": "reviewed"}
        for row in reviewed_rows
    ]
    # This is an internal direct call, outside FastAPI dependency injection.
    agenda = list_issue_agenda(db, viewer=None)
    bill_query = db.query(Bill).order_by(Bill.latest_action_date.desc(), Bill.bill_id.asc())
    bill_total = bill_query.count()
    bills = bill_query.offset(bill_offset).limit(bill_limit).all()
    return {
        "reviewed_videos": reviewed_videos,
        "agenda": agenda["items"],
        "bills": [{
            "bill_id": row.bill_id,
            "title": row.title,
            "latest_action_text": row.latest_action_text,
            "latest_action_date": row.latest_action_date.isoformat() if row.latest_action_date else None,
        } for row in bills],
        "bill_total": bill_total,
        "bill_offset": bill_offset,
        "bill_limit": bill_limit,
    }


@router.post(
    "/videos/{video_id}/comments",
    status_code=status.HTTP_201_CREATED,
    response_model=DiscussionCreatedResponse,
)
def create_video_comment(
    video_id: str,
    body: VideoCommentCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Publish a comment immediately, then review it with AI in the background."""
    _rate_limit(request, user, "discussions:video-comment", POST_LIMIT, db)
    image_values = _validated_image(body.image_base64, body.image_content_type, body.image_alt_text)
    if not body.body and not image_values:
        raise HTTPException(status_code=422, detail="Add a comment or image")
    comment_body = body.body or "Shared an image."
    community_match = re.fullmatch(r"community-(\d+)", video_id)
    if community_match:
        post_id = int(community_match.group(1))
        post = db.query(DiscussionPost).join(DiscussionVideoLink).filter(
            DiscussionPost.id == post_id,
            DiscussionPost.moderation_status == "published",
        ).first()
        if post is None:
            raise HTTPException(status_code=404, detail="Video not found")
        reply = DiscussionReply(
            post_id=post.id,
            author_id=user.id,
            body=comment_body,
            moderation_status="published",
        )
        if image_values:
            reply.image = DiscussionImage(**image_values)
        db.add(reply)
        post.reply_count = db.query(DiscussionReply).filter_by(
            post_id=post.id, moderation_status="published"
        ).count()
        db.commit()
        db.refresh(reply)
        background_tasks.add_task(moderate_discussion_record, "reply", reply.id)
        return {"id": reply.id, "moderation_status": "published", "message": "Posted"}
    if db.get(Video, video_id) is None:
        raise HTTPException(status_code=404, detail="Video not found")
    issue_slugs = [issue_slug for issue_slug, in db.query(VideoIssue.issue_slug).filter_by(video_id=video_id).all()]
    post = DiscussionPost(
        author_id=user.id,
        author_label=user.display_name or "Community member",
        body=comment_body,
        moderation_status="published",
    )
    post.attachments.append(DiscussionAttachment(
        attachment_type="video", video_id=video_id, label="Watch discussion"
    ))
    for issue_slug in sorted(issue_slugs):
        post.attachments.append(DiscussionAttachment(
            attachment_type="issue", issue_slug=issue_slug, label="Related issue"
        ))
    if image_values:
        post.image = DiscussionImage(**image_values)
    db.add(post)
    db.commit()
    db.refresh(post)
    background_tasks.add_task(moderate_discussion_record, "post", post.id)
    return {"id": post.id, "moderation_status": "published", "message": "Posted"}


@router.get("/{post_id}/reddit-preview")
def get_reddit_preview(post_id: int, user: Optional[User] = Depends(get_optional_user),
                       db: Session = Depends(get_db)):
    row = db.query(DiscussionPost.body, DiscussionPost.author_id).filter(
        DiscussionPost.id == post_id, DiscussionPost.moderation_status == "published",
    ).first()
    if not row or row.author_id in _blocked_ids(user, db):
        raise HTTPException(status_code=404, detail="Discussion not found")
    url = (row.body or "").strip().rsplit(maxsplit=1)
    # Do not keep a database connection checked out while waiting on Reddit.
    db.close()
    return reddit_preview(url[-1]) if url else None


@router.get("/{post_id}", response_model=DiscussionDetailResponse)
def get_discussion(
    post_id: int,
    reply_limit: int = Query(50, ge=1, le=100),
    reply_offset: int = Query(0, ge=0),
    reply_order: Literal["oldest", "recent"] = Query("oldest"),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    blocked = _blocked_ids(user, db)
    row = _base_query(db).filter(DiscussionPost.id == post_id).first()
    if row is None or (row.author_id is not None and row.author_id in blocked):
        raise HTTPException(status_code=404, detail="Discussion not found")
    replies_query = db.query(DiscussionReply).options(
        joinedload(DiscussionReply.author),
        joinedload(DiscussionReply.image),
    ).filter_by(
        post_id=post_id, moderation_status="published"
    )
    if blocked:
        replies_query = replies_query.filter(~DiscussionReply.author_id.in_(blocked))
    total = replies_query.count()
    ordering = (DiscussionReply.created_at.desc(), DiscussionReply.id.desc()) if reply_order == "recent" else (DiscussionReply.created_at.asc(), DiscussionReply.id.asc())
    replies = replies_query.order_by(*ordering).offset(reply_offset).limit(reply_limit).all()
    post_engagement = _engagement_map("post", [row.id], db, user)[row.id]
    reply_engagement = _engagement_map("reply", [reply.id for reply in replies], db, user)
    return {
        **_post(row, total, db, user, post_engagement),
        "replies": [{
            "id": reply.id,
            "parent_reply_id": reply.parent_reply_id,
            "author": {
                "id": reply.author_id,
                "display_name": reply.author.display_name or "Community member",
                "is_demo": reply.author.email.startswith(DEMO_EMAIL_PREFIX),
            },
            "body": reply.body,
            "moderation_status": reply.moderation_status,
            "created_at": reply.created_at.isoformat(),
            "updated_at": reply.updated_at.isoformat(),
            "image": ({
                "url": f"/discussions/images/{reply.image.public_id}",
                "alt_text": reply.image.alt_text,
                "width": reply.image.width,
                "height": reply.image.height,
            } if reply.image else None),
            **reply_engagement[reply.id],
        } for reply in replies],
        "reply_limit": reply_limit,
        "reply_offset": reply_offset,
        "reply_total": total,
    }


def _owned_post(post_id: int, user: User, db: Session) -> DiscussionPost:
    post = db.query(DiscussionPost).filter(
        DiscussionPost.id == post_id,
        DiscussionPost.moderation_status.in_(("published", "pending")),
    ).first()
    if post is None:
        raise HTTPException(status_code=404, detail="Post not found")
    if post.author_id != user.id:
        raise HTTPException(status_code=403, detail="Only the post author can change this post")
    return post


@router.post("/{post_id}/video-summary-upload", response_model=StatusResponse)
async def upload_video_summary_fallback(
    post_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Queue one temporary owner-supplied file when TikTok blocks extraction."""
    _rate_limit(request, user, "discussions:video-summary-upload", POST_LIMIT, db)
    post = _owned_post(post_id, user, db)
    if post.video_link is None or post.video_link.provider != "tiktok":
        raise HTTPException(status_code=422, detail="Upload fallback is available for TikTok posts")
    summary = db.get(DiscussionVideoSummary, post_id)
    if summary is not None and summary.status in {"pending", "processing", "ready"}:
        detail = "Main points are already available" if summary.status == "ready" else "Transcription is already in progress"
        raise HTTPException(status_code=409, detail=detail)
    content_type = (file.content_type or "").split(";", 1)[0].lower()
    if content_type not in VIDEO_FALLBACK_CONTENT_TYPES:
        raise HTTPException(status_code=422, detail="Upload an MP4, MOV, WebM, MP3, M4A, or WAV file")

    temp_root = Path(tempfile.gettempdir()) / "wtp-video-summary-uploads"
    temp_root.mkdir(parents=True, exist_ok=True)
    suffix_by_type = {
        "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
        "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/wav": ".wav", "audio/x-wav": ".wav",
    }
    temp_path = temp_root / f"{uuid4().hex}{suffix_by_type[content_type]}"
    size = 0
    try:
        with temp_path.open("wb") as output:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > VIDEO_FALLBACK_MAX_BYTES:
                    raise HTTPException(status_code=413, detail="Video exceeds the 100 MB transcription limit")
                output.write(chunk)
        if size == 0:
            raise HTTPException(status_code=422, detail="The uploaded video is empty")
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    if summary is None:
        summary = DiscussionVideoSummary(post_id=post_id, points=[], status="pending")
        db.add(summary)
    else:
        summary.points = []
        summary.status = "pending"
        summary.error = None
        summary.updated_at = datetime.now(timezone.utc)
    db.commit()
    background_tasks.add_task(summarize_uploaded_video, post_id, str(temp_path))
    return {"status": "queued"}


@router.patch("/{post_id}", response_model=DiscussionPostItem)
def update_discussion(
    post_id: int,
    body: DiscussionUpdate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:update", POST_LIMIT, db)
    post = _owned_post(post_id, user, db)
    if not post.video_link:
        key = _link_key(None, body.body)
        _reject_duplicate(db, key, post.id)
        post.link_key = key
        _flush_discussion(db, post)
    post.body = body.body
    # Edited content must not remain public on the strength of an earlier review.
    # Keep it pending until the moderation task explicitly allows the new text.
    post.moderation_status = "pending"
    if body.issue_slug:
        issue = db.get(Issue, body.issue_slug)
        if issue is None:
            raise HTTPException(status_code=422, detail="Choose a reviewed WTP issue")
        issue_attachment = next(
            (item for item in post.attachments if item.attachment_type == "issue"),
            None,
        )
        if issue_attachment is None:
            post.attachments.append(DiscussionAttachment(
                attachment_type="issue", issue_slug=issue.slug, label=issue.title
            ))
        else:
            issue_attachment.issue_slug = issue.slug
            issue_attachment.label = issue.title
    db.commit()
    db.refresh(post)
    background_tasks.add_task(moderate_discussion_record, "post", post.id)
    reply_count = db.query(DiscussionReply).filter_by(
        post_id=post.id, moderation_status="published"
    ).count()
    return _post(post, reply_count, db, user)


@router.delete("/{post_id}", response_model=StatusResponse)
def delete_discussion(
    post_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:delete", POST_LIMIT, db)
    post = _owned_post(post_id, user, db)
    post.moderation_status = "removed"
    db.commit()
    return {"status": "deleted"}


@router.post("/{post_id}/replies", status_code=status.HTTP_201_CREATED, response_model=ReplyCreatedResponse)
def create_reply(
    post_id: int,
    body: ReplyCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:reply", REPLY_LIMIT, db)
    post = db.query(DiscussionPost).filter_by(id=post_id, moderation_status="published").first()
    if post is None:
        raise HTTPException(status_code=404, detail="Discussion not found")
    if post.author_id is not None and db.query(DiscussionBlock).filter_by(blocker_id=post.author_id, blocked_id=user.id).first():
        raise HTTPException(status_code=403, detail="Reply is not permitted")
    if body.parent_reply_id is not None:
        parent = db.query(DiscussionReply).filter_by(id=body.parent_reply_id, post_id=post_id, moderation_status="published").first()
        if parent is None:
            raise HTTPException(status_code=400, detail="Parent reply is invalid")
    image_values = _validated_image(body.image_base64, body.image_content_type, body.image_alt_text)
    if not body.body and not image_values:
        raise HTTPException(status_code=422, detail="Add a comment or image")
    reply = DiscussionReply(
        post_id=post_id,
        parent_reply_id=body.parent_reply_id,
        author_id=user.id,
        body=body.body or "Shared an image.",
        moderation_status="published",
    )
    if image_values:
        reply.image = DiscussionImage(**image_values)
    db.add(reply)
    post.reply_count = db.query(DiscussionReply).filter_by(post_id=post_id, moderation_status="published").count()
    db.commit()
    db.refresh(reply)
    background_tasks.add_task(moderate_discussion_record, "reply", reply.id)
    return {"id": reply.id, "post_id": post_id, "moderation_status": reply.moderation_status}


def _actionable_post(post_id: int, user: User, db: Session) -> DiscussionPost:
    post = db.query(DiscussionPost).filter_by(id=post_id, moderation_status="published").first()
    if post is None:
        raise HTTPException(status_code=404, detail="Discussion not found")
    if post.author_id is not None and db.query(DiscussionBlock).filter_by(blocker_id=post.author_id, blocked_id=user.id).first():
        raise HTTPException(status_code=403, detail="This action is not permitted")
    return post


@router.put("/{post_id}/reactions/{reaction}", response_model=ReactionResponse)
def add_reaction(
    post_id: int,
    reaction: Literal["like", "insightful", "disagree"],
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    post = _actionable_post(post_id, user, db)
    row = db.query(DiscussionReaction).filter_by(
        user_id=user.id, target_type="post", target_id=post_id, reaction=reaction
    ).first()
    if row is None:
        db.add(DiscussionReaction(user_id=user.id, target_type="post", target_id=post_id, reaction=reaction))
        opposite = "disagree" if reaction == "like" else "like" if reaction == "disagree" else None
        if opposite:
            db.query(DiscussionReaction).filter_by(
                user_id=user.id, target_type="post", target_id=post_id, reaction=opposite
            ).delete()
        db.commit()
    return {"reaction": reaction, "enabled": True, "reactions": _engagement(post, db, user)["reactions"]}


@router.delete("/{post_id}/reactions/{reaction}", response_model=ReactionResponse)
def remove_reaction(
    post_id: int,
    reaction: Literal["like", "insightful", "disagree"],
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    post = _actionable_post(post_id, user, db)
    row = db.query(DiscussionReaction).filter_by(
        user_id=user.id, target_type="post", target_id=post_id, reaction=reaction
    ).first()
    if row:
        db.delete(row)
        db.commit()
    return {"reaction": reaction, "enabled": False, "reactions": _engagement(post, db, user)["reactions"]}


@router.put("/{post_id}/bookmark", response_model=BookmarkResponse)
def add_bookmark(
    post_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    _actionable_post(post_id, user, db)
    if db.query(DiscussionBookmark).filter_by(user_id=user.id, post_id=post_id).first() is None:
        db.add(DiscussionBookmark(user_id=user.id, post_id=post_id))
        db.commit()
    return {"bookmarked": True}


@router.delete("/{post_id}/bookmark", response_model=BookmarkResponse)
def remove_bookmark(
    post_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    _actionable_post(post_id, user, db)
    row = db.query(DiscussionBookmark).filter_by(user_id=user.id, post_id=post_id).first()
    if row:
        db.delete(row)
        db.commit()
    return {"bookmarked": False}


def _actionable_reply(reply_id: int, user: User, db: Session) -> DiscussionReply:
    reply = db.query(DiscussionReply).options(joinedload(DiscussionReply.post)).filter_by(
        id=reply_id, moderation_status="published"
    ).first()
    if reply is None or reply.post.moderation_status != "published":
        raise HTTPException(status_code=404, detail="Comment not found")
    if reply.author_id is not None and db.query(DiscussionBlock).filter_by(
        blocker_id=reply.author_id, blocked_id=user.id
    ).first():
        raise HTTPException(status_code=403, detail="This action is not permitted")
    return reply


@router.put("/replies/{reply_id}/reactions/{reaction}", response_model=ReactionResponse)
def add_reply_reaction(
    reply_id: int,
    reaction: Literal["like", "insightful", "disagree"],
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    _actionable_reply(reply_id, user, db)
    row = db.query(DiscussionReaction).filter_by(
        user_id=user.id, target_type="reply", target_id=reply_id, reaction=reaction
    ).first()
    if row is None:
        db.add(DiscussionReaction(user_id=user.id, target_type="reply", target_id=reply_id, reaction=reaction))
        opposite = "disagree" if reaction == "like" else "like" if reaction == "disagree" else None
        if opposite:
            db.query(DiscussionReaction).filter_by(
                user_id=user.id, target_type="reply", target_id=reply_id, reaction=opposite
            ).delete()
        db.commit()
    return {"reaction": reaction, "enabled": True, "reactions": _reply_engagement(reply_id, db, user)["reactions"]}


@router.delete("/replies/{reply_id}/reactions/{reaction}", response_model=ReactionResponse)
def remove_reply_reaction(
    reply_id: int,
    reaction: Literal["like", "insightful", "disagree"],
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    _actionable_reply(reply_id, user, db)
    row = db.query(DiscussionReaction).filter_by(
        user_id=user.id, target_type="reply", target_id=reply_id, reaction=reaction
    ).first()
    if row:
        db.delete(row)
        db.commit()
    return {"reaction": reaction, "enabled": False, "reactions": _reply_engagement(reply_id, db, user)["reactions"]}


@router.put("/replies/{reply_id}/bookmark", response_model=BookmarkResponse)
def add_reply_bookmark(
    reply_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    _actionable_reply(reply_id, user, db)
    if db.query(DiscussionReplyBookmark).filter_by(user_id=user.id, reply_id=reply_id).first() is None:
        db.add(DiscussionReplyBookmark(user_id=user.id, reply_id=reply_id))
        db.commit()
    return {"bookmarked": True}


@router.delete("/replies/{reply_id}/bookmark", response_model=BookmarkResponse)
def remove_reply_bookmark(
    reply_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:engagement", ENGAGEMENT_LIMIT, db)
    _actionable_reply(reply_id, user, db)
    row = db.query(DiscussionReplyBookmark).filter_by(user_id=user.id, reply_id=reply_id).first()
    if row:
        db.delete(row)
        db.commit()
    return {"bookmarked": False}


@router.get("/users/{followed_user_id}/follow", response_model=FollowResponse)
def get_follow_status(followed_user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"following": db.query(DiscussionFollow.id).filter_by(follower_id=user.id, followed_id=followed_user_id).first() is not None}


@router.put("/users/{followed_user_id}/follow", response_model=FollowResponse)
def follow_user(followed_user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if followed_user_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot follow yourself")
    if db.get(User, followed_user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    if db.query(DiscussionFollow.id).filter_by(follower_id=user.id, followed_id=followed_user_id).first() is None:
        db.add(DiscussionFollow(follower_id=user.id, followed_id=followed_user_id))
        db.commit()
    return {"following": True}


@router.delete("/users/{followed_user_id}/follow", response_model=FollowResponse)
def unfollow_user(followed_user_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(DiscussionFollow).filter_by(follower_id=user.id, followed_id=followed_user_id).delete()
    db.commit()
    return {"following": False}


@router.post("/reports", status_code=status.HTTP_201_CREATED, response_model=StatusResponse)
def create_report(
    body: ReportCreate,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:report", REPORT_LIMIT, db)
    target_exists = {
        "post": db.get(DiscussionPost, body.target_id),
        "reply": db.get(DiscussionReply, body.target_id),
        "user": db.get(User, body.target_id),
    }[body.target_type]
    if target_exists is None:
        raise HTTPException(status_code=404, detail="Report target not found")
    report = DiscussionReport(
        reporter_id=user.id,
        target_type=body.target_type,
        target_id=body.target_id,
        reason=body.reason,
        details=body.details,
    )
    db.add(report)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Target already reported")
    return {"status": "received"}


@router.post("/blocks/{blocked_user_id}", status_code=status.HTTP_201_CREATED, response_model=StatusResponse)
def block_user(
    blocked_user_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _rate_limit(request, user, "discussions:block", BLOCK_LIMIT, db)
    if blocked_user_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot block yourself")
    if db.get(User, blocked_user_id) is None:
        raise HTTPException(status_code=404, detail="User not found")
    row = db.query(DiscussionBlock).filter_by(blocker_id=user.id, blocked_id=blocked_user_id).first()
    if row is None:
        db.add(DiscussionBlock(blocker_id=user.id, blocked_id=blocked_user_id))
        db.commit()
    return {"status": "blocked"}






