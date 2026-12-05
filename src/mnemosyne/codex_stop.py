"""Offline Codex Stop adapter. Queued metadata is not a memory-write receipt."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path

from mnemosyne.journal import private_db


def enqueue(directory: Path, profile: str, event: dict) -> None:
    payload = {"schema_version": 1, "policy_version": "metadata-only-v1",
               "profile": profile, "session_id": event["session_id"], "turn_id": event["turn_id"]}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    key = hashlib.sha256(encoded.encode()).hexdigest()
    with private_db(directory, "outbox.sqlite3") as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS jobs (event_key TEXT PRIMARY KEY, payload TEXT NOT NULL, state TEXT NOT NULL)")
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM jobs WHERE event_key = ?", (key,)).fetchone():
            return
        if db.execute("SELECT count(*) FROM jobs").fetchone()[0] >= 10000:
            raise ValueError("Outbox full")
        db.execute("INSERT INTO jobs VALUES (?, ?, 'awaiting_review')", (key, encoded))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outbox", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError("Input too large")
        event = json.loads(raw)
        if not isinstance(event, dict):
            raise ValueError("Invalid event")
        for value in (args.profile, event.get("session_id"), event.get("turn_id")):
            if not isinstance(value, str) or not value.strip() or len(value) > 256:
                raise ValueError("Invalid identifier")
        if (event.get("hook_event_name") != "Stop" or event.get("stop_hook_active") is not False
                or os.environ.get("MNEMOSYNE_SYNC_WORKER") == "1"):
            print("{}")
            return 0
        enqueue(args.outbox, args.profile, event)
    except (ValueError, RecursionError, OSError, sqlite3.Error):
        print("{}")
        print("Mnemosyne Stop: enqueue_failed", file=sys.stderr)
        return 1
    print("{}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
