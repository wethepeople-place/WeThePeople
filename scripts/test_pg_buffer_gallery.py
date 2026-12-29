import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pg_buffer_gallery as b
import pg_gallery as g


class BufferTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "pg-buffer-gallery"
        self.folder.mkdir()
        self.public = self.folder.parent / "pg-gallery"
        self.public.mkdir()
        self.url = "https://buffer-media-uploads.s3.amazonaws.com/card.jpg"
        self.code = "7724608606842260768"
        self.post = dict(channelId="test", channelService="tiktok", status="sent",
                         sentAt="2025-01-01T12:00:00Z",
                         externalLink="https://www.tiktok.com/@politicsgram/photo/" + self.code,
                         assets=[dict(source=self.url, mimeType="image/jpeg")])
        out = BytesIO()
        Image.new("RGB", (1080, 1920)).save(out, "JPEG", comment=b"politicsgram:vote:123")
        self.jpeg = out.getvalue()

    def test_only_confirmed(self):
        for change in [dict(status="draft"), dict(status="scheduled"), dict(status="error"),
                       dict(channelId="other"), dict(channelService="twitter"), dict(sentAt=None),
                       dict(externalLink=None), dict(assets=[]),
                       dict(externalLink=self.post["externalLink"].replace("politicsgram", "other")),
                       dict(externalLink=self.post["externalLink"].replace(self.code, b.PILOT))]:
            with patch.object(b, "fetch") as fetch:
                b.collect(self.folder, "test", [self.post | change])
                fetch.assert_not_called()
        self.assertEqual(json.loads((self.folder / "confirmed.json").read_bytes()), {})

    def test_untrusted_or_changed_image(self):
        with patch.object(b, "fetch", side_effect=[self.jpeg, b"changed"]) as fetch:
            with self.assertRaises(ValueError):
                b.match_card("https://example.org/test")
            fetch.assert_not_called()
            self.assertEqual(b.collect(self.folder, "test", [self.post]), 1)
        self.assertFalse(list(self.folder.glob("*.jpg")))

    def test_receipt_and_gallery(self):
        with patch.object(b, "fetch", return_value=self.jpeg) as fetch:
            for _ in range(2):
                self.assertEqual(b.collect(self.folder, "test", [self.post]), 0)
            self.assertEqual([c.args[0] for c in fetch.call_args_list],
                             [self.url, b.FEED + "vote%3A123/tiktok.jpg"])
        with patch.object(g, "get", return_value=b'{"id":"vote:123","headline":"Test"}'):
            for _ in range(2):
                self.assertEqual(g.sync(self.public, "tiktok", (None, {}), []), 0)
        rows = json.loads((self.public / "tiktok.json").read_bytes())
        self.assertEqual([r["event"] for r in rows], ["vote:123"])
        self.assertEqual(rows[0]["url"], self.post["externalLink"])
        self.assertEqual(len(list(self.public.glob("*.webp"))), 3)


if __name__ == "__main__":
    unittest.main()
