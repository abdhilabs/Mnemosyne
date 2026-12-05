"""Synthetic-only local Stop diagnostic. Does not install hooks or contact MCP."""
from contextlib import closing
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

from mnemosyne.journal import private_db

FIELDS = ("hook_event_name", "session_id", "turn_id", "stop_hook_active")


def record(directory, detail):
    with private_db(directory, "probe.sqlite3") as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS observations (id INTEGER PRIMARY KEY, detail TEXT NOT NULL)")
        db.execute("INSERT INTO observations(detail) VALUES (?)", (json.dumps(detail),))


def adapter(args, raw):
    started = time.monotonic()
    result = subprocess.run(
        [sys.executable, "-m", "mnemosyne.codex_stop", "--outbox", str(args.outbox),
         "--profile", args.profile], input=raw, capture_output=True, timeout=2)
    return result, round((time.monotonic() - started) * 1000, 3)


def observe(args):
    record(args.state, {"phase": "started"})
    raw = sys.stdin.buffer.read(65537)
    event = json.loads(raw)
    if not isinstance(event, dict):
        raise ValueError("Expected object")
    # Never store arbitrary input, transcript location, assistant text or stderr.
    minimal = {key: event.get(key) for key in FIELDS}
    if (minimal["hook_event_name"] != "Stop" or minimal["stop_hook_active"] is not False
            or any(not isinstance(value, str) or not value.strip() or len(value) > 256
                   for value in (minimal["session_id"], minimal["turn_id"]))):
        raise ValueError("Not an eligible root Stop")
    result, elapsed = adapter(args, raw)
    record(args.state, {"phase": "finished", "event": minimal,
                       "exit_code": result.returncode, "elapsed_ms": elapsed,
                       "stdout_ok": result.stdout.strip() == b"{}",
                       "stderr_empty": not result.stderr})
    print("{}")
    return 0 if result.returncode == 0 and result.stdout.strip() == b"{}" else 1


def verify(args, replay):
    # Read-only: absence is a failure, never create a missing outbox during inspection.
    with closing(sqlite3.connect((args.state / "probe.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        observations = [json.loads(row[0]) for row in
                        db.execute("SELECT detail FROM observations ORDER BY id")]
    if len(observations) != 2 or observations[0] != {"phase": "started"}:
        raise ValueError("Expected one completed invocation in a fresh probe directory")
    finish = observations[1]
    event = {"hook_event_name": "Stop", "stop_hook_active": False,
             "session_id": args.session, "turn_id": args.turn}
    if (finish["phase"] != "finished" or finish["event"] != event
            or finish["exit_code"] != 0 or not finish["stdout_ok"]
            or not finish["stderr_empty"] or not 0 <= finish["elapsed_ms"] < 2000):
        raise ValueError("Hook identity, exit, protocol or latency mismatch")
    payload = {"schema_version": 1, "policy_version": "metadata-only-v1",
               "profile": args.profile, "session_id": args.session, "turn_id": args.turn}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    key = hashlib.sha256(encoded.encode()).hexdigest()
    with closing(sqlite3.connect((args.outbox / "outbox.sqlite3").as_uri() + "?mode=ro", uri=True)) as db:
        before = db.execute("SELECT event_key, payload, state FROM jobs ORDER BY event_key").fetchall()
        if before != [(key, encoded, "awaiting_review")]:
            raise ValueError("Expected exactly one matching minimized awaiting_review row")
        if replay:
            result, _ = adapter(args, json.dumps(event).encode())
            after = db.execute("SELECT event_key, payload, state FROM jobs ORDER BY event_key").fetchall()
            if result.returncode != 0 or result.stdout.strip() != b"{}" or result.stderr or after != before:
                raise ValueError("Replay changed queue or failed")
    print(json.dumps({"rows": len(before), "event_key": key, "session_id": args.session,
                      "turn_id": args.turn, "elapsed_ms": finish["elapsed_ms"],
                      "dedupe_verified": replay}))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("observe", "verify", "replay"))
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--outbox", type=Path, required=True)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--session")
    parser.add_argument("--turn")
    args = parser.parse_args()
    args.state = args.state.absolute()
    args.outbox = args.outbox.absolute()
    try:
        return observe(args) if args.mode == "observe" else verify(args, args.mode == "replay")
    except (ValueError, RecursionError, TypeError, KeyError, OSError, sqlite3.Error, subprocess.TimeoutExpired):
        # A start without a finish distinguishes interruption/timeout from no invocation.
        if args.mode == "observe":
            print("{}")
        print("Mnemosyne probe: failed; inspect phase, runtime and private paths", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
