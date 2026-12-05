import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing


class StopHookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name).resolve() / "outbox"
        self.event = {"hook_event_name": "Stop", "session_id": "synthetic-session",
                      "turn_id": "synthetic-turn", "stop_hook_active": False,
                      "last_assistant_message": "Synthetic private text must not be copied",
                      "transcript_path": "/synthetic/private/transcript.jsonl"}

    def hook(self, event=None, **env):
        return subprocess.run(
            [sys.executable, "-m", "mnemosyne.codex_stop", "--outbox", str(self.directory),
             "--profile", "synthetic-codex"],
            input=json.dumps(self.event if event is None else event), text=True,
            capture_output=True, env={**os.environ, **env}, timeout=5)

    def test_rejects_malformed_or_unbounded_input_without_echoing_it(self):
        for event in [[], {}, {**self.event, "turn_id": ""},
                      {**self.event, "turn_id": 123},
                      {**self.event, "session_id": "x" * 257},
                      {**self.event, "last_assistant_message": "private" * 12000}]:
            with self.subTest(event_type=type(event).__name__):
                result = self.hook(event)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout.strip(), "{}")
                self.assertEqual(result.stderr.strip(), "Mnemosyne Stop: enqueue_failed")
        self.assertFalse(self.directory.exists())

    def test_filters_recursive_worker_and_non_stop_events(self):
        for event, env in [({**self.event, "stop_hook_active": True}, {}),
                           ({**self.event, "hook_event_name": "SubagentStop"}, {}),
                           ({**self.event, "hook_event_name": "SessionEnd"}, {}),
                           (self.event, {"MNEMOSYNE_SYNC_WORKER": "1"})]:
            with self.subTest(event=event["hook_event_name"], env=env):
                result = self.hook(event, **env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "{}")
                self.assertFalse(self.directory.exists())

    def test_refuses_unsafe_outbox_permissions_and_symlinks(self):
        self.directory.mkdir(mode=0o755)
        result = self.hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.directory / "outbox.sqlite3").exists())
        self.directory.chmod(0o700)
        target = Path(self.temp.name) / "target"
        target.write_text("synthetic untouched")
        (self.directory / "outbox.sqlite3").symlink_to(target)
        result = self.hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(target.read_text(), "synthetic untouched")

    def test_duplicate_event_survives_separate_process_replay(self):
        self.assertEqual(self.hook().returncode, 0)
        before = self.rows()
        self.assertEqual(self.hook().returncode, 0)
        self.assertEqual(self.rows(), before)
        self.event["turn_id"] = "second-turn"
        self.assertEqual(self.hook().returncode, 0)
        self.assertEqual(len(self.rows()), 2)

    def test_queue_full_refuses_new_event_but_accepts_duplicate(self):
        self.assertEqual(self.hook().returncode, 0)
        with closing(sqlite3.connect(self.directory / "outbox.sqlite3")) as db, db:
            db.executemany("INSERT INTO jobs VALUES (?, '{}', 'awaiting_review')",
                           [(str(i),) for i in range(9999)])
        self.assertEqual(self.hook().returncode, 0)
        self.event["turn_id"] = "overflow"
        result = self.hook()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.rows()), 10000)

    def test_killed_uncommitted_writer_rolls_back_on_restart(self):
        self.assertEqual(self.hook().returncode, 0)
        code = ("import sqlite3,sys; db=sqlite3.connect(sys.argv[1]); "
                "db.execute('BEGIN IMMEDIATE'); "
                "db.execute(\"INSERT INTO jobs VALUES ('uncommitted', '{}', 'awaiting_review')\"); "
                "print('ready', flush=True); sys.stdin.read()")
        process = subprocess.Popen([sys.executable, "-c", code,
                                    str(self.directory / "outbox.sqlite3")],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        assert process.stdin is not None and process.stdout is not None
        try:
            self.assertEqual(process.stdout.readline().strip(), "ready")
            process.kill()
            process.wait(timeout=5)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            process.stdin.close()
            process.stdout.close()
        self.assertEqual(self.hook().returncode, 0)
        self.assertEqual(len(self.rows()), 1)

    def test_lock_contention_returns_failure_without_claiming_enqueue(self):
        self.assertEqual(self.hook().returncode, 0)
        self.event["turn_id"] = "locked-turn"
        with closing(sqlite3.connect(self.directory / "outbox.sqlite3")) as db:
            db.execute("BEGIN IMMEDIATE")
            result = self.hook()
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout.strip(), "{}")
            self.assertEqual(result.stderr.strip(), "Mnemosyne Stop: enqueue_failed")
            db.rollback()
        self.assertEqual(len(self.rows()), 1)
        self.assertEqual(self.hook().returncode, 0)
        self.assertEqual(len(self.rows()), 2)

    def test_existing_world_readable_database_is_rejected(self):
        self.assertEqual(self.hook().returncode, 0)
        (self.directory / "outbox.sqlite3").chmod(0o644)
        self.assertNotEqual(self.hook().returncode, 0)
        self.assertEqual(len(self.rows()), 1)

    def test_deeply_nested_json_fails_with_safe_error_protocol(self):
        result = subprocess.run(
            [sys.executable, "-m", "mnemosyne.codex_stop", "--outbox", str(self.directory),
             "--profile", "synthetic-codex"],
            input="[" * 10000 + "0" + "]" * 10000, text=True, capture_output=True, timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), "{}")
        self.assertEqual(result.stderr.strip(), "Mnemosyne Stop: enqueue_failed")
        self.assertFalse(self.directory.exists())

    def rows(self):
        with closing(sqlite3.connect(self.directory / "outbox.sqlite3")) as db, db:
            return db.execute("SELECT event_key, payload, state FROM jobs").fetchall()

    def test_offline_stop_commits_minimized_record_before_return(self):
        result = self.hook(HTTPS_PROXY="http://127.0.0.1:1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {})
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        payload = json.loads(rows[0][1])
        self.assertEqual(payload["turn_id"], "synthetic-turn")
        self.assertEqual(rows[0][2], "awaiting_review")
        self.assertNotIn("private", rows[0][1])
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.directory / "outbox.sqlite3").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
