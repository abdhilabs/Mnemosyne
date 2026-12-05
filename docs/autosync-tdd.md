# Auto-sync PoC: executed TDD / verification record

Implementation was performed in an isolated worktree, without changing live services, agent hooks or memory. All data in the tests is synthetic. The Python interpreter actually exercised on the build host reported **Python 3.13.5**; Mac Mini testing is still pending.

## Baseline

Before edits:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

Actual baseline: **2 tests passed**, compilation succeeded.

## Failing-first development cycles

Each row records an observed failure before the corresponding production change and a green rerun afterward. Initial missing-module/API errors were missing feature surfaces, not import-path or dependency failures. Later behavior tests exercised assertions against the implemented seams. Commands were run through the terminal, not inferred.

| Slice | Observed RED | GREEN change / result |
| --- | --- | --- |
| Offline Stop enqueue | `test_offline_stop_commits_minimized_record_before_return`: subprocess exit 1, `No module named mnemosyne.codex_stop` | Added the offline SQLite adapter; test passed with one minimized committed row and private modes. |
| Malformed/bounded input | Bad shape/IDs were accepted, invalid input returned empty stdout, and oversized input created a queue | Bounded stdin, validated IDs and fixed non-sensitive error protocol; test passed. |
| Recursion/event filtering | Recursive Stop, SubagentStop, SessionEnd and worker-origin events created jobs | Added deterministic skip gates; test passed with no journal created. |
| Permissions | Existing 0755 outbox directory was accepted | Added shared private-journal boundary; private-directory and symlink-target assertions passed. |
| Capacity | Overflow event returned exit 0 at 10,000 jobs | Serialized capacity check with duplicate exception; overflow test passed without an extra row. |
| Authenticated route selection | Missing `load_memory_route` API | Added authenticated-client config selection; test passed. |
| Route validation/integration | Invalid/partial/null routes accepted; startup store still used legacy workspace | Validated explicit route and wired the selected pair into the single instance store; tests passed. |
| Durable sync receipts | Missing `mnemosyne.sync` module | Added receipt path and restart replay; test passed without a second create. |
| Lost create response | Timeout escaped the operation after synthetic provider acceptance | Committed intent before create and reconciled exact marker on replay; first receipt uncertain, second verified, one create. |
| Request validation/conflicts | Invalid keys/content accepted; changed content under the same key reused a receipt | Added boundary validation and normalized-content conflict check; tests passed before provider access. |
| Readback state/content | Read outage lost returned ID into `write_uncertain`; wrong provider content incorrectly verified | Persisted `created_unverified` ID before read; exact source/ID/payload validation; tests passed. |
| Provider reconciliation | Missing `HonchoHTTPStore.find_sync` API | Added pair-filtered exact pagination; loopback HTTP test passed including rejection of a marker with an extra suffix. |
| MCP exposure | `build_server` rejected new `sync` keyword (feature missing) | Added opt-in tool with read+write permission gates; actual MCP SDK listing/call passed. |
| Startup opt-in guard | Enabling ledger without explicit route returned startup success | Added fail-closed route requirement and ledger wiring; test passed. |
| Real-adapter whitespace | Real HTTP adapter returned `created_unverified` for otherwise valid outer whitespace | Normalized outer whitespace before fingerprint/payload; exact readback and equivalent replay passed. |
| Malformed provider read | Null readback raised `AttributeError` | Validated readback shape before verification; receipt retained `created_unverified` with known ID. |
| Route-aware tool description | MCP listing still advertised a hardcoded deployment subject | Replaced the search description with the authenticated client's authorized scope; listing test passed. |

Focused commands used during these cycles:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -p test_autosync.py -v
PYTHONPATH=src python3 -m unittest discover -s tests -p test_sync.py -v
PYTHONPATH=src python3 -m unittest discover -s tests -p test_honcho_sync.py -v
```

The full suite was rerun after each green production change. Additional regression/invariant tests were added for already implemented or preserved behavior; those passed initially and required no production changes: duplicate subprocess replay, killed uncommitted SQLite writer recovery, lock timeout, world-readable DB refusal, create absence remaining uncertain, simulated process exit after provider acceptance, concurrent same-key submissions, duplicate marker ambiguity, client/route namespaces, bounded/incomplete scans, malformed listing and token rejection. These are **not** represented as additional red-green feature cycles.

## Final executed verification

```sh
PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v
python3 -m compileall -q src tests
git diff --check
```

Actual result: **34 tests passed**; compilation and diff whitespace checks succeeded. Earlier test-helper SQLite connection resource warnings were fixed by explicitly closing connections; the final run had no such warnings.

The provider integration tests use a real ephemeral loopback HTTP server and the production HTTP adapter, not a live Honcho instance. Other receipt-state tests use an explicitly synthetic in-process provider to inject response loss, outages and crash gaps. The outbox restart test kills a real subprocess with an uncommitted transaction; the server crash-gap test injects `SystemExit` after synthetic provider acceptance. No claim is made that these substitute for a Mac power-loss/sleep-wake or production transport test.

## Still unverified / deliberately not installed

- Native Stop firing/trust, effective app/IDE coverage and filesystem/sleep-wake behavior on Mac Mini.
- A live authenticated transport to a disposable Honcho workspace and provider-version pagination behavior.
- Provider-side atomic idempotency (not assumed), distributed/replicated ledgers or loss/restoration of the ledger.
- Automatic extraction/privacy review, queue draining/ACKs, native-source gap accounting, launchd or other agents' integrations.

Use the [supervised runbook](mac-mini-autosync-poc.md) for those later checks; no production memory write or deployment was performed here.
