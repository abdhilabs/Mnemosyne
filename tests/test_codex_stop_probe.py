"""Offline tests of the diagnostic wrapper, not evidence of native Codex firing."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.event = {"hook_event_name": "Stop", "session_id": "synthetic-session",
                      "turn_id": "synthetic-turn", "stop_hook_active": False,
                      "last_assistant_message": "PRIVATE-SENTINEL",
                      "transcript_path": "/private/transcript"}

    def run_probe(self, mode, **changes):
        event = {**self.event, **changes}
        return subprocess.run(
            [sys.executable, "tools/codex_stop_probe.py", mode,
             "--state", str(self.root / "probe"), "--outbox", str(self.root / "outbox"),
             "--profile", "synthetic-mac", "--session", "synthetic-session",
             "--turn", "synthetic-turn"], input=json.dumps(event),
            text=True, capture_output=True, timeout=8)

    def test_non_object_input_fails_without_traceback_or_input_echo(self):
        result = subprocess.run(
            [sys.executable, "tools/codex_stop_probe.py", "observe", "--state",
             str(self.root / "probe"), "--outbox", str(self.root / "outbox"),
             "--profile", "synthetic-mac"], input='["PRIVATE-SENTINEL"]',
            text=True, capture_output=True, timeout=8)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.strip(), "{}")
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("PRIVATE-SENTINEL", result.stderr)
        self.assertFalse((self.root / "outbox").exists())

    def test_observe_records_exit_latency_and_minimized_identity_then_verifies_replay(self):
        result = self.run_probe("observe")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "{}")
        with closing(sqlite3.connect(self.root / "probe" / "probe.sqlite3")) as db:
            records = db.execute("SELECT detail FROM observations ORDER BY id").fetchall()
        self.assertEqual(len(records), 2)
        start, finish = [json.loads(row[0]) for row in records]
        self.assertEqual(start["phase"], "started")
        self.assertEqual(finish["phase"], "finished")
        self.assertEqual(finish["exit_code"], 0)
        self.assertGreaterEqual(finish["elapsed_ms"], 0)
        self.assertEqual(finish["event"], {k: self.event[k] for k in
                         ("hook_event_name", "session_id", "turn_id", "stop_hook_active")})
        self.assertNotIn("PRIVATE-SENTINEL", str(records))
        self.assertNotIn("transcript", str(records))
        verified = self.run_probe("verify")
        self.assertEqual(verified.returncode, 0, verified.stderr)
        self.assertEqual(json.loads(verified.stdout)["rows"], 1)
        replayed = self.run_probe("replay")
        self.assertEqual(replayed.returncode, 0, replayed.stderr)
        self.assertTrue(json.loads(replayed.stdout)["dedupe_verified"])


if __name__ == "__main__":
    unittest.main()
