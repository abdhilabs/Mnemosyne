import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest import mock

from mnemosyne.server import HonchoHTTPStore, available_memory_providers, create_memory_store, load_config


class ConfigTests(unittest.TestCase):
    def test_only_implemented_provider_is_advertised(self):
        self.assertEqual(available_memory_providers(), ("honcho",))

    def test_honcho_provider_factory(self):
        with mock.patch.dict("os.environ", {
            "HONCHO_BASE_URL": "http://example.test",
            "HONCHO_WORKSPACE": "workspace",
            "HONCHO_OBSERVER": "observer",
            "HONCHO_OBSERVED": "observed",
        }, clear=True):
            store = create_memory_store("honcho")
        self.assertIsInstance(store, HonchoHTTPStore)
        self.assertEqual(cast(HonchoHTTPStore, store).base, "http://example.test/v3/workspaces/workspace/conclusions")

    def test_unknown_provider_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "Unsupported memory provider: other"):
            create_memory_store("other")

    def test_honcho_requires_its_settings(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ValueError, "Missing Honcho settings"):
                create_memory_store("honcho")

    def test_client_auth_and_allowlisted_persona(self):
        token = "synthetic-test-token"
        config = {
            "clients": {
                "test-client": {
                    "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                    "scopes": ["memory", "personas"],
                    "persona": ["identity"],
                }
            },
            "persona": {"identity": "Synthetic persona"},
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            client, scopes, personas, digest = load_config(path, token)
        self.assertEqual(client, "test-client")
        self.assertEqual(scopes, {"memory", "personas"})
        self.assertEqual(personas, {"identity": "Synthetic persona"})
        self.assertEqual(digest, hashlib.sha256(token.encode()).hexdigest())

    def test_rejects_unknown_token(self):
        config = {"clients": {"test": {"token_sha256": "0" * 64, "scopes": [], "persona": []}}, "persona": {}}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Authentication failed"):
                load_config(path, "wrong-token")


if __name__ == "__main__":
    unittest.main()
