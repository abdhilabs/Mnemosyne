# Mac Mini: metadata-only Codex Stop queue PoC

## Scope and limits

This proof of concept (PoC) is not a deployed auto-sync service. The historical branch and filenames retain “autosync”. It implements two independent components, with no connection between them:

1. `python -m mnemosyne.codex_stop`: a standard-library-only, offline Stop command handler. It durably queues metadata only, never reads a transcript, invokes a model, contacts MCP, or writes Honcho. Jobs start as `awaiting_review`, not `synced`.
2. Optional authenticated `memory_sync(request_id, conclusion)`: a server-side receipt path for already approved content, with durable intent, exact readback, and fail-closed reconciliation. It does not drain or acknowledge the Mac queue or extract facts. A receipt does not change a queue row's state.

No worker, launchd agent, historical backfill, automatic family-private routing, or live configuration is installed by this PoC. Mac Mini rollout needs separate supervision, code review, and explicit operator approval. Other agent installations are out of scope.

Native Codex hook firing remains unverified. A prior `codex exec` attempt completed without a queue row; its cause remains unresolved. GUI/IDE, restart, and sleep/wake behavior are not certified. Earlier Mac adapter/probe checks passed, but the full offline gate, including the literal shell-stage suite, still needs a Mac operator run. Linux tests and disposable-provider integration do not establish native Mac coverage.

Use the authoritative [Codex Stop validation and no-row diagnosis runbook](codex-stop-validation.md) for offline gates, native acceptance, diagnostics, and exact-backup rollback. Its marked shell blocks are exercised by tests. This overview does not authorize hook installation, config/trust changes, model turns, or server writes.

