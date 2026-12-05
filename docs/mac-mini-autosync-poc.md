# Mac Mini / Codex auto-sync proof of concept

## Scope and limits

This branch is **not a deployed auto-sync service**. It implements two independently testable seams:

1. `python -m mnemosyne.codex_stop`: a standard-library-only, offline Stop command handler. It durably queues **metadata only**, never reads a transcript, invokes a model, contacts MCP, or writes Honcho. Jobs start as `awaiting_review`, not `synced`.
2. Optional authenticated `memory_sync(request_id, conclusion)`: a server-side receipt path for **already approved content**, with durable intent, exact readback, and fail-closed reconciliation. It does not drain the Mac queue or extract facts.

No worker, launchd agent, historical backfill, automatic family-private routing, or live configuration is installed by this PoC. The future live rollout target is **Mac Mini**, supervised separately by the default Hermes agent after code review and explicit operator approval. Hermes/Zann and Nouride/Laras installs are out of scope.

The design follows the completion-adapter → durable outbox → authenticated write/readback architecture from the prior research. Codex behavior was researched against CLI **0.173.0**; check the actual executable, runtime and effective `CODEX_HOME` before trying native hooks. CLI evidence is not GUI/IDE coverage. Sources: [Codex hooks](https://developers.openai.com/codex/hooks/) and pinned [Stop input](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/stop.rs).

## Local queue contract

Required stdin fields for eligible events:

```json
{"hook_event_name":"Stop","session_id":"synthetic-session","turn_id":"synthetic-turn","stop_hook_active":false}
```

- Read at most 65,537 bytes; reject input exceeding 65,536 bytes. Identifiers/profile must be nonblank strings of at most 256 characters. Malformed JSON/shape/IDs fail without echoing input.
- Non-Stop events, recursive Stop calls (`stop_hook_active` anything other than boolean `false`), and processes with `MNEMOSYNE_SYNC_WORKER=1` do not enqueue. This deliberately excludes recursive continuation turns; it is not complete turn accounting. Register only for root `Stop`, not `SubagentStop` or `SessionEnd`. Future workers must set the environment guard and must not register this hook for their own work.
- The only persisted fields are schema/policy version, local profile label, session ID and turn ID. `last_assistant_message`, transcript paths, tool outputs, tokens, claims about subjects/scopes and arbitrary extra fields are discarded. Metadata can still be sensitive; protect the journal.
- Stable key: SHA-256 of canonical JSON containing these fields. Same profile/session/turn/policy replay creates no second row; different turns remain distinct. A profile label is local provenance, **not authenticated identity**.
- SQLite uses full synchronous commits and a short 0.2-second lock timeout. The handler returns `{}` and exit 0 only after commit or an intentional skip. On failure it returns `{}`, exit **1** (never exit 2 / a Stop block decision), and a fixed `Mnemosyne Stop: enqueue_failed` stderr code. Do not treat this as successful coverage. The adapter never asks the model to continue.
- Up to 10,000 jobs are retained; a full queue refuses new jobs but accepts replays. There is no automatic pruning/ACK/deletion. Inspect and archive under operator control. Input and row caps bound normal growth; disk-full, corruption and lock failures remain visible enqueue failures.
- New journal directories/files use 0700/0600. Existing unsafe ownership/modes, symlink path components and hard-linked database files are rejected, not silently repaired. Use a local disk under a **trusted, owner-controlled parent directory**, not a shared/network filesystem. This is not a defense against malicious processes running as the same OS user.
- A committed job survives restart. SQLite rolls back interrupted transactions. A crash before commit (or a killed hook before enqueue) can lose that completion; native-source reconciliation is future work. Durability is subject to SQLite/filesystem/hardware guarantees, not a universal power-loss guarantee.

## Server routing and receipts

The existing deployment model is **one authenticated client per server instance**: startup selects one token digest and `StaticClient` verifies that digest on requests. This change does not introduce a multi-tenant token router.

An optional client entry fixes all memory search/read/conclude/sync operations to one server-authorized route:

```json
"memory_route": {
  "name": "synthetic-project",
  "workspace": "synthetic-workspace",
  "observer": "synthetic-agent",
  "observed": "synthetic-person"
}
```

The four values must match `[A-Za-z0-9_-]{1,128}`; unknown keys and partial/null routes fail initialization. If the key is absent, existing `HONCHO_*` routing is unchanged. A malformed explicit route never falls back. **Do not populate it with private deployment values in Git.** Route changes require separately approved server configuration and process restart. Configure distinct identities/instances and disjoint authorized pairs for distinct private subjects; sharing a pair intentionally shares its read scope. A model-supplied `scope`, `source` or person name cannot choose a route.

To expose `memory_sync`, an operator must explicitly set `MNEMOSYNE_SYNC_LEDGER` to a private persistent directory **and** configure a `memory_route` for the authenticated client. Without an explicit route, enabling the ledger fails startup. Both `memory` and `memory:write` grants are required for this tool. It has only `request_id` and `conclusion` arguments. Ordinary `memory_conclude` remains available under its existing permissions and **is not made idempotent**: never use that legacy operation for automatic retries.

`request_id` is a nonblank string up to 256 characters. Supply the stable queue `event_key`, not a fresh UUID on each attempt. Content must be a nonblank string up to 15,800 characters, leaving room for provenance; outer whitespace is normalized before fingerprinting. Persist exactly the same approved conclusion for all retries. The namespace binds authenticated client, route name/workspace/pair and provider base URL. Reusing a key with different normalized content fails before provider access. Changing client/route/provider URL creates a new namespace and must **not** be used to work around an unresolved request.

| State | Meaning / next action |
| --- | --- |
| `write_uncertain` | Intent committed before the first provider POST. A timeout, crash, malformed response, missing/ambiguous marker or incomplete scan must never authorize another POST. Retry the **same** request only to reconcile reads; unresolved absence requires operator review. |
| `created_unverified` | Provider ID persisted; retry only exact-ID readback. Wrong source/content/ID or unavailable readback cannot claim success. |
| `verified` | Exact authorized read returned matching source, ID and complete deterministic marked content. The receipt is historical evidence, not a guarantee the record still exists forever. Replay returns the persisted receipt without a second write. |

The ledger contains key, normalized-content SHA-256, state and provider ID, not raw conclusions or credentials. Receipts additionally identify request/client/scope. Protect both the ledger and caller-side approved content. Provider records retain existing source/timestamp provenance plus a deterministic sync marker.

Reconciliation uses authorized pair-filtered list pages (100 rows, at most 20 pages), **full exact payload/source matching**, then authorized exact-ID readback. Semantic search is not deduplication. Malformed/truncated/failed listings and duplicate exact matches remain unresolved. Pagination is not a provider snapshot; concurrent updates may affect coverage. Even an empty completed scan never permits recreation. A scan can take multiple provider timeouts and is never performed in Stop.

**Guarantee:** at most one provider-create attempt per stable namespace/key while its shared durable ledger is intact. There is no verified provider-side atomic idempotency contract. A crash after intent but before POST may remain uncertain forever. Losing/resetting/restoring an old ledger, using separate ledger directories on replicas, changing namespaces, using a new key, or bypassing through `memory_conclude` defeats the guarantee. All instances for the same namespace must use the **same local ledger file**; this PoC is not a distributed ledger. Never delete a ledger to clear an uncertain write. Back up it consistently with SQLite, and retain it across restarts/upgrades.

## Stage A — supervised Mac Mini offline tests (no configuration changes)

For the current supported-runtime checks, native-surface acceptance, diagnostic wrapper, no-row decision tree and exact-backup rollback, follow [Codex Stop validation](codex-stop-validation.md). It supersedes the abbreviated Stage A/B procedure below; native testing remains explicitly gated and is not authorized by this document.

Run these from an isolated checkout containing the reviewed PoC and the VM JSON-decoder fix, with Python 3.11+:

```sh
# Stay on the reviewed checkout; do not switch back to the pre-fix feature tip.
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
PYTHONPATH=src .venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m compileall -q src tests
```

Tests use temporary journals and synthetic data only. Provider adapter tests bind an ephemeral **loopback** HTTP server; they never use `HONCHO_*` or contact a configured memory endpoint. Baseline config tests and MCP tool-schema/permission tests are included.

Exercise the adapter by hand without Codex or MCP (choose a fresh local path):

```sh
OUTBOX="$HOME/Library/Application Support/Mnemosyne-PoC/offline-outbox"
printf '%s\n' '{"hook_event_name":"Stop","session_id":"synthetic-session","turn_id":"synthetic-turn","stop_hook_active":false,"last_assistant_message":"Synthetic text discarded"}' |
  PYTHONPATH=src .venv/bin/python -m mnemosyne.codex_stop --outbox "$OUTBOX" --profile synthetic-mac
sqlite3 -readonly "$OUTBOX/outbox.sqlite3" 'SELECT event_key, payload, state FROM jobs;'
```

Expected conditions (not precomputed results): one `awaiting_review` row; no assistant text/path in payload; shell exit 0 and stdout `{}`. Repeat the exact input: still one row. Change `turn_id`: a second row. Set `stop_hook_active:true` or `MNEMOSYNE_SYNC_WORKER=1`: no additional row. Repeat after closing the shell/restarting the test process, and offline if desired; this module has no network client. The tests also kill a writer holding an uncommitted SQLite transaction and prove rollback plus replay on restart. Run on the Mac to verify platform behavior; Linux tests do not certify sleep/wake or Mac filesystem durability.

## Stage B — native Stop firing (later, explicit approval required)

1. Have the default agent record `command -v codex`, `codex --version`, `codex features list`, effective `CODEX_HOME`, and the actual CLI/app/IDE surface. Use synthetic turns in a disposable project, with no memory tools invoked. Verify the pinned Stop fields against that runtime if the version differs. Do not print credential/config contents.
2. Review existing user/project/system/plugin hooks. Back up the **effective** hooks file privately; preserve all existing handlers (including unrelated Stop policies). Do not replace the entire file, add the command to both TOML and JSON, or assume a worktree isolates user hooks.
3. Prepare a reviewed wrapper using absolute paths (replace the placeholders locally, not in Git). It must not contain credentials:

   ```sh
   #!/bin/sh
   export PYTHONPATH='/ABSOLUTE/PATH/TO/REVIEWED/CHECKOUT/src'
   exec '/ABSOLUTE/PATH/TO/REVIEWED/CHECKOUT/.venv/bin/python' -m mnemosyne.codex_stop \
     --outbox '/ABSOLUTE/PRIVATE/LOCAL/OUTBOX' --profile synthetic-mac
   ```

4. Merge **one** command into the existing `hooks.Stop` array; this is a fragment, not a replacement file:

   ```json
   {"hooks":{"Stop":[{"hooks":[{"type":"command","command":"\"/ABSOLUTE/PATH/TO/mnemosyne-stop.sh\""}]}]}}
   ```

   Review/trust it through the installed Codex hook UI. Changed untrusted hooks may be skipped. Use the normal synchronous command handler, not a background command, MCP Stop handler, blocking continuation, or SessionEnd fallback. No launchd service is needed or authorized here.
5. Run one synthetic ordinary turn **without** a sync prompt and without closing the session. Read the local queue and match session/turn IDs. Record local command exit/failure status and elapsed time without dumping stdin or transcripts. The row must be committed before handler return; `{}` alone is not proof. Compare before/after counts so existing rows do not masquerade as new coverage.
6. Replay the captured **metadata-only** event manually, verify dedupe, restart Codex, repeat with another synthetic turn, and test offline enqueue/sleep-wake under supervision. Verify no loop/continued model turn and no Honcho call. Other installed hooks may continue or block independently; attribute behavior correctly.
7. Test each real GUI/IDE surface separately with its actual binary/home. A nonfiring surface is a failed coverage test, not a reason to add a new live daemon automatically.

## Stage C — optional isolated write/readback test (separate authorization)

The runnable test suite already exercises the real HTTP adapter against an in-process synthetic loopback provider, plus MCP tool invocation, response loss, restart/crash gaps, concurrent same-key calls, conflicts and receipt isolation. **Do not point those tests or the PoC at production.**

A future supervised provider test needs: a disposable Honcho workspace/pair, a dedicated client identity, protected token-file setup through the existing credential boundary, explicit `memory_route`, persistent ledger directory, read+write grants, and approved cleanup access. Do not reuse the production owner scope or expand to family-private facts. There is no generic person selector or automatic privacy classifier here.

Using an approved MCP client connected only to that disposable server instance:

1. Submit `memory_sync` with `{"request_id":"synthetic-mac-turn-001","conclusion":"Synthetic PoC fact: the test marker is blue."}`.
2. Require `state=verified` and retain `record_id` plus content fingerprint; call `memory_read` on that exact ID and inspect source/payload within the disposable pair.
3. Submit identical arguments again; require the same receipt/ID and one provider record. Change the conclusion under the same key; require an explicit conflict with no new record.
4. Test different authorized instance/pair isolation using synthetic identities; a foreign ID must not be readable. Payload-supplied identity/scope must never reroute writes.
5. Inject response loss only in the isolated test harness. Require `write_uncertain` followed by read-only exact reconciliation, or a named unresolved failure. Do not simulate this by killing a production service.
6. Clean up only the synthetic records through an approved provider-admin path and verify exact-ID absence. The MCP bridge has no delete tool. Preserve the ledger/receipt as historical evidence, not permission to recreate deleted test data.

No stage claims end-to-end automatic fact extraction/delivery. A privacy-reviewed worker, replay/gap accounting, queue inspection/ACK lifecycle, backpressure/alerts, real transport/auth tests and launchd integration need a separately scoped follow-up after this PoC is reviewed.

## Rollback and failure handling

- Stop native testing and remove only this PoC handler from the effective hooks source; preserve unrelated handlers and re-review trust. Stop any manually launched test process. Nothing in this branch installs a service.
- Keep the offline outbox for inspection; archive/delete only the synthetic local test directory after confirming its path and that no writer is running. Never delete a server ledger used for real delivery, even during rollback.
- Unset `MNEMOSYNE_SYNC_LEDGER` in an isolated test instance to hide the new tool, then restart it; preserve its ledger. Restore the previous reviewed route only with authorization. No live server was changed by implementing this branch.
- `enqueue_failed`: inspect disk space, local ownership/modes and lock contention without exposing raw input; do not weaken permissions or silently discard the event. An unsuccessful enqueue requires source reconciliation/operator accounting.
- `write_uncertain` / `created_unverified`: reuse the same key and approved content for read-only reconciliation. Do not mint a new key, change routing, bypass via `memory_conclude`, or reset the ledger. Escalate unresolved cases with safe IDs/states, never secrets/transcripts.
