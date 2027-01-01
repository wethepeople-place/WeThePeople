"""Public, read-only Watch video endpoints."""

import base64
import hashlib
import hmac
import json
import logging
import os
import random
import re
import secrets
import textwrap
from io import BytesIO
from dataclasses import dataclass
from datetime import datetime, timezone
from html import escape, unescape
from html.parser import HTMLParser
from pathlib import Path
from threading import RLock
from typing import Callable
from urllib.parse import parse_qs, quote, urlparse

from cachetools import TTLCache, cached
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, UnidentifiedImageError
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import SQLAlchemyError
import requests
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session, joinedload, selectinload

from models.database import SessionLocal, get_db
from models.auth_models import User
from models.issue_models import Issue, Video, VideoBill, VideoDislike, VideoIssue, VideoLike, VideoSave
from models.response_schemas import VideoInteractionState, VideoInteractionUpdate, VideoItem, VideoSharePreview, VideosResponse
from models.social_models import DiscussionAttachment, DiscussionBookmark, DiscussionFollow, DiscussionPost, DiscussionReaction, DiscussionReply, DiscussionVideoLink, DiscussionVideoSummary
from routers.issues import _source
from services.watch_phase4c_production_media import production_metadata
from services.media_download import download_media
from services.jwt_auth import get_current_user, get_optional_user
from services.rate_limit_store import check_rate_limit
from services.video_summaries import _webshare_proxy_url