Codex behavior was researched against CLI 0.173.0. Check the actual executable, runtime, and effective `CODEX_HOME` before any approved native test. CLI evidence is not GUI/IDE coverage. Sources: [Codex hooks](https://developers.openai.com/codex/hooks/) and pinned [Stop input](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/stop.rs).

## Get the reviewed feature branch

Use Git and a new, isolated checkout. These commands fetch source over the network; subsequent offline tests do not need Codex, credentials, a running Mnemosyne server, or Honcho. Do not run the README's server setup/start steps for a queue-only test.

After the feature branch has been published, clone it explicitly into a new directory:

```sh
git clone --single-branch --branch feat/mnemosyne-codex-autosync-poc \
  https://github.com/abdhilabs/Mnemosyne.git Mnemosyne-poc
cd Mnemosyne-poc
git branch --show-current
git rev-parse HEAD
```

Alternatively, in an existing isolated clone, first inspect `git status --short`. Continue only if it is clean and not serving a running installation. Fetch only the feature ref and check it out detached, without moving a local branch:

```sh
git status --short
git fetch origin refs/heads/feat/mnemosyne-codex-autosync-poc:refs/remotes/origin/feat/mnemosyne-codex-autosync-poc
git switch --detach origin/feat/mnemosyne-codex-autosync-poc
git rev-parse HEAD
```

If the remote branch is absent or Git refuses a step, stop. Do not substitute `main`, reset local changes, or merge/rebase another branch. Confirm the printed commit against the published handoff before testing. The reviewed validation baseline is `3c4fd35c87be5e9ca6041c90e243cb088e45fb06`; publication may add documentation-only descendants.

This feature branch is separate from `main`. Checkout and tests neither merge nor deploy it. The reviewed PoC predates `main`'s independent provider-strategy/hardening and reusable-skill changes; those are not included here. Use this branch's documentation, source, and example config together. Do not import `main`'s configuration assumptions into this PoC.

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

## Stage A — offline checks without hook installation

Prerequisites: the reviewed checkout above, a local owner-controlled test directory, and Python 3.11 or later. Mac system Python 3.9 is unsupported. Choose a supported interpreter explicitly; the Homebrew path below is an example of an already installed runtime, not an installation command. If it is absent, stop and arrange a supported runtime separately. Do not install packages into system Python.

From the checkout root, run the standard-library-only adapter, diagnostic probe, and literal runbook suites:

```sh
PY=/opt/homebrew/bin/python3
"$PY" --version                         # require >=3.11
PYTHONPATH=src "$PY" -W error::ResourceWarning -m unittest discover -s tests -p test_autosync.py -v
PYTHONPATH=src "$PY" -W error::ResourceWarning -m unittest discover -s tests -p test_codex_stop_probe.py -v
PYTHONPATH=src "$PY" -W error::ResourceWarning -m unittest discover -s tests -p test_codex_stop_runbook.py -v
"$PY" -m compileall -q src tests tools
```

On another platform, replace `PY` with the absolute path to its supported interpreter. See the [authoritative offline gate](codex-stop-validation.md#2-offline-gate-safe-without-hook-installation) for test isolation and diagnostic contracts. The shell-stage tests use temporary synthetic configs, not your real Codex home, and never launch Codex.

The full suite additionally needs an isolated Python environment already provisioned with `mcp==2.3.0` from this branch's `requirements.txt`. Provisioning dependencies, if needed, is a separate network-enabled prerequisite. No live config, token, or provider is needed. Replace the placeholder with that environment's absolute interpreter path:

```sh
PYTHONPATH=src /ABSOLUTE/VENV/bin/python -W error::ResourceWarning -m unittest discover -s tests -v
/ABSOLUTE/VENV/bin/python -m compileall -q src tests tools
```

Tests use temporary journals and synthetic data only. Provider adapter tests bind an ephemeral loopback HTTP server; they never use `HONCHO_*` or contact a configured memory endpoint. Baseline config and MCP tool-schema/permission tests are included. Neither test path starts a deployed service or proves native hook firing.

### Inspect and replay a synthetic queue event

For a manual adapter-only check, keep `PY` set to a supported interpreter. The inspection command also needs `sqlite3` with `-readonly` support. Choose a fresh local path under a trusted, owner-controlled parent, with no symlink components. The example path must not already exist. Do not use the native validation run directory or any real delivery ledger.

```sh
OUTBOX="$HOME/Library/Application Support/Mnemosyne-PoC/offline-outbox"
printf '%s\n' '{"hook_event_name":"Stop","session_id":"synthetic-session","turn_id":"synthetic-turn","stop_hook_active":false,"last_assistant_message":"Synthetic text discarded"}' |
  PYTHONPATH=src "$PY" -m mnemosyne.codex_stop --outbox "$OUTBOX" --profile synthetic-mac
sqlite3 -readonly "$OUTBOX/outbox.sqlite3" 'SELECT event_key, payload, state FROM jobs;'
```

Expected conditions, not precomputed results:

- The adapter exits 0 and prints `{}`. Readback shows one `awaiting_review` row, with no assistant text or transcript path.
- Repeat the same pipe with identical profile/session/turn: still one identical row and event key. Change only `turn_id`: a second row.
- Set `stop_hook_active` to boolean `true`, or set `MNEMOSYNE_SYNC_WORKER=1` on the adapter process: no additional row. A guarded or recursive call is skipped, not evidence of coverage.
- Repeat the same event in a new shell with the same interpreter, path, and profile to check process-restart replay. This is not a Codex restart or sleep/wake test.

Keep event IDs and payloads private even though they contain metadata only. A row proves local enqueue, not memory delivery. There is no automatic extraction, drain, ACK, or pruning. The tests also kill an uncommitted SQLite writer and check rollback/replay. Run the offline gate on the Mac to verify platform behavior; Linux checks do not certify Mac filesystem durability or sleep/wake.

## Stage B — native validation requires explicit approval

Use only the [authoritative native validation procedure](codex-stop-validation.md#3-operator-preflight-and-exact-private-backup-approval-required), not an abbreviated hook fragment. It defines the candidate, bounded timeout, exact private backups, additive registration, selective trust, synthetic turn, minimized verification/replay, no-row diagnosis, and collision-safe rollback.

Approval must cover the exact runtime/surface, candidate command, config installation, trust changes, model turn, and rollback. A checkout is not authorization. Review all effective user/project/system/plugin handlers privately and preserve unrelated handlers and ordering. A worktree does not isolate user hooks. Read-only model sandboxing does not contain command-hook side effects. Never bypass trust, manually edit trusted hashes, duplicate TOML/JSON registration, or add a daemon to compensate for a nonfiring surface.

Require a fresh native invocation, exact matching metadata row, exit/latency checks, unchanged same-event replay, and verified rollback. `{}` or a completed model response alone is not a pass.

Keep the handler synchronous: no background command, MCP Stop handler, blocking continuation, or SessionEnd fallback. Use an ordinary synthetic turn without a sync prompt and leave the session open. Check that this handler causes neither a continuation nor a provider call. Attribute other hooks' behavior separately.

A successful test covers only that exact surface/runtime/config. GUI/IDE, Codex restart, offline native operation, and sleep/wake each need separately approved coverage. Preserve and report failures; the prior exec no-row result remains unresolved.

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

- Stop native testing and close the synthetic session. Follow the [authoritative exact-backup rollback and partial-failure recovery](codex-stop-validation.md#6-decision-tree-and-rollback), including collision checks and native confirmation of original hooks/trust. Do not replace a changed config blindly or treat removal of one handler as complete trust rollback. Preserve unrelated handlers. Nothing in this branch installs a service.
- Keep the offline outbox for inspection; archive/delete only the synthetic local test directory after confirming its path and that no writer is running. Never delete a server ledger used for real delivery, even during rollback.
- Unset `MNEMOSYNE_SYNC_LEDGER` in an isolated test instance to hide the new tool, then restart it; preserve its ledger. Restore the previous reviewed route only with authorization. No live server was changed by implementing this branch.
- `enqueue_failed`: inspect disk space, local ownership/modes and lock contention without exposing raw input; do not weaken permissions or silently discard the event. An unsuccessful enqueue requires source reconciliation/operator accounting.
- `write_uncertain` / `created_unverified`: reuse the same key and approved content for read-only reconciliation. Do not mint a new key, change routing, bypass via `memory_conclude`, or reset the ledger. Escalate unresolved cases with safe IDs/states, never secrets/transcripts.
