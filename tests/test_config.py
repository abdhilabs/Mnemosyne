import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import cast
from unittest import mock

from mcp.server.mcpserver.exceptions import ToolError

from mnemosyne.server import (
    HonchoHTTPStore,
    StaticClient,
    available_memory_providers,
    build_server,
    create_memory_store,
    load_config,
)


class FakeStore:
    def __init__(self):
        self.calls = []

    def search(self, query, limit):
        self.calls.append(("search", query, limit))
        return [{"id": "record-1", "conclusion": "example"}]

    def read(self, record_id):
        self.calls.append(("read", record_id))
        return {"id": record_id, "conclusion": "example"}

    def conclude(self, source, conclusion):
        self.calls.append(("conclude", source, conclusion))
        return {"id": "record-2", "conclusion": conclusion}


class ConfigTests(unittest.IsolatedAsyncioTestCase):
    async def test_memory_tools_call_the_selected_store(self):
        store = FakeStore()
        verifier = StaticClient("test-agent", {"memory", "memory:write"}, "0" * 64)
        server = build_server("test-agent", {"memory", "memory:write"}, {}, store, verifier, "http://localhost")

        tools = {tool.name for tool in await server.list_tools()}
        self.assertEqual(tools, {"memory_search", "memory_read", "memory_conclude"})

        searched = await server.call_tool("memory_search", {"query": "term", "limit": 3})
        read = await server.call_tool("memory_read", {"id": "record-1"})
        concluded = await server.call_tool("memory_conclude", {"conclusion": "durable fact"})

        self.assertEqual(searched.structured_content, {"results": [{"id": "record-1", "conclusion": "example"}]})
        self.assertEqual(read.structured_content, {"id": "record-1", "conclusion": "example"})
        self.assertEqual(concluded.structured_content, {"id": "record-2", "conclusion": "durable fact"})
        self.assertEqual(store.calls, [
            ("search", "term", 3),
            ("read", "record-1"),
            ("conclude", "test-agent", "durable fact"),
        ])

    async def test_memory_write_scope_does_not_expose_conclude(self):
        store = FakeStore()
        verifier = StaticClient("reader", {"memory"}, "0" * 64)
        server = build_server("reader", {"memory"}, {}, store, verifier, "http://localhost")
        tools = {tool.name for tool in await server.list_tools()}
        self.assertEqual(tools, {"memory_search", "memory_read"})

    async def test_persona_tool_stays_allowlisted(self):
        store = FakeStore()
        verifier = StaticClient("persona-client", {"personas"}, "0" * 64)
        server = build_server("persona-client", {"personas"}, {"identity": "Synthetic"}, store, verifier, "http://localhost")
        result = await server.call_tool("persona_read", {"file": "identity"})
        self.assertEqual(result.structured_content, {"text": "Synthetic"})
        with self.assertRaisesRegex(ToolError, "Persona alias unavailable"):
            await server.call_tool("persona_read", {"file": "other"})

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