router = APIRouter(prefix="/videos", tags=["videos"])
logger = logging.getLogger(__name__)
PUBLIC_WEB_ORIGIN = os.getenv("WTP_PUBLIC_WEB_ORIGIN", "https://wethepeople.place").rstrip("/")
CURSOR_SECRET = os.getenv("WTP_VIDEO_CURSOR_SECRET", "development-only-watch-cursor").encode()
WATCH_FIXTURE_PATH = Path(__file__).resolve().parents[1] / "data" / "watch_housing_rent.json"
COMMUNITY_VIDEO_ID = re.compile(r"^community-([1-9][0-9]*)$")
PROVIDER_LABELS = {"youtube": "YouTube", "tiktok": "TikTok", "facebook": "Facebook", "instagram": "Instagram"}
YOUTUBE_PAGE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TIKTOK_PAGE_HOSTS = {"tiktok.com", "www.tiktok.com", "m.tiktok.com", "vm.tiktok.com", "vt.tiktok.com"}
TIKTOK_IMAGE_HOST_SUFFIXES = ("tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com", "byteimg.com", "ibytedtos.com")
TIKTOK_META_TAG = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
TIKTOK_META_KIND = re.compile(r"(?:property|name)\s*=\s*[\"'](?:og:image|twitter:image)[\"']", re.IGNORECASE)
TIKTOK_META_CONTENT = re.compile(r"content\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
TIKTOK_JSON_COVER = re.compile(r'"(?:cover|originCover|dynamicCover)"\s*:\s*"([^"]+)"')
FACEBOOK_PAGE_HOSTS = {"facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com"}
FACEBOOK_IMAGE_HOST_SUFFIXES = ("fbcdn.net", "fbsbx.com")
FACEBOOK_META_TAG = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
FACEBOOK_META_KIND = re.compile(r"(?:property|name)\s*=\s*[\"'](?:og:image|twitter:image)[\"']", re.IGNORECASE)
FACEBOOK_META_CONTENT = re.compile(r"content\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
FACEBOOK_IMG_TAG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
FACEBOOK_IMG_SRC = re.compile(r"src\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
FACEBOOK_JSON_IMAGE = re.compile(r'"(?:thumbnailImage|preferred_thumbnail|image)"[^{}]{0,500}?"uri"\s*:\s*"([^"]+)"')
POSTER_SIZE = (640, 360)
POSTER_IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/webp", "image/avif"})
POSTER_HTML_TYPES = frozenset({"text/html"})
POSTER_AGENT = {"User-Agent": "WeThePeople-WatchPoster/1.0 (+https://wethepeople.place)"}
POSTER_MAX_BYTES = 2_000_000


@dataclass(frozen=True)
class _VideoFeedCandidate:
    item_id: int | str
    issue_slug: str


def _fixture_metadata(video_id: str) -> tuple[dict | None, dict | None]:
    """Return metadata only through the explicit development or production gate."""
    if os.getenv("WTP_ENV") == "production":
        return production_metadata(video_id, embed_enabled=os.getenv("WTP_ENABLE_PRODUCTION_WATCH_EMBED") == "true")
    if os.getenv("WTP_ENV") != "development" or os.getenv("WTP_ENABLE_DEVELOPMENT_WATCH_EMBED") != "true":
        return None, None
    try:
        payload = json.loads(WATCH_FIXTURE_PATH.read_text(encoding="utf-8"))
        record = next(item for item in payload.get("videos", ()) if item.get("video_id") == video_id)
        return record.get("delivery"), record.get("accessibility")
    except (OSError, ValueError, StopIteration, TypeError):
        return None, None


def _fixture_delivery(video_id: str) -> dict | None:
    """Return optional delivery metadata without adding it to the database schema."""
    delivery, _ = _fixture_metadata(video_id)
    try:
        if not isinstance(delivery, dict):
            return None
        canonical_url = delivery.get("canonical_url")
        poster_url = delivery.get("poster_url")
        mode = delivery.get("mode")
        if mode not in {"official_embed", "hosted_video", "link_out"} or not isinstance(canonical_url, str) or not canonical_url.startswith("https://"):
            return None
        if mode == "official_embed" and not all(delivery.get(field) for field in ("provider", "provider_video_id", "source_label")):
            return {"mode": "link_out", "canonical_url": canonical_url, "development_only": bool(delivery.get("development_only"))}
        if poster_url is not None and (
            not isinstance(poster_url, str)
            or not poster_url.startswith("/watch-thumbnails/")
            or not poster_url.endswith((".jpg", ".webp"))
            or ".." in poster_url
        ):
            delivery = {key: value for key, value in delivery.items() if key != "poster_url"}
        return delivery
    except (OSError, ValueError, StopIteration, TypeError):
        return None


def _fixture_accessibility(video_id: str) -> dict | None:
    """Return environment-authorized accessibility metadata from the fixture."""
    _, accessibility = _fixture_metadata(video_id)
    try:
        if not isinstance(accessibility, dict):
            return None
        transcript_url = accessibility.get("official_transcript_url")
        if accessibility.get("text_kind") not in {"overview", "transcript"} or not isinstance(transcript_url, str) or not transcript_url.startswith("https://") or not accessibility.get("official_transcript_label"):
            return None
        return accessibility
    except (OSError, ValueError, StopIteration, TypeError):
        return None


def _cursor(offset: int, seed: str) -> str:
    payload = json.dumps({"v": 3, "o": offset, "s": seed}, separators=(",", ":"), sort_keys=True).encode()
    signature = hmac.new(CURSOR_SECRET, payload, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(payload + signature).decode().rstrip("=")


def _decode_cursor(value: str) -> tuple[int, str]:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
        payload, signature = raw[:-32], raw[-32:]
        if not hmac.compare_digest(signature, hmac.new(CURSOR_SECRET, payload, hashlib.sha256).digest()):
            raise ValueError
        data = json.loads(payload)
        if data.get("v") != 3:
            raise ValueError
        offset = int(data["o"])
        seed = data["s"]
        if offset < 0 or not isinstance(seed, str) or not re.fullmatch(r"[0-9a-f]{16}", seed):
            raise ValueError
        return offset, seed
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise HTTPException(status_code=400, detail="Invalid video cursor") from None


def _mix_issue_categories(
    items: list[tuple[str, object]],
    seed: str,
    issue_slug_for: Callable[[str, object], str] | None = None,
) -> list[tuple[str, object]]:
    """Pin the newest community share, then rotate the remaining issue categories."""
    remaining = list(items)
    featured: list[tuple[str, object]] = []
    if remaining and remaining[0][0] == "community":
        featured.append(remaining.pop(0))

    groups: dict[str, list[tuple[str, object]]] = {}
    for origin, value in remaining:
        issue_slug = issue_slug_for(origin, value) if issue_slug_for else (
            value[3].slug if origin == "community" else value.issue_links[0].issue.slug
        )
        groups.setdefault(issue_slug, []).append((origin, value))
    categories = sorted(groups)
    random.Random(seed).shuffle(categories)
    mixed: list[tuple[str, object]] = []
    while categories:
        next_categories = []
        for issue_slug in categories:
            group = groups[issue_slug]
            mixed.append(group.pop(0))
            if group:
                next_categories.append(issue_slug)
        categories = next_categories
    return [*featured, *mixed]


def _share_preview(row: Video) -> dict:
    item = _serialize(row)
    return {
        "video_id": row.video_id,
        "content_origin": "reviewed",
        "content_origin": "reviewed",
        "canonical_url": f"{PUBLIC_WEB_ORIGIN}/watch/{quote(row.video_id, safe='')}",
        "title": f"{row.caption} | WeThePeople.place",
        "description": f"{row.creator_label} · {item['issue']['title']} · Source: {item['source']['publisher']}",
        "image_url": f"{PUBLIC_WEB_ORIGIN}/og-image.png",
        "source": item["source"],
    }


def _query(db: Session):
    return db.query(Video).options(
        joinedload(Video.source),
        selectinload(Video.issue_links).joinedload(VideoIssue.issue),
        selectinload(Video.bill_links).joinedload(VideoBill.bill),
    )


def _discussion_post_ids(db: Session, row: Video) -> list[int]:
    direct = db.query(DiscussionAttachment.post_id).join(DiscussionPost).filter(
        DiscussionAttachment.attachment_type == "video",
        DiscussionAttachment.video_id == row.video_id,
        DiscussionPost.moderation_status == "published",
    ).order_by(DiscussionAttachment.post_id).all()
    return [post_id for post_id, in direct]


def _interaction_state(db: Session, row: Video, user: User | None) -> dict:
    post_ids = _discussion_post_ids(db, row)
    reply_count = db.query(DiscussionReply).filter(
        DiscussionReply.post_id.in_(post_ids), DiscussionReply.moderation_status == "published"
    ).count() if post_ids else 0
    return {
        "discussion_post_id": post_ids[0] if post_ids else None,
        "discussion_count": len(post_ids) + reply_count,
        "like_count": db.query(VideoLike).filter(VideoLike.video_id == row.video_id).count(),
        "dislike_count": db.query(VideoDislike).filter(VideoDislike.video_id == row.video_id).count(),
        "liked": bool(user and db.query(VideoLike.id).filter_by(video_id=row.video_id, user_id=user.id).first()),
        "disliked": bool(user and db.query(VideoDislike.id).filter_by(video_id=row.video_id, user_id=user.id).first()),
        "saved": bool(user and db.query(VideoSave.id).filter_by(video_id=row.video_id, user_id=user.id).first()),
    }


def _community_interaction_states(db: Session, post_ids: list[int], user: User | None) -> dict[int, dict]:
    if not post_ids:
        return {}
    states = {
        post_id: {
            "discussion_post_id": post_id,
            "discussion_count": 0,
            "like_count": 0,
            "dislike_count": 0,
            "liked": False,
            "disliked": False,
            "saved": False,
        }
        for post_id in post_ids
    }
    for post_id, count in (
        db.query(DiscussionReply.post_id, func.count(DiscussionReply.id))
        .filter(
            DiscussionReply.post_id.in_(post_ids),
            DiscussionReply.moderation_status == "published",
        )
        .group_by(DiscussionReply.post_id)
        .all()
    ):
        states[post_id]["discussion_count"] = count
    for target_id, reaction, count in (
        db.query(
            DiscussionReaction.target_id,
            DiscussionReaction.reaction,
            func.count(DiscussionReaction.id),
        )
        .filter(
            DiscussionReaction.target_type == "post",
            DiscussionReaction.target_id.in_(post_ids),
            DiscussionReaction.reaction.in_(("like", "disagree")),
        )
        .group_by(DiscussionReaction.target_id, DiscussionReaction.reaction)
        .all()
    ):
        states[target_id]["like_count" if reaction == "like" else "dislike_count"] = count
    if user is not None:
        for target_id, reaction in (
            db.query(DiscussionReaction.target_id, DiscussionReaction.reaction)
            .filter(
                DiscussionReaction.user_id == user.id,
                DiscussionReaction.target_type == "post",
                DiscussionReaction.target_id.in_(post_ids),
                DiscussionReaction.reaction.in_(("like", "disagree")),
            )
            .all()
        ):
            states[target_id]["liked" if reaction == "like" else "disliked"] = True
        for post_id, in (
            db.query(DiscussionBookmark.post_id)
            .filter(DiscussionBookmark.user_id == user.id, DiscussionBookmark.post_id.in_(post_ids))
            .all()
        ):
            states[post_id]["saved"] = True
    return states


def _reviewed_interaction_states(db: Session, video_ids: list[str], user: User | None) -> dict[str, dict]:
    if not video_ids:
        return {}
    post_ids_by_video: dict[str, list[int]] = {video_id: [] for video_id in video_ids}
    for video_id, post_id in (
        db.query(DiscussionAttachment.video_id, DiscussionAttachment.post_id)
        .join(DiscussionPost, DiscussionPost.id == DiscussionAttachment.post_id)
        .filter(
            DiscussionAttachment.attachment_type == "video",
            DiscussionAttachment.video_id.in_(video_ids),
            DiscussionPost.moderation_status == "published",
        )
        .order_by(DiscussionAttachment.video_id, DiscussionAttachment.post_id)
        .all()
    ):
        post_ids_by_video[video_id].append(post_id)
    all_post_ids = [post_id for post_ids in post_ids_by_video.values() for post_id in post_ids]
    reply_counts = {}
    if all_post_ids:
        reply_counts = {
            post_id: count
            for post_id, count in (
                db.query(DiscussionReply.post_id, func.count(DiscussionReply.id))
                .filter(
                    DiscussionReply.post_id.in_(all_post_ids),
                    DiscussionReply.moderation_status == "published",
                )
                .group_by(DiscussionReply.post_id)
                .all()
            )
        }
    like_counts = dict(
        db.query(VideoLike.video_id, func.count(VideoLike.id))
        .filter(VideoLike.video_id.in_(video_ids))
        .group_by(VideoLike.video_id)
        .all()
    )
    dislike_counts = dict(
        db.query(VideoDislike.video_id, func.count(VideoDislike.id))
        .filter(VideoDislike.video_id.in_(video_ids))
        .group_by(VideoDislike.video_id)
        .all()
    )
    liked: set[str] = set()
    disliked: set[str] = set()
    saved: set[str] = set()
    if user is not None:
        liked = {
            video_id for video_id, in db.query(VideoLike.video_id).filter(
                VideoLike.user_id == user.id, VideoLike.video_id.in_(video_ids)
            ).all()
        }
        disliked = {
            video_id for video_id, in db.query(VideoDislike.video_id).filter(
                VideoDislike.user_id == user.id, VideoDislike.video_id.in_(video_ids)
            ).all()
        }
        saved = {
            video_id for video_id, in db.query(VideoSave.video_id).filter(
                VideoSave.user_id == user.id, VideoSave.video_id.in_(video_ids)
            ).all()
        }
    return {
        video_id: {
            "discussion_post_id": post_ids_by_video[video_id][0] if post_ids_by_video[video_id] else None,
            "discussion_count": len(post_ids_by_video[video_id]) + sum(
                reply_counts.get(post_id, 0) for post_id in post_ids_by_video[video_id]
            ),
            "like_count": like_counts.get(video_id, 0),
            "dislike_count": dislike_counts.get(video_id, 0),
            "liked": video_id in liked,
            "disliked": video_id in disliked,
            "saved": video_id in saved,
        }
        for video_id in video_ids
    }


def _serialize(row: Video, interaction: dict | None = None) -> dict:
    accessibility = _fixture_accessibility(row.video_id)
    summary_points = accessibility.get("overview_points", []) if accessibility and accessibility.get("text_kind") == "overview" else []
    if len(row.issue_links) != 1 or row.issue_links[0].issue is None:
        raise HTTPException(status_code=503, detail="Video issue metadata is incomplete")
    issue = row.issue_links[0].issue
    bills = sorted(
        (link.bill for link in row.bill_links if link.bill is not None),
        key=lambda bill: bill.bill_id,
    )
    return {
        "video_id": row.video_id,
        "creator_label": row.creator_label,
        "creator_user_id": None,
        "caption": row.caption,
        "transcript": row.transcript,
        "captions_url": row.captions_url,
        "media_url": row.media_url,
        "delivery": _fixture_delivery(row.video_id),
        "accessibility": accessibility,
        "summary_points": summary_points,
        "summary_status": "ready" if summary_points else "unavailable",
        "published_at": row.published_at.isoformat(),
        "source": _source(row.source),
        "issue": {"slug": issue.slug, "title": issue.title},
        "bills": [{"bill_id": bill.bill_id, "title": bill.title} for bill in bills],
        "viewer_is_author": False,
        **(interaction or {"discussion_post_id": None, "discussion_count": 0, "like_count": 0, "dislike_count": 0, "liked": False, "disliked": False, "saved": False}),
    }


def _eligible_community_video_query(query):
    return query.filter(
        DiscussionPost.moderation_status == "published",
        ~or_(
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
        ),
    )


def _community_query(db: Session):
    return _eligible_community_video_query(
        db.query(DiscussionPost, DiscussionVideoLink, DiscussionAttachment, Issue)
        .join(DiscussionVideoLink, DiscussionVideoLink.post_id == DiscussionPost.id)
        .join(
            DiscussionAttachment,
            and_(
                DiscussionAttachment.post_id == DiscussionPost.id,
                DiscussionAttachment.attachment_type == "issue",
            ),
        )
        .join(Issue, Issue.slug == DiscussionAttachment.issue_slug)
    )


def _community_candidate_query(db: Session):
    """Select only ordering identities; hydrate full cards after page slicing."""
    return _eligible_community_video_query(
        db.query(DiscussionPost.id, DiscussionAttachment.issue_slug)
        .join(DiscussionVideoLink, DiscussionVideoLink.post_id == DiscussionPost.id)
        .join(
            DiscussionAttachment,
            and_(
                DiscussionAttachment.post_id == DiscussionPost.id,
                DiscussionAttachment.attachment_type == "issue",
            ),
        )
    )


def _community_row(db: Session, post_id: int):
    return _community_query(db).filter(DiscussionPost.id == post_id).first()


def _community_caption(post: DiscussionPost, provider_label: str, issue: Issue) -> str:
    neutral = re.fullmatch(r"Shared a [A-Za-z]+ video\.", post.body.strip())
    return f"{provider_label} video about {issue.title}" if neutral else post.body.strip()


def _serialize_community(
    db: Session,
    row,
    user: User | None = None,
    *,
    interaction: dict | None = None,
    summary: DiscussionVideoSummary | None = None,
    summary_loaded: bool = False,
) -> dict:
    post, video_link, _, issue = row
    provider_label = PROVIDER_LABELS[video_link.provider]
    video_id = f"community-{post.id}"
    if interaction is None:
        interaction = _community_interaction_states(db, [post.id], user)[post.id]
    delivery_mode = "official_embed" if video_link.provider in {"youtube", "tiktok", "facebook"} else "link_out"
    poster_url = (
        f"/videos/community/{post.id}/poster"
        if video_link.provider in {"youtube", "tiktok", "facebook"}
        else None
    )
    if not summary_loaded:
        summary = db.get(DiscussionVideoSummary, post.id)
    summary_points = (
        summary.points
        if summary and summary.status == "ready" and isinstance(summary.points, list)
        else []
    )
    summary_status = summary.status if summary else "pending"
    return {
        "video_id": video_id,
        "content_origin": "community",
        "creator_label": post.author_label,
        "creator_user_id": post.author_id,
        "caption": _community_caption(post, provider_label, issue),
        "transcript": None,
        "captions_url": None,
        "media_url": video_link.canonical_url,
        "delivery": {
            "mode": delivery_mode,
            "provider": video_link.provider,
            "provider_video_id": video_link.provider_video_id,
            "canonical_url": video_link.canonical_url,
            "frame_aspect": video_link.frame_aspect,
            "frame_ratio": video_link.frame_ratio,
            "poster_url": poster_url,
            "source_label": provider_label,
            "development_only": False,
        },
        "accessibility": None,
        "summary_points": summary_points,
        "summary_status": summary_status,
        "published_at": post.created_at.isoformat(),
        "source": {
            "url": video_link.canonical_url,
            "publisher": provider_label,
            "retrieved_at": video_link.created_at.isoformat(),
        },
        "issue": {"slug": issue.slug, "title": issue.title},
        "bills": [],
        **interaction,
        "viewer_is_author": bool(user and post.author_id == user.id),
    }


@router.get("", response_model=VideosResponse)
def list_videos(
    cursor: str | None = None,
    limit: int = Query(25, ge=1, le=100),
    issue_slug: str | None = Query(None, min_length=1, max_length=100),
    author_id: int | None = Query(None, ge=1),
    following: bool = Query(default=False),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    offset, feed_seed = _decode_cursor(cursor) if cursor else (0, secrets.token_hex(8))
    community_query = _community_candidate_query(db)
    reviewed_query = db.query(Video.video_id, VideoIssue.issue_slug).join(
        VideoIssue, VideoIssue.video_id == Video.video_id
    )
    selected_author_id = author_id if isinstance(author_id, int) and not isinstance(author_id, bool) else None
    if selected_author_id is not None:
        community_query = community_query.filter(DiscussionPost.author_id == selected_author_id)
    if following:
        if user is None:
            raise HTTPException(status_code=401, detail="Sign in to view videos from people you follow")
        followed_ids = db.query(DiscussionFollow.followed_id).filter(DiscussionFollow.follower_id == user.id)
        community_query = community_query.filter(DiscussionPost.author_id.in_(followed_ids))
    if issue_slug:
        # Both community and reviewed videos already carry a canonical Issue
        # relationship. Filter on that stored identity; never reclassify or
        # guess from captions while serving an Issue Hub.
        community_query = community_query.filter(DiscussionAttachment.issue_slug == issue_slug)
        reviewed_query = reviewed_query.filter(VideoIssue.issue_slug == issue_slug)
    # Community shares form the live, newest-first feed. The small reviewed
    # catalog follows in its editorial order, preserving its existing contract.
    community = [
        ("community", _VideoFeedCandidate(post_id, candidate_issue_slug))
        for post_id, candidate_issue_slug in community_query.order_by(
            DiscussionPost.created_at.desc(), DiscussionPost.id.desc()
        ).all()
    ]
    reviewed = [] if following or selected_author_id is not None else [
        ("reviewed", _VideoFeedCandidate(video_id, candidate_issue_slug))
        for video_id, candidate_issue_slug in reviewed_query.order_by(
            Video.sort_order.asc(), Video.published_at.desc(), Video.video_id.asc()
        ).all()
    ]
    ordered = _mix_issue_categories(
        [*community, *reviewed],
        feed_seed,
        issue_slug_for=lambda _origin, candidate: candidate.issue_slug,
    )
    page = ordered[offset:offset + limit]
    community_ids = list(dict.fromkeys(
        int(candidate.item_id) for origin, candidate in page if origin == "community"
    ))
    reviewed_ids = list(dict.fromkeys(
        str(candidate.item_id) for origin, candidate in page if origin == "reviewed"
    ))
    community_rows = {
        row[0].id: row for row in (
            _community_query(db).filter(DiscussionPost.id.in_(community_ids)).all()
            if community_ids else []
        )
    }
    reviewed_rows = {
        row.video_id: row for row in (
            _query(db).filter(Video.video_id.in_(reviewed_ids)).all()
            if reviewed_ids else []
        )
    }
    community_states = _community_interaction_states(db, community_ids, user)
    reviewed_states = _reviewed_interaction_states(db, reviewed_ids, user)
    summaries = {
        row.post_id: row for row in (
            db.query(DiscussionVideoSummary).filter(DiscussionVideoSummary.post_id.in_(community_ids)).all()
            if community_ids else []
        )
    }
    videos = []
    for origin, candidate in page:
        if origin == "community":
            post_id = int(candidate.item_id)
            row = community_rows.get(post_id)
            if row is None:
                raise HTTPException(status_code=503, detail="Community video changed while loading the feed")
            videos.append(_serialize_community(
                db,
                row,
                user,
                interaction=community_states[post_id],
                summary=summaries.get(post_id),
                summary_loaded=True,
            ))
        else:
            video_id = str(candidate.item_id)
            row = reviewed_rows.get(video_id)
            if row is None:
                raise HTTPException(status_code=503, detail="Reviewed video changed while loading the feed")
            videos.append(_serialize(row, reviewed_states[video_id]))
    next_offset = offset + len(page)
    has_more = next_offset < len(ordered)
    return {
        "total": len(ordered),
        "videos": videos,
        "next_cursor": _cursor(next_offset, feed_seed) if has_more else None,
        "has_more": has_more,
    }


@router.get("/saved", response_model=VideosResponse)
def list_saved_videos(limit: int = Query(25, ge=1, le=25), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Return only the authenticated viewer's private saved-video collection."""
    community_bookmarks = (
        db.query(DiscussionBookmark)
        .join(DiscussionPost, DiscussionPost.id == DiscussionBookmark.post_id)
        .join(DiscussionVideoLink, DiscussionVideoLink.post_id == DiscussionPost.id)
        .filter(DiscussionBookmark.user_id == user.id, DiscussionPost.moderation_status == "published")
        .order_by(DiscussionBookmark.created_at.desc(), DiscussionBookmark.id.desc())
        .limit(limit)
        .all()
    )
    community_rows = [row for bookmark in community_bookmarks if (row := _community_row(db, bookmark.post_id)) is not None]
    reviewed_total = db.query(VideoSave).filter(VideoSave.user_id == user.id).count()
    reviewed_rows = (
        _query(db)
        .join(VideoSave, VideoSave.video_id == Video.video_id)
        .filter(VideoSave.user_id == user.id)
        .order_by(VideoSave.created_at.desc(), Video.video_id.asc())
        .limit(max(0, limit - len(community_rows)))
        .all()
    )
    videos = [*[_serialize_community(db, row, user) for row in community_rows], *[_serialize(row, _interaction_state(db, row, user)) for row in reviewed_rows]]
    total = len(community_rows) + reviewed_total
    return {
        "total": total,
        "videos": videos,
        "next_cursor": None,
        "has_more": total > len(videos),
    }


def _youtube_video_id(raw_url: str) -> str:
    parsed = urlparse(raw_url.strip())
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port is not None
        or host not in YOUTUBE_PAGE_HOSTS
    ):
        raise ValueError("Untrusted YouTube URL")
    parts = [part for part in parsed.path.split("/") if part]
    video_id = None
    if host == "youtu.be":
        video_id = parts[0] if len(parts) == 1 else None
    elif parsed.path == "/watch":
        video_id = parse_qs(parsed.query).get("v", [None])[0]
    elif len(parts) == 2 and parts[0] in {"shorts", "embed"}:
        video_id = parts[1]
    if not video_id or not YOUTUBE_ID.fullmatch(video_id):
        raise ValueError("Invalid YouTube URL")
    return video_id


def _fetch_youtube_poster(video_id: str) -> tuple[bytes, str]:
    if not YOUTUBE_ID.fullmatch(video_id):
        raise ValueError("Invalid YouTube video ID")
    # The initial URL is fixed except for the validated video ID.
    return download_media(
        f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        validate_url=lambda url: url,
        headers=POSTER_AGENT,
        max_bytes=1_500_000,
        content_types=frozenset({"image/jpeg"}),
        max_redirects=0,
    )


def _validated_tiktok_page_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port is not None
        or (parsed.hostname or "").lower() not in TIKTOK_PAGE_HOSTS
    ):
        raise ValueError("Untrusted TikTok URL")
    return raw_url


def _validated_tiktok_image_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port is not None
        or not any(host == suffix or host.endswith(f".{suffix}") for suffix in TIKTOK_IMAGE_HOST_SUFFIXES)
    ):
        raise ValueError("Untrusted TikTok image URL")
    return raw_url


def _tiktok_thumbnail_url(raw_url: str) -> str:
    canonical_url = _validated_tiktok_page_url(raw_url)
    try:
        body, _ = download_media(
            "https://www.tiktok.com/oembed",
            validate_url=_validated_tiktok_page_url,
            params={"url": canonical_url},
            headers=POSTER_AGENT,
            max_bytes=128_000,
            content_types=frozenset({"application/json"}),
            max_redirects=0,
        )
        thumbnail_url = json.loads(body).get("thumbnail_url")
        if isinstance(thumbnail_url, str):
            return _validated_tiktok_image_url(thumbnail_url)
    except (requests.RequestException, AttributeError, TypeError, ValueError):
        pass

    body, _ = download_media(
        canonical_url,
        validate_url=_validated_tiktok_page_url,
        headers=POSTER_AGENT,
        max_bytes=POSTER_MAX_BYTES,
        content_types=POSTER_HTML_TYPES,
    )
    page = body.decode("utf-8", errors="replace")
    for tag in TIKTOK_META_TAG.findall(page):
        if not TIKTOK_META_KIND.search(tag):
            continue
        match = TIKTOK_META_CONTENT.search(tag)
        if match:
            return _validated_tiktok_image_url(unescape(match.group(1)))
    for match in TIKTOK_JSON_COVER.finditer(page):
        try:
            candidate = json.loads(f'"{match.group(1)}"')
            return _validated_tiktok_image_url(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
    raise ValueError("TikTok thumbnail unavailable")


def _fetch_tiktok_poster(raw_url: str) -> tuple[bytes, str]:
    # TikTok exposes carousel covers through the video embed for the same ID.
    # Keep the original photo URL for navigation and as a second lookup.
    parsed = urlparse(_validated_tiktok_page_url(raw_url))
    if re.fullmatch(r"/@[^/]+/photo/[0-9]+/?", parsed.path):
        embed = parsed._replace(path=parsed.path.replace("/photo/", "/video/"), query="", fragment="")
        try:
            return _download_tiktok_cover(embed.geturl())
        except (requests.RequestException, ValueError):
            pass
    return _download_tiktok_cover(raw_url)


def _download_tiktok_cover(raw_url: str) -> tuple[bytes, str]:
    return download_media(
        _tiktok_thumbnail_url(raw_url),
        validate_url=_validated_tiktok_image_url,
        headers=POSTER_AGENT,
        max_bytes=POSTER_MAX_BYTES,
        content_types=POSTER_IMAGE_TYPES,
    )


def _validated_facebook_page_url(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port is not None
        or (parsed.hostname or "").lower() not in FACEBOOK_PAGE_HOSTS
    ):
        raise ValueError("Untrusted Facebook URL")
    return raw_url


def _validated_facebook_image_url(raw_url: str) -> str:
    candidate = unescape(raw_url).replace("\\/", "/")
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or parsed.username
        or parsed.password
        or parsed.port is not None
        or not any(host == suffix or host.endswith(f".{suffix}") for suffix in FACEBOOK_IMAGE_HOST_SUFFIXES)
    ):
        raise ValueError("Untrusted Facebook image URL")
    return candidate


def _facebook_request_proxies():
    proxy_url = _webshare_proxy_url()
    if not proxy_url:
        return [None]
    configured = {"http": proxy_url, "https": proxy_url}
    # The residential proxy helps Facebook previews in regions where its
    # public plugin is restricted. It can also occasionally return a login
    # shell with no preview, so retry directly before declaring the poster
    # unavailable.
    return [configured, None]


def _facebook_player_frame_ratio(page: str) -> float | None:
    pairs = re.findall(
        r'"original_(height|width)"\s*:\s*([1-9][0-9]{0,4})\s*,\s*"original_(height|width)"\s*:\s*([1-9][0-9]{0,4})(?![0-9.])',
        page,
    )
    ratios = set()
    for first, first_value, second, second_value in pairs:
        dimensions = {first: int(first_value), second: int(second_value)}
        if "width" in dimensions and "height" in dimensions:
            ratio = dimensions["width"] / dimensions["height"]
            if 0.25 <= ratio <= 4:
                ratios.add(ratio)
    return ratios.pop() if len(ratios) == 1 else None


def fetch_facebook_frame_ratio(raw_url: str) -> float | None:
    """Read only Facebook's public player markup, without requesting media."""
    canonical_url = _validated_facebook_page_url(raw_url)
    for proxies in _facebook_request_proxies():
        try:
            body, _ = download_media(
                "https://www.facebook.com/plugins/video.php",
                validate_url=_validated_facebook_page_url,
                params={"href": canonical_url, "show_text": "false", "width": "560", "autoplay": "false"},
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                        "AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/html",
                },
                max_bytes=POSTER_MAX_BYTES,
                content_types=POSTER_HTML_TYPES,
                max_redirects=0,
                proxies=proxies,
            )
            ratio = _facebook_player_frame_ratio(body.decode("utf-8", errors="replace"))
            if ratio is not None:
                return ratio
        except (requests.RequestException, ValueError):
            continue
    return None


def _facebook_background_poster(markup: str) -> str | None:
    # The mobile inline player can use a CSS background instead of an img.
    for match in re.finditer(
        r"""background(?:-image)?\s*:\s*url\(\s*['"]?([^'")]{1,8192})""",
        unescape(markup), re.IGNORECASE,
    ):
        candidate = re.sub(
            r"\\(3[aAdD]|26|2[fF]|3[fF])\s", lambda m: chr(int(m[1], 16)),
            match[1].strip(),
        )
        try:
            url = _validated_facebook_image_url(candidate)
            if urlparse(url).path.startswith("/v/t15."):
                return url
        except ValueError:
            continue
    return None


def _facebook_thumbnail_url(raw_url: str) -> str:
    canonical_url = _validated_facebook_page_url(raw_url)
    last_error: Exception | None = None
    for proxies in _facebook_request_proxies():
        try:
            body, _ = download_media(
                "https://www.facebook.com/plugins/video.php",
                validate_url=_validated_facebook_page_url,
                params={
                    "href": canonical_url,
                    "show_text": "false",
                    "autoplay": "0",
                    "muted": "1",
                },
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) "
                        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 "
                        "Mobile/15E148 Safari/604.1"
                    ),
                    "Accept-Language": "en-US,en;q=0.9",
                },
                max_bytes=POSTER_MAX_BYTES,
                content_types=POSTER_HTML_TYPES,
                proxies=proxies,
            )
            markup = body.decode("utf-8", errors="replace")

            for tag in FACEBOOK_META_TAG.findall(markup):
                if not FACEBOOK_META_KIND.search(tag):
                    continue
                match = FACEBOOK_META_CONTENT.search(tag)
                if match:
                    return _validated_facebook_image_url(match.group(1))

            background = _facebook_background_poster(markup)
            if background:
                return background

            # Facebook's public video plugin exposes the reel preview as its
            # first CDN-backed image even when the regular reel URL is a login
            # page. Prefer the video-preview image over the profile avatar.
            plugin_images = []
            for tag in FACEBOOK_IMG_TAG.findall(markup):
                match = FACEBOOK_IMG_SRC.search(tag)
                if not match:
                    continue
                try:
                    plugin_images.append(_validated_facebook_image_url(match.group(1)))
                except ValueError:
                    continue
            if plugin_images:
                video_preview = next((url for url in plugin_images if "/v/t15." in urlparse(url).path), None)
                return video_preview or plugin_images[0]

            page = unescape(markup).replace("\\/", "/")
            for match in FACEBOOK_JSON_IMAGE.finditer(page):
                try:
                    candidate = json.loads(f'"{match.group(1)}"')
                    return _validated_facebook_image_url(candidate)
                except (json.JSONDecodeError, ValueError):
                    continue
            raise ValueError("Facebook preview was missing from the plugin response")
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
    raise ValueError("Facebook thumbnail unavailable") from last_error


