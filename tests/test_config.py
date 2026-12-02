import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mnemosyne.server import load_config


class ConfigTests(unittest.TestCase):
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
