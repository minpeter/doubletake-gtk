import base64
import json
from pathlib import Path
import tempfile
import unittest

import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "doubletake_gtk"))

from model import credential_prompts, merged_devices, paired_device_ids, update_device_cache


class ModelTests(unittest.TestCase):
    def test_only_complete_credentials_are_paired(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials.json"
            path.write_text(json.dumps({
                "paired": {
                    "pairing_id": "sender",
                    "ed25519_public": base64.b64encode(b"p" * 32).decode(),
                    "ed25519_seed": base64.b64encode(b"s" * 32).decode(),
                },
                "token-only": {"restore_token": "opaque"},
            }))
            self.assertEqual(paired_device_ids(path), {"paired"})

    def test_paired_offline_device_remains_visible(self):
        cache = {
            "device-1": {
                "name": "Living Room TV",
                "model": "AppleTV14,1",
                "ip": "192.0.2.10",
                "port": 7000,
                "device_id": "device-1",
            }
        }
        result = merged_devices([], [], {"device-1"}, cache)
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["paired"])
        self.assertFalse(result[0]["online"])

    def test_active_device_is_sorted_before_idle(self):
        discovered = [
            {"name": "B", "ip": "192.0.2.12", "device_id": "b"},
            {"name": "A", "ip": "192.0.2.11", "device_id": "a"},
        ]
        streams = [{"device": "B", "device_ip": "192.0.2.12", "state": "streaming"}]
        cache = update_device_cache({}, discovered)
        result = merged_devices(discovered, streams, {"a"}, cache)
        self.assertEqual(result[0]["ip"], "192.0.2.12")

    def test_credential_prompts_prefers_per_stream_entries(self):
        response = {
            "ok": True,
            "state": "pin_required",
            "needs_pin": True,
            "device": "Living Room TV",
            "device_ip": "192.0.2.10",
            "streams": [
                {
                    "device": "Living Room TV",
                    "device_ip": "192.0.2.10",
                    "state": "pin_required",
                    "credential_kind": "password",
                }
            ],
        }
        prompts = credential_prompts(response)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0]["device_ip"], "192.0.2.10")
        self.assertEqual(prompts[0]["device"], "Living Room TV")
        self.assertEqual(prompts[0]["credential_kind"], "password")
        self.assertFalse(prompts[0]["legacy"])

    def test_credential_prompts_falls_back_for_legacy_v04_status(self):
        response = {
            "ok": True,
            "state": "pin_required",
            "needs_pin": True,
            "streams": [],
        }
        prompts = credential_prompts(
            response,
            fallback_target="192.0.2.20",
            fallback_name="Bedroom Apple TV",
        )
        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0]["device_ip"], "192.0.2.20")
        self.assertEqual(prompts[0]["device"], "Bedroom Apple TV")
        self.assertEqual(prompts[0]["credential_kind"], "pin")
        self.assertEqual(prompts[0]["prompt_key"], "192.0.2.20")
        self.assertTrue(prompts[0]["legacy"])

    def test_credential_prompts_legacy_ignores_already_streaming_top_level_device(self):
        response = {
            "ok": True,
            "state": "pin_required",
            "needs_pin": True,
            "device": "Office TV",
            "device_ip": "192.0.2.10",
            "streams": [
                {
                    "device": "Office TV",
                    "device_ip": "192.0.2.10",
                    "state": "streaming",
                }
            ],
        }
        prompts = credential_prompts(
            response,
            fallback_target="192.0.2.20",
            fallback_name="Living Room Apple TV",
        )
        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0]["device_ip"], "192.0.2.20")
        self.assertEqual(prompts[0]["device"], "Living Room Apple TV")
        self.assertTrue(prompts[0]["legacy"])

    def test_credential_prompts_legacy_without_fallback_target_still_prompts(self):
        response = {
            "ok": True,
            "state": "pin_required",
            "needs_pin": True,
            "streams": [],
        }
        prompts = credential_prompts(response)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(prompts[0]["device_ip"], "")
        self.assertEqual(prompts[0]["prompt_key"], "__legacy_pending__")
        self.assertTrue(prompts[0]["legacy"])

    def test_credential_prompts_empty_when_idle_or_streaming(self):
        self.assertEqual(credential_prompts({"ok": True, "state": "idle", "streams": []}), [])
        self.assertEqual(
            credential_prompts(
                {
                    "ok": True,
                    "state": "streaming",
                    "streams": [{"device_ip": "192.0.2.10", "state": "streaming"}],
                }
            ),
            [],
        )


if __name__ == "__main__":
    unittest.main()