def _fetch_facebook_poster(raw_url: str) -> tuple[bytes, str]:
    canonical_url = _validated_facebook_page_url(raw_url)
    thumbnail_url = _facebook_thumbnail_url(canonical_url)
    last_error: Exception | None = None
    for proxies in _facebook_request_proxies():
        try:
            return download_media(
                thumbnail_url,
                validate_url=_validated_facebook_image_url,
                headers={**POSTER_AGENT, "Referer": canonical_url},
                max_bytes=POSTER_MAX_BYTES,
                content_types=POSTER_IMAGE_TYPES,
                proxies=proxies,
            )
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
    raise ValueError("Facebook thumbnail unavailable") from last_error


def _optimized_poster(content: bytes, *, preserve_photo: bool = False) -> tuple[bytes, str]:
    """Preserve source framing for social previews, or fit a landscape issue card."""
    try:
        with Image.open(BytesIO(content)) as source:
            if source.width * source.height > 16_000_000:
                raise ValueError("Poster image has too many pixels")
            source.load()
            image = ImageOps.exif_transpose(source).convert("RGB")
            if preserve_photo:
                image.thumbnail((1200, 1200), Image.Resampling.LANCZOS)
            else:
                image = ImageOps.fit(image, POSTER_SIZE, method=Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, format="WEBP", quality=78, method=6)
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError("Invalid poster image") from exc
    optimized = output.getvalue()
    if not optimized or len(optimized) > 500_000:
        raise ValueError("Optimized poster is too large")
    return optimized, "image/webp"


