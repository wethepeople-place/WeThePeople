"""Prepare gallery previews once from the actual image used for a confirmed post.

Run with Pillow installed: python instagram-thumbnails.py INSTAGRAM_POST_ID image.jpg
Commit the previews with the corresponding instagramPosts entry. Builds stay offline.
"""
import argparse
import re
from pathlib import Path

from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("post")
parser.add_argument("image", type=Path)
args = parser.parse_args()
if not re.fullmatch(r"[A-Za-z0-9_-]+", args.post):
    parser.error("Expected the post ID from instagram.com/p/POST_ID/")
folder = Path(__file__).with_name("instagram-thumbnails")
folder.mkdir(exist_ok=True)
with Image.open(args.image) as image:
    if image.size != (1080, 1350):
        parser.error("Expected a 1080 x 1350 portrait")
    for width in (400, 600, 800):
        preview = image.resize((width, width * 5 // 4), Image.Resampling.LANCZOS)
        preview.save(folder / f"{args.post}-{width}.webp", quality=85, method=6)
