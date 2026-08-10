import base64
import json
from pathlib import Path
import tempfile
import unittest

import sys

sys.path.insert(0, str(Path(__file__).parents[1] / "doubletake_gtk"))

from model import merged_devices, paired_device_ids, update_device_cache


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


if __name__ == "__main__":
    unittest.main()