class _SocialCover(HTMLParser):
    """Read only post media, never the page logo or the author's avatar."""

    def __init__(self):
        super().__init__()
        self.image = ""
        self.canonical = ""
        self.embedded = ""
        self.title = ""
        self.description = ""

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "meta" and fields.get("property") == "og:image" and not self.image:
            self.image = fields.get("content") or ""
        elif tag == "meta" and fields.get("property") == "og:url":
            self.canonical = fields.get("content") or ""
        elif tag == "meta" and fields.get("property") == "og:title":
            self.title = fields.get("content") or ""
        elif tag == "meta" and fields.get("property") == "og:description":
            self.description = fields.get("content") or ""
        elif tag == "img" and "EmbeddedMediaImage" in (fields.get("class") or "").split() and not self.embedded:
            self.embedded = fields.get("src") or ""


def _social_cover_page(url: str) -> _SocialCover:
    # The only callers construct fixed hosts and paths from validated provider IDs.
    data, _ = download_media(
        url, validate_url=lambda value: value, max_redirects=0, max_bytes=POSTER_MAX_BYTES,
        headers={"User-Agent": "PoliticsGramBot/1.0 (+https://politicsgram.com)"},
        content_types=POSTER_HTML_TYPES,
    )
    page = _SocialCover()
    page.feed(data.decode("utf-8", errors="replace"))
    return page


