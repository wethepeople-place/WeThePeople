"""Generate a review file, then apply only unchanged, published legacy link placeholders."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from models.database import SessionLocal
from models.social_models import DiscussionPost, DiscussionVideoLink, DiscussionVideoSummary
from routers.discussions import link_description, placeholder_body
from services.link_descriptions import describe_link


def candidates(db):
    return db.query(DiscussionPost.id, DiscussionPost.body, DiscussionVideoLink.provider,
                    DiscussionVideoLink.provider_video_id, DiscussionVideoLink.canonical_url).join(
        DiscussionVideoLink, DiscussionVideoLink.post_id == DiscussionPost.id
    ).filter(DiscussionPost.moderation_status == "published", DiscussionPost.body.like("Shared a%"))


def generate(row):
    post_id, original, provider, media_id, url = row
    with SessionLocal() as db:
        summary = db.get(DiscussionVideoSummary, post_id)
        text = " ".join(summary.points) if summary and summary.status == "ready" else None
        link = db.query(DiscussionVideoLink).filter_by(post_id=post_id).one_or_none()
        if not link or link.canonical_url != url:
            return None
        data, mime = link.poster_data, link.poster_content_type
    source = (provider, media_id, url)
    if data and mime:
        description = describe_link(source, text, lambda: (data, mime))
    else:
        description = link_description(source, text)
    return dict(id=post_id, original=original, url=url, description=description)


def apply(db, row):
    live = candidates(db).filter(DiscussionPost.id == row["id"]).one_or_none()
    if not live or live.canonical_url != row["url"] or live.body != row["original"]:
        return False
    if live.body != placeholder_body(live.provider, live.canonical_url) or not row["description"]:
        return False
    return db.query(DiscussionPost).filter_by(
        id=live.id, body=live.body, moderation_status="published"
    ).update({"body": row["description"]}, synchronize_session=False) == 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--apply-reviewed", action="store_true")
    args = parser.parse_args()
    if args.apply_reviewed:
        with SessionLocal() as db:
            count = sum(apply(db, json.loads(line)) for line in args.file.read_text().splitlines())
            db.commit()
            print("Updated", count)
    else:
        with SessionLocal() as db:
            rows = [row for row in candidates(db).order_by(DiscussionPost.id.desc())
                    if row.body == placeholder_body(row.provider, row.canonical_url)]
        with args.file.open("x", encoding="utf-8") as output, ThreadPoolExecutor(max_workers=3) as pool:
            for item in pool.map(generate, rows):
                if item:
                    print(json.dumps(item), file=output, flush=True)
        print("Reviewed candidates", len(rows))
