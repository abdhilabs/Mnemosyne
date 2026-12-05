import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from mnemosyne import server


class RouteTests(unittest.TestCase):
    def test_route_rejects_invalid_identifiers_instead_of_falling_back(self):
        route = {"name": "synthetic", "workspace": "test", "observer": "agent", "observed": "person"}
        for invalid in [{}, {**route, "observed": "../other"}, {**route, "workspace": 1},
                        {**route, "extra": "ignored"}, None]:
            with self.subTest(route=invalid), tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "config.json"
                path.write_text(json.dumps({"clients": {"client": {"memory_route": invalid}}}))
                with self.assertRaisesRegex(ValueError, "Invalid memory route"):
                    server.load_memory_route(path, "client")

    def test_main_routes_all_memory_operations_using_authenticated_config(self):
        from unittest.mock import patch, Mock
        route = {"name": "synthetic", "workspace": "test", "observer": "agent", "observed": "person"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps({"clients": {"client": {
                "token_sha256": hashlib.sha256(b"synthetic").hexdigest(),
                "scopes": ["memory"], "persona": [], "memory_route": route}}, "persona": {}}))
            captured = []
            def build(*args, **kwargs):
                captured.append(args[3])
                return Mock()
            with patch.dict("os.environ", {"MNEMOSYNE_CONFIG": str(path),
                                           "MNEMOSYNE_TOKEN": "synthetic", "MNEMOSYNE_TOKEN_FILE": ""}), \
                    patch.object(server, "build_server", side_effect=build):
                self.assertEqual(server.main(), 0)
            self.assertEqual(captured[0].workspace, "test")
            self.assertEqual(captured[0].pair_filter, {"observer_id": "agent", "observed_id": "person"})

    def test_main_requires_explicit_route_when_sync_ledger_enabled(self):
        from unittest.mock import patch, Mock
        route = {"name": "synthetic", "workspace": "test", "observer": "agent", "observed": "person"}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            spec = {"token_sha256": hashlib.sha256(b"synthetic").hexdigest(),
                    "scopes": ["memory", "memory:write"], "persona": []}
            config = {"clients": {"client": spec}, "persona": {}}
            path.write_text(json.dumps(config))
            with patch.dict("os.environ", {"MNEMOSYNE_CONFIG": str(path),
                    "MNEMOSYNE_TOKEN": "synthetic", "MNEMOSYNE_TOKEN_FILE": "",
                    "MNEMOSYNE_SYNC_LEDGER": str(Path(temp).resolve() / "ledger")}), \
                    patch.object(server, "build_server", return_value=Mock()) as build:
                from contextlib import redirect_stderr
                from io import StringIO
                with redirect_stderr(StringIO()):
                    self.assertEqual(server.main(), 1)
                build.assert_not_called()
                spec["memory_route"] = route
                path.write_text(json.dumps(config))
                # main intentionally consumes the environment token on every startup.
                with patch.dict("os.environ", {"MNEMOSYNE_TOKEN": "synthetic"}):
                    self.assertEqual(server.main(), 0)
                self.assertEqual(build.call_args.kwargs["sync"].route["name"], "synthetic")

    def test_authenticated_client_selects_only_server_configured_route(self):
        config = {"clients": {
            "synthetic-a": {"token_sha256": hashlib.sha256(b"synthetic-a").hexdigest(),
                            "scopes": ["memory", "memory:write"], "persona": [],
                            "memory_route": {"name": "project-a", "workspace": "test-a",
                                             "observer": "agent-a", "observed": "person-a"}},
            "synthetic-b": {"token_sha256": hashlib.sha256(b"synthetic-b").hexdigest(),
                            "scopes": ["memory"], "persona": [],
                            "memory_route": {"name": "project-b", "workspace": "test-b",
                                             "observer": "agent-b", "observed": "person-b"}}}, "persona": {}}
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            path.write_text(json.dumps(config))
            client, _, _, _ = server.load_config(path, "synthetic-a")
            self.assertEqual(server.load_memory_route(path, client),
                             config["clients"]["synthetic-a"]["memory_route"])
            with self.assertRaises(ValueError):
                server.load_memory_route(path, "unknown")


class MemoryStore:
    """Synthetic in-process provider used without network or production data."""
    def __init__(self):
        self.records = {}
        self.writes = 0

    def conclude(self, source, conclusion):
        self.writes += 1
        record = {"id": str(self.writes), "source": source,
                  "conclusion": f"[mnemosyne source={source}; timestamp=synthetic] {conclusion}"}
        self.records[record["id"]] = record
        return record

    def read(self, record_id):
        return self.records[record_id]

    def find_sync(self, source, payload):
        return [row for row in self.records.values()
                if row["source"] == source and row["conclusion"].split("] ", 1)[1] == payload]


class SyncToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_instance_auth_rejects_another_clients_token(self):
        verifier = server.StaticClient("synthetic-client", {"memory", "memory:write"},
            hashlib.sha256(b"synthetic-token-a").hexdigest())
        self.assertIsNone(await verifier.verify_token("synthetic-token-b"))
        identity = await verifier.verify_token("synthetic-token-a")
        assert identity is not None
        self.assertEqual(identity.client_id, "synthetic-client")

    async def test_sync_tool_is_opt_in_and_requires_read_write_permissions(self):
        with tempfile.TemporaryDirectory() as temp:
            from mnemosyne.sync import SyncLedger
            ledger = SyncLedger(Path(temp).resolve() / "ledger", "synthetic-client", {"name": "test"}, MemoryStore())
            for scopes, enabled, expected in [({"memory", "memory:write"}, True, True),
                                              ({"memory"}, True, False),
                                              ({"memory:write"}, True, False),
                                              ({"memory", "memory:write"}, False, False)]:
                bridge = server.build_server("synthetic-client", scopes, {}, ledger.store,
                    server.StaticClient("synthetic-client", scopes, "0" * 64),
                    "http://127.0.0.1:19999", sync=ledger if enabled else None)
                tools = {tool.name: tool for tool in await bridge.list_tools()}
                if "memory" in scopes:
                    description = tools["memory_search"].description or ""
                    self.assertIn("authorized", description)
                self.assertEqual("memory_sync" in tools, expected)
                if expected:
                    self.assertEqual(set(tools["memory_sync"].input_schema["properties"]),
                                     {"request_id", "conclusion"})
                    result = await bridge.call_tool("memory_sync", {"request_id": "synthetic-turn",
                                                                    "conclusion": "Synthetic fact"})
                    from mcp.types import CallToolResult
                    assert isinstance(result, CallToolResult)
                    self.assertFalse(result.is_error)
                    assert result.structured_content is not None
                    self.assertEqual(result.structured_content["state"], "verified")
                    self.assertEqual(result.structured_content["source"], "synthetic-client")


class SyncTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve() / "ledger"
        self.store = MemoryStore()
        self.route = {"name": "synthetic-a", "workspace": "test", "observer": "agent",
                      "observed": "person", "base_url": "http://synthetic.invalid"}

    def ledger(self, client="synthetic-client", route=None):
        from mnemosyne.sync import SyncLedger
        return SyncLedger(self.directory, client, route or self.route, self.store)

    def test_lost_create_response_reconciles_exact_marker_without_reposting(self):
        original = self.store.conclude
        def lose_response(source, conclusion):
            original(source, conclusion)
            raise TimeoutError("synthetic response loss")
        self.store.conclude = lose_response
        receipt = self.ledger().submit("lost-response", "Synthetic fact")
        self.assertEqual(receipt["state"], "write_uncertain")
        self.assertIsNone(receipt["record_id"])
        receipt = self.ledger().submit("lost-response", "Synthetic fact")
        self.assertEqual(receipt["state"], "verified")
        self.assertEqual(receipt["record_id"], "1")
        self.assertEqual(self.store.writes, 1)

    def test_same_request_with_changed_content_is_rejected_before_provider_access(self):
        self.ledger().submit("stable-key", "First synthetic fact")
        with self.assertRaisesRegex(ValueError, "Request content conflict"):
            self.ledger().submit("stable-key", "Different synthetic fact")
        self.assertEqual(self.store.writes, 1)

    def test_invalid_request_input_never_creates_a_provider_record(self):
        for request_id, conclusion in [("", "fact"), ("x" * 257, "fact"),
                                       ("key", " "), ("key", "x" * 15801),
                                       ("key", None), (123, "fact")]:
            with self.subTest(request_id=request_id):
                with self.assertRaises(ValueError):
                    self.ledger().submit(request_id, conclusion)
        self.assertEqual(self.store.writes, 0)

    def test_readback_outage_preserves_created_id_and_retries_only_read(self):
        original = self.store.read
        def unavailable(record_id):
            raise TimeoutError("synthetic read unavailable")
        self.store.read = unavailable
        receipt = self.ledger().submit("readback", "Synthetic fact")
        self.assertEqual(receipt["state"], "created_unverified")
        self.assertEqual(receipt["record_id"], "1")
        self.store.read = original
        self.assertEqual(self.ledger().submit("readback", "Synthetic fact")["state"], "verified")
        self.assertEqual(self.store.writes, 1)

    def test_wrong_readback_content_cannot_be_verified(self):
        original = self.store.conclude
        def wrong_content(source, conclusion):
            record = original(source, "Different synthetic fact")
            return record
        self.store.conclude = wrong_content
        receipt = self.ledger().submit("wrong", "Synthetic fact")
        self.assertEqual(receipt["state"], "created_unverified")
        self.assertEqual(self.ledger().submit("wrong", "Synthetic fact")["state"], "created_unverified")
        self.assertEqual(self.store.writes, 1)

    def test_uncertain_absence_never_authorizes_a_second_create(self):
        def offline(source, conclusion):
            self.store.writes += 1
            raise TimeoutError("synthetic offline")
        self.store.conclude = offline
        for _ in range(3):
            receipt = self.ledger().submit("offline", "Synthetic fact")
            self.assertEqual(receipt["state"], "write_uncertain")
        self.assertEqual(self.store.writes, 1)

    def test_crash_after_provider_acceptance_reconciles_after_restart(self):
        original = self.store.conclude
        def interrupted(source, conclusion):
            original(source, conclusion)
            raise SystemExit("synthetic process interruption")
        self.store.conclude = interrupted
        with self.assertRaises(SystemExit):
            self.ledger().submit("crash", "Synthetic fact")
        receipt = self.ledger().submit("crash", "Synthetic fact")
        self.assertEqual(receipt["state"], "verified")
        self.assertEqual(self.store.writes, 1)

    def test_ambiguous_marker_matches_remain_uncertain(self):
        original = self.store.conclude
        def duplicate_response_loss(source, conclusion):
            original(source, conclusion)
            original(source, conclusion)
            raise TimeoutError("synthetic existing provider duplicates")
        self.store.conclude = duplicate_response_loss
        self.ledger().submit("ambiguous", "Synthetic fact")
        self.assertEqual(self.ledger().submit("ambiguous", "Synthetic fact")["state"], "write_uncertain")
        self.assertEqual(self.store.writes, 2)

    def test_client_and_route_namespaces_do_not_reuse_each_others_receipts(self):
        a = self.ledger().submit("same-key", "Synthetic fact")
        b = self.ledger(client="other-client").submit("same-key", "Synthetic fact")
        c = self.ledger(route={**self.route, "observed": "other-person"}).submit("same-key", "Synthetic fact")
        self.assertEqual(len({a["record_id"], b["record_id"], c["record_id"]}), 3)
        self.assertNotEqual(a["source"], b["source"])

    def test_concurrent_same_key_submissions_make_one_provider_write(self):
        from concurrent.futures import ThreadPoolExecutor
        import threading
        entered, finish = threading.Event(), threading.Event()
        original = self.store.conclude
        def slow_create(source, conclusion):
            entered.set()
            if not finish.wait(timeout=5):
                raise RuntimeError("synthetic test barrier timeout")
            return original(source, conclusion)
        self.store.conclude = slow_create
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(self.ledger().submit, "concurrent", "Synthetic fact")
            try:
                self.assertTrue(entered.wait(timeout=5))
                second = pool.submit(self.ledger().submit, "concurrent", "Synthetic fact")
                self.assertEqual(second.result(timeout=5)["state"], "write_uncertain")
            finally:
                finish.set()
            self.assertEqual(first.result(timeout=5)["state"], "verified")
        self.assertEqual(self.store.writes, 1)

    def test_malformed_readback_is_never_a_verified_receipt(self):
        self.store.read = lambda record_id: None
        receipt = self.ledger().submit("bad-read", "Synthetic fact")
        self.assertEqual(receipt["state"], "created_unverified")
        self.assertEqual(receipt["record_id"], "1")

    def test_verified_receipt_replays_after_restart_without_duplicate_write(self):
        receipt = self.ledger().submit("synthetic-turn", "Synthetic fact")
        self.assertEqual(receipt["state"], "verified")
        self.assertEqual(receipt["record_id"], "1")
        self.assertEqual(receipt["scope"], "synthetic-a")
        self.assertNotIn("Synthetic fact", json.dumps(receipt))
        self.assertEqual(self.ledger().submit("synthetic-turn", "Synthetic fact"), receipt)
        self.assertEqual(self.store.writes, 1)


if __name__ == "__main__":
    unittest.main()