def _download_social_cover(url: str, provider: str) -> tuple[bytes, str]:
    def validate(value):
        parsed = urlparse(value)
        host = parsed.hostname or ""
        if parsed.scheme != "https" or parsed.netloc.lower() != host:
            raise ValueError("Invalid cover URL")
        if provider == "x" and host == "pbs.twimg.com" and parsed.path.startswith(
            ("/media/", "/ext_tw_video_thumb/", "/amplify_video_thumb/", "/tweet_video_thumb/")
        ):
            return value
        if provider == "instagram" and host.endswith((".cdninstagram.com", ".fbcdn.net")):
            if not re.search(r"-19/|/profile_pic", parsed.path):
                return value
        raise ValueError("Unexpected social cover host or path")

    data, _ = download_media(
        validate(url), validate_url=validate, headers=POSTER_AGENT,
        max_bytes=POSTER_MAX_BYTES, content_types=POSTER_IMAGE_TYPES,
    )
    return _optimized_poster(data, preserve_photo=True)


def _instagram_cover(shortcode: str) -> tuple[bytes, str]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{5,64}", shortcode):
        raise ValueError("Invalid Instagram shortcode")
    base = f"https://www.instagram.com/p/{shortcode}/"
    try:
        page = _social_cover_page(base + "embed/")
        return _download_social_cover(page.embedded or page.image, "instagram")
    except (requests.RequestException, ValueError):
        return _download_social_cover(_social_cover_page(base).image, "instagram")


