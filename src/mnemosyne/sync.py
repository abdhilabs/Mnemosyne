"""Opt-in receipt ledger. This is not provider-side atomic idempotency."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from mnemosyne.journal import private_db


def matches_payload(record: dict[str, Any], source: str, payload: str) -> bool:
    content = record.get("conclusion")
    return (record.get("source") == source and isinstance(content, str)
            and content.startswith(f"[mnemosyne source={source};")
            and content.partition("] ")[2] == payload)


class SyncLedger:
    def __init__(self, directory: Path, client: str, route: dict[str, str], store: Any):
        self.directory = directory
        self.client = client
        self.route = route
        self.store = store
        self.namespace = hashlib.sha256(json.dumps([client, route], sort_keys=True).encode()).hexdigest()

    def submit(self, request_id: str, conclusion: str) -> dict[str, Any]:
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 256:
            raise ValueError("Invalid request ID")
        if not isinstance(conclusion, str) or not conclusion.strip() or len(conclusion) > 15800:
            raise ValueError("Conclusion must contain 1-15800 characters")
        conclusion = conclusion.strip()
        fingerprint = hashlib.sha256(conclusion.encode()).hexdigest()
        key = hashlib.sha256(json.dumps([self.namespace, request_id]).encode()).hexdigest()
        payload = f"[mnemosyne sync={key}] {conclusion}"
        with private_db(self.directory, "receipts.sqlite3") as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS receipts (event_key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, state TEXT NOT NULL, record_id TEXT)")
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT fingerprint, state, record_id FROM receipts WHERE event_key=?", (key,)).fetchone()
            fresh = row is None
            if row is not None and row[0] != fingerprint:
                raise ValueError("Request content conflict")
            if fresh:
                row = (fingerprint, "write_uncertain", None)
                db.execute("INSERT INTO receipts VALUES (?, ?, ?, ?)", (key, *row))
        # Commit intent BEFORE calling the provider. Crashes here must never authorize a second POST.
        assert row is not None
        if row[1] != "verified":
            try:
                if row[2] is not None:
                    record = {"id": row[2]}
                elif fresh:
                    record = self.store.conclude(self.client, payload)
                else:
                    matches = self.store.find_sync(self.client, payload)
                    record = matches[0] if len(matches) == 1 else None
                if record is not None:
                    record_id = record["id"]
                    if not isinstance(record_id, str) or not record_id:
                        raise ValueError("Invalid provider ID")
                    with private_db(self.directory, "receipts.sqlite3") as db, db:
                        db.execute("UPDATE receipts SET state='created_unverified', record_id=? WHERE event_key=? AND state!='verified'",
                                   (record_id, key))
                    row = (fingerprint, "created_unverified", record_id)
                    readback = self.store.read(record_id)
                    if (isinstance(readback, dict) and readback.get("id") == record_id
                            and matches_payload(readback, self.client, payload)):
                        with private_db(self.directory, "receipts.sqlite3") as db, db:
                            db.execute("UPDATE receipts SET state='verified', record_id=? WHERE event_key=?",
                                       (record_id, key))
                        row = (fingerprint, "verified", record_id)
            except (RuntimeError, ValueError, OSError, KeyError, TypeError):
                pass  # Uncertain is durable; a retry may reconcile reads but must never recreate.
        return {"request_id": request_id, "source": self.client, "scope": self.route["name"],
                "content_sha256": row[0], "state": row[1], "record_id": row[2]}
