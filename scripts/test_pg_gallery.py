import json
import sqlite3
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pg_gallery as g


class Gallery(unittest.TestCase):
    def test_sync(self):
        for platform, code, url in [
            ("instagram", "abc_1", "https://www.instagram.com/p/abc_1/"),
            ("tiktok", "1234567890123456789", "https://www.tiktok.com/@politicsgram/photo/1234567890123456789"),
        ]:
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp) / "pg-gallery"
                folder.mkdir()
                path = folder.parent / "db"
                db = sqlite3.connect(path)
                db.executescript("""
                    CREATE TABLE pinned(id TEXT);
                    INSERT INTO pinned VALUES('channel');
                    CREATE TABLE mirrors(post TEXT,event TEXT);
                    INSERT INTO mirrors VALUES('job','vote:123');
                """)
                db.close()
                binding = g.ledger(path)
                post = dict(id="job", state="PUBLISHED", integration={"id":"channel"},
                            releaseURL=url, publishDate="2026-12-29T18:00:00Z")
                for change in [dict(state=s) for s in ["DRAFT", "QUEUE", "ERROR"]] + [
                    dict(id="other"), dict(integration={"id":"other"}), dict(error="failed"),
                    dict(releaseURL=None), dict(releaseURL="https://example.org/p/abc/")]:
                    self.assertEqual(list(g.confirmed(platform, binding, [post | change])), [])
                data = BytesIO()
                height = 1350 if platform == "instagram" else 1920
                Image.new("RGB", (1080, height)).save(data, "JPEG")
                if platform == "tiktok":
                    cards = folder.parent / "pg-tiktok" / "cards"
                    cards.mkdir(parents=True)
                    (cards / "vote%3A123.jpg").write_bytes(data.getvalue())
                with patch.object(g, "get", side_effect=[b'{"id":"vote:123","headline":"Test"}', data.getvalue()]):
                    for posts in [[post, post], [post], []]:
                        self.assertEqual(g.sync(folder, platform, binding, posts), 0)
                rows = json.loads((folder / (platform + ".json")).read_bytes())
                self.assertEqual([r["code"] for r in rows], [code])
                self.assertEqual(len(list(folder.glob("*.webp"))), 3)


if __name__ == "__main__":
    unittest.main()