_X_STATUS = re.compile(
    r"(?<!\S)https://(?:(?:www\.)?x\.com|(?:www\.|mobile\.)?twitter\.com)/[A-Za-z0-9_]+/status/([0-9]{5,30})(?=[/?#\s]|$)",
    re.IGNORECASE,
)


def _x_text_card(name: str, handle: str, text: str) -> bytes:
    card = Image.new("RGB", (1200, 630), "#101522")
    draw = ImageDraw.Draw(card)

    def font(size, bold=False):
        try:
            return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size)
        except OSError:
            return ImageFont.load_default(size=size)

    def fit(value, face, width):
        if draw.textlength(value, font=face) <= width:
            return value
        while value and draw.textlength(value + "…", font=face) > width:
            value = value[:-1]
        return value.rstrip() + "…"

    gold = "#f4be48"
    draw.rectangle((0, 0, 1200, 9), fill=gold)
    draw.ellipse((62, 46, 152, 136), fill=gold)
    draw.text((107, 90), handle[0].upper(), anchor="mm", font=font(46, True), fill="#101522")
    heading = font(38, True)
    draw.text((176, 40), fit(name[:100], heading, 825), font=heading, fill="white")
    draw.text((176, 92), "@" + handle, font=font(28), fill="#b6c5d9")
    draw.text((1136, 90), "X", anchor="rm", font=font(52, True), fill="white")

    body = " ".join(text.split())[:1500]
    words = [part for word in body.split() for part in textwrap.wrap(word, width=80, break_on_hyphens=False)]
    for size in range(48, 25, -2):
        face = font(size)
        lines = []
        line = ""
        for word in words:
            candidate = (line + " " + word).strip()
            if draw.textlength(candidate, font=face) <= 1072:
                line = candidate
                continue
            if line:
                lines.append(line)
            line = word
            while draw.textlength(line, font=face) > 1072:
                split = max(1, len(fit(line, face, 1072)) - 1)
                lines.append(line[:split])
                line = line[split:]
        lines.append(line)
        capacity = 344 // (size + 10)
        if len(lines) <= capacity:
            break
    if len(lines) > capacity:
        lines = lines[:capacity]
        lines[-1] = fit(lines[-1] + "…", face, 1072)
    for index, line in enumerate(lines):
        draw.text((64, 166 + index * (size + 10)), line, font=face, fill="white")
    draw.line((64, 534, 1136, 534), fill="#394257", width=2)
    draw.text((64, 555), "PoliticsGram", font=font(30, True), fill=gold)
    draw.text((1136, 558), "Shared from X", anchor="ra", font=font(26), fill="#b6c5d9")
    output = BytesIO()
    card.save(output, format="PNG")
    return output.getvalue()


