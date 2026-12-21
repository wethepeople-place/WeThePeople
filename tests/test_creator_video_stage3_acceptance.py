from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "creator_video_stage3_acceptance.py"
SPEC = importlib.util.spec_from_file_location("creator_video_stage3_acceptance", SCRIPT)
assert SPEC and SPEC.loader
runner = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = runner
SPEC.loader.exec_module(runner)


class Stage3RunnerTests(unittest.TestCase):
    def test_safe_summary_drops_every_secret_and_signed_capability(self):
        value = {
            "id": "asset-1",
            "raw_key": "wtp_secret",
            "access_token": "jwt-secret",
            "refresh_token": "refresh-secret",
            "upload_url": "https://signed.example/upload",
            "hls_url": "https://signed.example/hls",
            "unknown": "not allowlisted",
            "scopes": ["creator:upload", "creator:publish"],
        }
        summary = runner.safe_summary(value)
        rendered = json.dumps(summary)
        self.assertEqual(
            summary,
            {"id": "asset-1", "scopes": ["creator:upload", "creator:publish"]},
        )
        for secret in ("wtp_secret", "jwt-secret", "refresh-secret", "signed.example"):
            self.assertNotIn(secret, rendered)

    def test_evidence_is_explicitly_stage3_only(self):
        evidence = runner.Evidence()
        for name in runner.REQUIRED_ASSERTIONS:
            evidence.assertion(name, True, "ok")
        document = evidence.document()
        self.assertEqual(document["stage"], 3)
        self.assertIs(document["stage4_started"], False)
        self.assertEqual(document["result"], "PASS")

    def test_missing_required_assertion_cannot_pass(self):
        evidence = runner.Evidence()
        evidence.assertion("fresh_exactly_scoped_one_day_key", True, "ok")
        document = evidence.document()
        self.assertEqual(document["result"], "FAIL")
        self.assertFalse(document["assertions"]["explicit_safe_moderation"]["passed"])

    def test_client_rejects_non_https_base_url(self):
        with self.assertRaisesRegex(ValueError, "HTTPS"):
            runner.Client("http://api.example.test", runner.Evidence(), 10)

    def test_evidence_writer_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "evidence.json"
            runner.write_evidence(target, {"result": "PASS"})
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"result": "PASS"})
            with self.assertRaises(FileExistsError):
                runner.write_evidence(target, {"result": "FAIL"})

    def test_full_success_path_always_cleans_up_and_revokes(self):
        calls = []

        class FakeClient:
            def __init__(self, base_url, evidence, timeout):
                self.evidence = evidence

            def request(self, name, method, path, **kwargs):
                calls.append(name)
                responses = {
                    "login": {"access_token": "access-secret", "refresh_token": "refresh-secret"},
                    "key_create": {
                        "id": 42,
                        "raw_key": "wtp_secret",
                        "scopes": runner.EXACT_SCOPES,
                        "expires_at": "2099-01-02T00:00:00+00:00",
                    },
                    "key_auth_probe": {"items": []},
                    "import": {"id": "upload-1"},
                    "identical_replay": {"id": "upload-1"},
                    "conflicting_replay": {"detail": "conflict"},
                    "submit": {"publication_status": "pending_review", "moderation_status": "pending"},
                    "asset_cancel": None,
                    "asset_cleanup_verify": {
                        "id": "upload-1",
                        "upload_status": "cancelled",
                        "publication_status": "cancelled",
                    },
                    "key_revoke": None,
                    "revoked_key_reuse": {"detail": "invalid key"},
                }
                status = {
                    "key_create": 201,
                    "import": 202,
                    "identical_replay": 202,
                    "conflicting_replay": 409,
                    "asset_cancel": 204,
                    "key_revoke": 204,
                    "revoked_key_reuse": 401,
                }.get(name, 200)
                return status, responses[name], {}

        args = SimpleNamespace(
            base_url="https://api.example.test",
            request_timeout=1,
            email="creator@example.test",
            issue_slug="uncategorized",
            processing_timeout=1,
            moderation_timeout=1,
            poll_interval=1,
        )
        with (
            patch.object(runner, "Client", FakeClient),
            patch.object(
                runner,
                "poll_ready",
                return_value={"upload_status": "ready", "processing_progress": 100},
            ),
            patch.object(
                runner,
                "poll_moderation",
                return_value={"moderation_status": "approved", "publication_status": "scheduled"},
            ),
        ):
            evidence, error = runner.run(args, password="password-secret")

        self.assertIsNone(error)
        self.assertEqual(evidence.document()["result"], "PASS")
        self.assertEqual(
            calls[-4:],
            ["asset_cancel", "asset_cleanup_verify", "key_revoke", "revoked_key_reuse"],
        )
        rendered = json.dumps(evidence.document())
        for secret in ("password-secret", "access-secret", "refresh-secret", "wtp_secret"):
            self.assertNotIn(secret, rendered)


if __name__ == "__main__":
    unittest.main()
