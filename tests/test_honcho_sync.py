from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import unittest

from mnemosyne.server import HonchoHTTPStore


class HonchoSyncTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.pages = {}
        outer = self
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append((self.path, body))
                response = outer.pages[self.path]
                if callable(response):
                    response = response(body)
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps(response).encode())

            def log_message(self, format, *args):
                pass
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup_server)
        self.store = HonchoHTTPStore(f"http://127.0.0.1:{self.http.server_port}",
                                     "synthetic", "observer-a", "person-a")
        self.base = "/v3/workspaces/synthetic/conclusions"

    def cleanup_server(self):
        self.http.shutdown()
        self.http.server_close()
        self.thread.join(timeout=5)

    def test_real_adapter_sync_normalizes_whitespace_before_fingerprinting(self):
        from pathlib import Path
        import tempfile
        from mnemosyne.sync import SyncLedger
        records = []
        def create(body):
            row = {**body["conclusions"][0], "id": "synthetic-created-id"}
            records.append(row)
            return [row]
        self.pages[self.base] = create
        self.pages[self.base + "/list?page=1&size=1"] = lambda body: {"items": records}
        with tempfile.TemporaryDirectory() as temp:
            ledger = SyncLedger(Path(temp).resolve() / "ledger", "synthetic-client", {"name": "test"}, self.store)
            receipt = ledger.submit("synthetic-turn", "  Synthetic fact \n")
            self.assertEqual(receipt["state"], "verified")
            self.assertEqual(ledger.submit("synthetic-turn", "Synthetic fact"), receipt)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["observer_id"], "observer-a")
        self.assertEqual(records[0]["observed_id"], "person-a")
        self.assertEqual(self.requests[1][1]["filters"], {
            "observer_id": "observer-a", "observed_id": "person-a", "id": {"in": ["synthetic-created-id"]}})

    def test_reconciliation_scan_limit_cannot_return_a_partial_success(self):
        item = {"id": "synthetic", "content": "[mnemosyne source=client-a; timestamp=synthetic] marked"}
        for page in range(1, 21):
            self.pages[self.base + f"/list?page={page}&size=100"] = {"items": [item] * 100}
        with self.assertRaisesRegex(RuntimeError, "scan incomplete"):
            self.store.find_sync("client-a", "marked")
        self.assertEqual(len(self.requests), 20)

    def test_malformed_listing_fails_closed(self):
        for response in [{}, {"items": [None]}, {"items": "invalid"}]:
            self.pages[self.base + "/list?page=1&size=100"] = response
            with self.assertRaisesRegex(RuntimeError, "Unexpected Honcho list response"):
                self.store.find_sync("client-a", "marked")

    def test_exact_marker_lookup_paginates_with_authorized_pair_filter(self):
        payload = "[mnemosyne sync=synthetic-marker] Synthetic fact"
        filler = {"id": "other", "content": "Unrelated synthetic record"}
        expected = {"id": "synthetic-id", "content":
                    f"[mnemosyne source=client-a; timestamp=synthetic] {payload}"}
        self.pages[self.base + "/list?page=1&size=100"] = {"items": [filler] * 100}
        self.pages[self.base + "/list?page=2&size=100"] = {"items": [expected,
            {**expected, "id": "spoof", "content": expected["content"] + " extra"}]}
        rows = self.store.find_sync("client-a", payload)
        self.assertEqual([row["id"] for row in rows], ["synthetic-id"])
        self.assertEqual(len(self.requests), 2)
        for _, body in self.requests:
            self.assertEqual(body, {"filters": {"observer_id": "observer-a", "observed_id": "person-a"}})


if __name__ == "__main__":
    unittest.main()