# X links live in the discussion body, without a DiscussionVideoLink cache row.
@cached(cache=TTLCache(maxsize=16_000_000, ttl=3600, getsizeof=len), lock=RLock())
def _x_cover(status_id: str) -> bytes:
    if not re.fullmatch(r"[0-9]{5,30}", status_id):
        raise ValueError("Invalid X status ID")
    page = _social_cover_page(f"https://fxtwitter.com/i/status/{status_id}")
    identity = _X_STATUS.fullmatch(page.canonical)
    if not identity or identity[1] != status_id:
        raise ValueError("X status did not match")
    if not page.image or page.image.startswith("https://pbs.twimg.com/profile_images/"):
        handle = urlparse(page.canonical).path.split("/")[1]
        title = re.fullmatch(r"(.+?) \(@([A-Za-z0-9_]{1,15})\)", page.title.strip())
        if title and title[2].lower() == handle.lower() and page.description.strip():
            return _x_text_card(title[1], title[2], page.description)
    return _download_social_cover(page.image, "x")[0]


def _fetch_provider_poster(video_link: DiscussionVideoLink) -> tuple[bytes, str]:
    if video_link.provider == "instagram":
        return _instagram_cover(video_link.provider_video_id)
    if video_link.provider == "tiktok":
        content, _ = _fetch_tiktok_poster(video_link.canonical_url)
    elif video_link.provider == "facebook":
        content, _ = _fetch_facebook_poster(video_link.canonical_url)
        # Keep the complete frame in the cache. The share renderer supplies
        # the landscape background without cutting off vertical Reel subjects.
        return _optimized_poster(content, preserve_photo=True)
    elif video_link.provider == "youtube":
        content, _ = _fetch_youtube_poster(video_link.provider_video_id)
    else:
        raise ValueError("Unsupported poster provider")
    return _optimized_poster(content, preserve_photo=video_link.provider == "tiktok" and "/photo/" in video_link.canonical_url)


def _cached_community_poster(db: Session, video_link: DiscussionVideoLink) -> tuple[bytes, str]:
    if video_link.poster_data and video_link.poster_content_type:
        return video_link.poster_data, video_link.poster_content_type
    content, media_type = _fetch_provider_poster(video_link)
    video_link.poster_data = content
    video_link.poster_content_type = media_type
    video_link.poster_cached_at = datetime.now(timezone.utc)
    db.commit()
    return content, media_type


def cache_community_video_poster(post_id: int) -> bool:
    """Prefetch a new post's poster after the post response has been returned."""
    with SessionLocal() as db:
        try:
            video_link = db.query(DiscussionVideoLink).filter_by(post_id=post_id).first()
            if video_link is None or video_link.provider not in {"youtube", "tiktok", "facebook"}:
                return False
            if video_link.provider == "facebook" and video_link.frame_ratio is None:
                ratio = fetch_facebook_frame_ratio(video_link.canonical_url)
                if ratio is not None:
                    video_link.frame_ratio = ratio
                    db.commit()
            _cached_community_poster(db, video_link)
            return True
        except (requests.RequestException, SQLAlchemyError, ValueError) as exc:
            db.rollback()
            logger.warning("Community video poster cache failed for post_id=%s: %s", post_id, exc)
            return False


