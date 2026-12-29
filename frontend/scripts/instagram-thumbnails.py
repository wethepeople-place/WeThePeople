"""Prepare gallery previews once from the actual image used for a confirmed post.

Run with Pillow installed: python instagram-thumbnails.py POST_ID image.jpg [--tiktok]
Commit the previews with the corresponding gallery entry. Builds stay offline.
"""
import argparse
import re
from pathlib import Path

from PIL import Image

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("post")
parser.add_argument("image", type=Path)
parser.add_argument("--tiktok", action="store_true")
args = parser.parse_args()
if not re.fullmatch(r"[A-Za-z0-9_-]+", args.post):
    parser.error("Expected an alphanumeric post ID")
folder = Path(__file__).with_name("tiktok-thumbnails" if args.tiktok else "instagram-thumbnails")
folder.mkdir(exist_ok=True)
with Image.open(args.image) as image:
    height = 1920 if args.tiktok else 1350
    if image.size != (1080, height):
        parser.error(f"Expected a 1080 x {height} portrait")
    widths = (360, 540, 720) if args.tiktok else (400, 600, 800)
    for width in widths:
        preview = image.resize((width, width * height // 1080), Image.Resampling.LANCZOS)
        preview.save(folder / f"{args.post}-{width}.webp", quality=85, method=6)