def _poster_response(request: Request, content: bytes, media_type: str) -> Response:
    etag = f'"{hashlib.sha256(content).hexdigest()}"'
    headers = {
        "Cache-Control": "public, max-age=2592000, immutable",
        "ETag": etag,
        "X-Content-Type-Options": "nosniff",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(content=content, media_type=media_type, headers=headers)


@router.get("/youtube/poster", include_in_schema=False)
def get_youtube_video_poster(url: str = Query(..., min_length=1, max_length=1000)):
    try:
        content, media_type = _fetch_youtube_poster(_youtube_video_id(url))
    except (requests.RequestException, ValueError):
        raise HTTPException(status_code=404, detail="YouTube poster unavailable") from None
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=86400, stale-while-revalidate=604800",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/tiktok/poster", include_in_schema=False)
def get_tiktok_video_poster(url: str = Query(..., min_length=1, max_length=1000)):
    try:
        content, media_type = _fetch_tiktok_poster(url)
    except (requests.RequestException, ValueError):
        raise HTTPException(status_code=404, detail="TikTok poster unavailable") from None
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=1800, stale-while-revalidate=21600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/{video_id}", response_model=VideoItem)
def get_video(video_id: str, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    community_match = COMMUNITY_VIDEO_ID.fullmatch(video_id)
    if community_match:
        community = _community_row(db, int(community_match.group(1)))
        if community is None:
            raise HTTPException(status_code=404, detail="Video not found")
        return _serialize_community(db, community, user)
    row = _query(db).filter(Video.video_id == video_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Video not found")
    return _serialize(row, _interaction_state(db, row, user))


@router.get("/community/{post_id}/poster", include_in_schema=False)
def get_community_video_poster(post_id: int, request: Request, db: Session = Depends(get_db)):
    row = _community_row(db, post_id)
    if row is None or row[1].provider not in {"youtube", "tiktok", "facebook"}:
        raise HTTPException(status_code=404, detail="Video poster not found")
    try:
        content, media_type = _cached_community_poster(db, row[1])
    except (requests.RequestException, ValueError):
        db.rollback()
        raise HTTPException(status_code=404, detail="Video poster unavailable") from None
    return _poster_response(request, content, media_type)


def _community_share_card(media: bytes | None, caption: str, author: str) -> Image.Image:
    size = (1200, 630)
    if media:
        try:
            with Image.open(BytesIO(media)) as source:
                photo = source.convert("RGB")
                card = ImageOps.fit(photo, size).filter(ImageFilter.GaussianBlur(28))
                foreground = ImageOps.contain(photo, size, Image.Resampling.LANCZOS)
                card.paste(foreground, ((1200 - foreground.width) // 2, (630 - foreground.height) // 2))
                return card
        except (OSError, ValueError, Image.DecompressionBombError):
            pass

    def font(size):
        try:
            return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
        except OSError:
            return ImageFont.load_default(size=size)

    card = Image.new("RGB", size, "#101522")
    draw = ImageDraw.Draw(card)
    draw.rectangle((0, 0, 1200, 10), fill="#e6b84c")
    draw.text((64, 55), "PoliticsGram", font=font(36), fill="#e6b84c")
    text = " ".join(caption.split())
    lines = textwrap.wrap(text, width=32, max_lines=5, placeholder="…")
    if len(lines) == 2:
        for width in range((len(text) + 1) // 2, 33):
            balanced = textwrap.wrap(text, width=width, break_long_words=False)
            if len(balanced) == 2:
                lines = balanced
                break
    headline = font(64 if len(lines) <= 3 else 52)
    while headline.size > 24 and any(draw.textlength(line, font=headline) > 1072 for line in lines):
        headline = font(headline.size - 2)
    spacing = headline.size + 16
    top = 312 - len(lines) * spacing // 2
    for index, line in enumerate(lines):
        draw.text((64, top + index * spacing), line, font=headline, fill="white")
    draw.line((64, 506, 1136, 506), fill="#394257", width=2)
    byline = " ".join(author.split())
    draw.text((64, 532), byline[:32] + ("…" if len(byline) > 32 else ""), font=font(30), fill="#cbd5e1")
    return card


@router.api_route("/community/{post_id}/share.jpg", methods=["GET", "HEAD"], include_in_schema=False)
def community_share_image(post_id: int, db: Session = Depends(get_db)):
    post = db.query(DiscussionPost).options(
        joinedload(DiscussionPost.image), joinedload(DiscussionPost.video_link),
    ).filter_by(id=post_id, moderation_status="published").first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    media = post.image.image_data if post.image else None
    caption, author = post.body, post.author_label
    if not media and post.video_link:
        row = _community_row(db, post_id)
        link = post.video_link
        if row:
            caption = _community_caption(post, PROVIDER_LABELS[link.provider], row[3])
        if row or link.provider == "instagram" or (link.provider == "tiktok" and "/photo/" in link.canonical_url):
            try:
                media, _ = _cached_community_poster(db, link)
            except (requests.RequestException, ValueError):
                db.rollback()
    elif not media and (status := _X_STATUS.search(post.body)):
        try:
            media = _x_cover(status[1])
        except (requests.RequestException, ValueError):
            pass  # Text-only or unavailable X post. Render the local caption.
        caption = _X_STATUS.sub("", post.body, count=1).strip() or "Shared a post on X."
    output = BytesIO()
    _community_share_card(media, caption, author).save(output, format="JPEG", quality=90)
    return Response(output.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=300"})


def _set_interaction(video_id: str, active: bool, model, request: Request, user: User, db: Session) -> dict:
    community_match = COMMUNITY_VIDEO_ID.fullmatch(video_id)
    if community_match:
        post_id = int(community_match.group(1))
        community = _community_row(db, post_id)
        if community is None:
            raise HTTPException(status_code=404, detail="Video not found")
        host = request.client.host if request.client else "unknown"
        allowed, _, reset_at = check_rate_limit(ip=f"user:{user.id}:ip:{host}", endpoint="watch:interaction", max_requests=60, window_seconds=60, db=db)
        if not allowed:
            retry_after = max(1, int(reset_at - datetime.now(timezone.utc).timestamp()))
            raise HTTPException(status_code=429, detail="Rate limit exceeded", headers={"Retry-After": str(retry_after)})
        if model in {VideoLike, VideoDislike}:
            reaction = "like" if model is VideoLike else "disagree"
            opposite = "disagree" if model is VideoLike else "like"
            existing = db.query(DiscussionReaction).filter_by(user_id=user.id, target_type="post", target_id=post_id, reaction=reaction).first()
            if existing and not active: db.delete(existing)
            elif not existing and active:
                db.query(DiscussionReaction).filter_by(user_id=user.id, target_type="post", target_id=post_id, reaction=opposite).delete()
                db.add(DiscussionReaction(user_id=user.id, target_type="post", target_id=post_id, reaction=reaction))
        else:
            existing = db.query(DiscussionBookmark).filter_by(user_id=user.id, post_id=post_id).first()
            if existing and not active: db.delete(existing)
            elif not existing and active: db.add(DiscussionBookmark(user_id=user.id, post_id=post_id))
        db.commit()
        state = _serialize_community(db, community, user)
        return {key: state[key] for key in ("video_id", "discussion_post_id", "discussion_count", "like_count", "dislike_count", "liked", "disliked", "saved")}
    row = db.get(Video, video_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Video not found")
    host = request.client.host if request.client else "unknown"
    allowed, _, reset_at = check_rate_limit(ip=f"user:{user.id}:ip:{host}", endpoint="watch:interaction", max_requests=60, window_seconds=60, db=db)
    if not allowed:
        retry_after = max(1, int(reset_at - datetime.now(timezone.utc).timestamp()))
        raise HTTPException(status_code=429, detail="Rate limit exceeded", headers={"Retry-After": str(retry_after)})
    existing = db.query(model).filter_by(video_id=video_id, user_id=user.id).first()
    if existing and not active:
        db.delete(existing)
    elif not existing and active:
        if model is VideoLike:
            db.query(VideoDislike).filter_by(video_id=video_id, user_id=user.id).delete()
        elif model is VideoDislike:
            db.query(VideoLike).filter_by(video_id=video_id, user_id=user.id).delete()
        db.add(model(video_id=video_id, user_id=user.id))
    db.commit()
    return {"video_id": video_id, **_interaction_state(db, row, user)}


@router.put("/{video_id}/like", response_model=VideoInteractionState)
def set_video_like(video_id: str, body: VideoInteractionUpdate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _set_interaction(video_id, body.active, VideoLike, request, user, db)


@router.put("/{video_id}/dislike", response_model=VideoInteractionState)
def set_video_dislike(video_id: str, body: VideoInteractionUpdate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _set_interaction(video_id, body.active, VideoDislike, request, user, db)


@router.put("/{video_id}/save", response_model=VideoInteractionState)
def set_video_save(video_id: str, body: VideoInteractionUpdate, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _set_interaction(video_id, body.active, VideoSave, request, user, db)


@router.get("/{video_id}/share", response_model=VideoSharePreview)
def get_video_share_preview(video_id: str, db: Session = Depends(get_db)):
    row = _query(db).filter(Video.video_id == video_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Video not found")
    return _share_preview(row)


@router.get("/{video_id}/preview", response_class=HTMLResponse, include_in_schema=False)
def get_video_share_page(video_id: str, db: Session = Depends(get_db)):
    row = _query(db).filter(Video.video_id == video_id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Video not found")
    preview = _share_preview(row)
    values = {key: escape(str(value), quote=True) for key, value in preview.items() if key != "source"}
    source_url = escape(preview["source"]["url"], quote=True)
    source_publisher = escape(preview["source"]["publisher"], quote=True)
    return HTMLResponse(f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{values["title"]}</title>
<link rel="canonical" href="{values["canonical_url"]}"><meta property="og:type" content="video.other">
<meta property="og:title" content="{values["title"]}"><meta property="og:description" content="{values["description"]}">
<meta property="og:url" content="{values["canonical_url"]}"><meta property="og:image" content="{values["image_url"]}">
<meta name="twitter:card" content="summary_large_image"></head><body>
<main><p>Watch · Housing &amp; Rent</p><h1>{escape(row.caption)}</h1><p>{values["description"]}</p>
<p>Official source: <a href="{source_url}">{source_publisher}</a></p></main></body></html>''', headers={"Cache-Control": "public, max-age=300"})


