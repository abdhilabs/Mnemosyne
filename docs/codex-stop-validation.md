# Codex Stop: validation and no-row diagnosis

## Status and authorization boundary

**Prepared, not installed.** This procedure is for an operator-supervised synthetic test after explicit approval. Do not run sections 3–6 until that approval includes the exact surface, candidate handler, private backup, config/trust changes and rollback. No production MCP/Honcho request is part of this test. A queue row is **not a delivered memory**: this PoC has neither extractor nor drain worker.

Source baseline: integration commit `47b5e84f98f1ec3aa456af3d216dc7d704f5e2d6`, plus VM regression fix `792dea27b7631f62797578be863d2b4d0ebc59a8`. This branch includes both. The separate VM task `t_b4cbcef5` reports 53 assertions through real MCP → disposable Honcho 3.8.0 → PostgreSQL, 34 unit tests, and cleanup. It explicitly did **not** verify native Codex hooks; do not substitute that result for section 5.

Read-only Mac checks during preparation found:

- Standalone `~/.local/bin/codex`, linked into `~/.codex/packages/standalone/current/bin/codex`, reports **0.173.0** and `hooks stable true`.
- `CODEX_HOME` was unset in the checked SSH environment; the actual home is on a nonstandard volume. Use `$HOME`, not `/Users/...`. An SSH shell did not include the CLI on PATH.
- The observed `codex` process had an SSH/non-TTY parent, **not an interactive-terminal coverage proof**. No `Codex.app` was found in system/user Applications. VS Code was present; its Codex extension/runtime was not verified. Operator must select the intended surface; provisional first target is a **local interactive CLI in Terminal**.
- Read-only field-level inspection confirmed `~/.codex/hooks.json` is mode 0600 with one PostToolUse group and one Stop group, both command handlers. User TOML contains hook **state** (13 entries, 6 explicitly disabled, trusted-hash fields present), not event declarations; hash presence does **not** establish current-handler trust. Prior temporary-hook rollback is a task-provided fact. No config/trust was changed in this task.
- Default `/usr/bin/python3` was **3.9.6 (unsupported)**. Homebrew `/opt/homebrew/bin/python3` was **3.14.7**. The 10 existing adapter tests plus 2 new diagnostic tests passed **on that Mac runtime**, using a temporary synthetic source-only checkout; compileall passed and staging removal was verified. No package installation was needed. The full server suite was not run on Mac because MCP was absent from that interpreter.
- The earlier `codex exec --ephemeral --skip-git-repo-check --sandbox read-only --color never -- <prompt>` completed but produced no row. Cause is **unresolved**, not proof that Stop is unsupported in exec. No model turn was rerun in this preparation task.

## 1. Evidence behind the commands

Reviewed tag [`rust-v0.173.0`](https://github.com/openai/codex/tree/rust-v0.173.0), resolved source commit `fcff6f6317b59220fa4a928b10c8f75cc706960d`:

| Source | Verified contract |
|---|---|
| [`hooks/src/events/stop.rs` L137–160](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/stop.rs#L137-L160) | Input includes `session_id`, `turn_id`, `hook_event_name=Stop`, boolean `stop_hook_active`, plus fields this adapter discards. Root Stop differs from SubagentStop. |
| [`hooks/src/engine/discovery.rs` L157–219, L935–1006](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/engine/discovery.rs#L157-L219) | Config layers can contribute both TOML and JSON; duplicates warn. Listed/enabled does not mean trusted/runnable. Stop default timeout is 600 seconds, so set a bounded test timeout. |
| [`config/src/hooks_tests.rs` L13–55](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/config/src/hooks_tests.rs#L13-L55) | JSON matcher group contains `hooks`; command fields include `type`, `command`, **`timeout`** (not `timeout_sec`). |
| [`tui/src/slash_command.rs`](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/slash_command.rs), [`chatwidget/slash_dispatch.rs` L537](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/tui/src/chatwidget/slash_dispatch.rs#L537) | Interactive `/hooks` opens lifecycle hook management. Do not invent a `codex hooks list` command. |
| [`exec/src/event_processor_with_human_output.rs` L280–295](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/exec/src/event_processor_with_human_output.rs#L280-L295) | exec handles HookStarted/HookCompleted notifications. A prior no-row run does not establish an exec-wide limitation. |
| [`hooks/src/events/stop.rs` L264–363](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/hooks/src/events/stop.rs#L264-L363) | Exit 0 parses output; exit 2 can block/continue a turn. Our adapter/probe use only 0/1 and `{}`; do not add blocking failure policy. |

Installed `codex --help`, `exec --help` and `debug --help` also checked. `--trust` persists project trust even with `--ephemeral`; **do not use it** or either dangerous bypass flag. Read-only model sandbox does not contain command-hook side effects or other installed hooks. Review existing handlers privately before running a model turn.

## 2. Offline gate (safe without hook installation)

In a reviewed checkout on the Mac, choose supported Python explicitly:

```sh
cd /ABSOLUTE/REVIEWED/CHECKOUT
PY=/opt/homebrew/bin/python3
"$PY" --version                         # require >=3.11
PYTHONPATH=src "$PY" -W error::ResourceWarning -m unittest discover -s tests -p test_autosync.py -v
PYTHONPATH=src "$PY" -W error::ResourceWarning -m unittest discover -s tests -p test_codex_stop_probe.py -v
"$PY" -m compileall -q src tests tools
```

These two suites need standard library only; temporary journal paths resolve the platform temp-directory alias before testing. Keep explicit symlink-refusal coverage. For the full suite use an **already provisioned isolated** Python environment with `mcp==2.3.0`, not the system Python; dependency provisioning is a separate prerequisite if absent:

```sh
PYTHONPATH=src /ABSOLUTE/VENV/bin/python -W error::ResourceWarning -m unittest discover -s tests -v
```

`tools/codex_stop_probe.py` is a synthetic diagnostic wrapper, not a service. `observe` commits a `started` record before reading stdin, then calls the real adapter with a **2-second child timeout**. It records only Stop event name/IDs/boolean, exit code, child elapsed milliseconds, stdout-protocol and stderr-empty booleans. It never stores raw stdin, assistant text, transcript paths or subprocess diagnostics. It uses private SQLite files. Invalid/interrupted attempts may leave only `started`. It cannot diagnose a shell failure occurring before Python starts.

`verify` opens both databases **read-only** and requires one started/finished pair, exit 0, `{}`, empty stderr, child latency <2 seconds, exact captured event IDs, and **exactly one** `awaiting_review` row with precisely the five allowlisted payload fields and recomputed event key. `replay` additionally resubmits only captured metadata to the real adapter and requires the entire queue to remain identical. Neither mode calls a provider. These are assertions with nonzero exit on failure, not example output.

A direct pipe into `observe` tests only the adapter/probe, never native firing. Unit tests do that in fresh temporary directories. Do not manufacture an observation in the native-test directory to make verification pass.

## 3. Operator preflight and exact private backup (approval required)

Run from the **same local Terminal/environment** that will launch Codex; for App/IDE instead inspect that surface's actual server/executable/home. An SSH environment does not prove GUI environment. Do not install an App or extension just to broaden this test.

```sh
CODEX="$HOME/.local/bin/codex"
"$CODEX" --version
"$CODEX" features list                   # hooks must be enabled
printf 'CODEX_HOME=%s\n' "${CODEX_HOME-unset}"
CH=$(cd "${CODEX_HOME:-$HOME/.codex}" && pwd -P)
REPO=$(cd /ABSOLUTE/REVIEWED/CHECKOUT && pwd -P)
PY=/opt/homebrew/bin/python3              # or verified supported isolated runtime
umask 077
RUN=$(mktemp -d "$HOME/mnemosyne-native-test.XXXXXX")
RUN=$(cd "$RUN" && pwd -P)                # avoid macOS path aliases/symlink ancestors
export CH REPO PY RUN
# Refuse symlink config targets; inspect/resolve the actual source before proceeding if refused.
test -f "$CH/hooks.json" && test ! -L "$CH/hooks.json"
test -f "$CH/config.toml" && test ! -L "$CH/config.toml"
cp -p "$CH/hooks.json" "$RUN/hooks.before.json"
cp -p "$CH/config.toml" "$RUN/config.before.toml"
cmp -s "$CH/hooks.json" "$RUN/hooks.before.json"
cmp -s "$CH/config.toml" "$RUN/config.before.toml"
test ! -e "$RUN/outbox" && test ! -e "$RUN/probe"
mkdir -m 700 "$RUN/project"
```

Keep `$RUN` private and outside Git; backups can contain private commands/credentials. Never print or attach them. Inspect existing JSON/TOML/project/managed/plugin hooks and their trust state privately through `/hooks` in the selected runtime. Preserve every preexisting handler and its ordering. Do not trust other hooks as a side effect. Any unexpected external-write handler is a **stop gate**, even with a no-tools prompt. Capture only source category, event, enabled/trust state and handler counts in the report, not raw commands/config.

## 4. Candidate wrapper and one additive registration (approval required)

The following creates a candidate, **not a live registration**. Absolute paths bypass SSH/GUI PATH differences. The heredoc is intended for a local shell, not nested SSH quoting.

```sh
"$PY" - <<'PY'
import os, pathlib, shlex
run, repo = pathlib.Path(os.environ['RUN']), pathlib.Path(os.environ['REPO'])
q = shlex.quote
command = [os.environ['PY'], str(repo/'tools/codex_stop_probe.py'), 'observe',
           '--state', str(run/'probe'), '--outbox', str(run/'outbox'),
           '--profile', 'synthetic-mac']
(run/'stop.sh').write_text('#!/bin/sh\nexport PYTHONPATH=' + q(str(repo/'src')) +
                          '\nunset MNEMOSYNE_SYNC_WORKER\nexec ' +
                          ' '.join(map(q, command)) + '\n')
(run/'stop.sh').chmod(0o700)
PY
/bin/sh -n "$RUN/stop.sh"
"$PY" - <<'PY'
import json, os, pathlib, shlex
run = pathlib.Path(os.environ['RUN'])
doc = json.loads((run/'hooks.before.json').read_text())
groups = doc.setdefault('hooks', {}).setdefault('Stop', [])
assert isinstance(groups, list)
groups.append({'hooks': [{'type': 'command',
                         'command': shlex.quote(str(run/'stop.sh')), 'timeout': 5}]})
(run/'hooks.candidate.json').write_text(json.dumps(doc, indent=2) + '\n')
PY
```

Review the candidate privately; check semantic difference is exactly **one appended group**, all original groups/keys unchanged. No TOML duplicate, matcher, async flag, MCP handler, continuation or alternate event. Do not run the wrapper manually in this fresh native evidence directory. The guard unset is for this isolated root-turn probe only; never use this wrapper for a worker.

Only after approval, and with competing config writers/sessions quiesced, install the reviewed candidate atomically:

```sh
cmp -s "$CH/hooks.json" "$RUN/hooks.before.json" || exit 1
cp -p "$RUN/hooks.candidate.json" "$CH/hooks.mnemosyne-candidate.tmp"
mv "$CH/hooks.mnemosyne-candidate.tmp" "$CH/hooks.json"
cmp -s "$CH/hooks.json" "$RUN/hooks.candidate.json" || exit 1
```

Launch a **fresh selected surface**; use `/hooks`/startup hook review to inspect this exact command source, then explicitly trust only the approved new handler. Do not bypass trust or edit trusted hashes manually. If this requires broader trust than authorized, stop and rollback. Save the resulting config privately for rollback collision detection:

```sh
cp -p "$CH/config.toml" "$RUN/config.after-review.toml"
```

Trust UI may write config: that is a separate explicitly approved change, not implied by file installation. Existing sessions/daemon may retain loaded state; close only the synthetic session and reopen through the same intended surface. Do not restart unrelated services.

## 5. Native acceptance (explicit human interaction)

For **local interactive CLI**, the operator runs:

```sh
"$CODEX" -C "$RUN/project" --sandbox read-only --no-alt-screen
```

Inspect `/hooks` first, including source, enabled/trusted state and timeout. Record the actual runtime/surface/version/home/profile; a shared/remote app-server changes which machine owns the hook and outbox. Do not force `--no-daemon` or `CODEX_HOME` changes to obtain a different result and call it the same surface.

In that session submit exactly one ordinary synthetic turn:

> Reply exactly SYNTHETIC_STOP_CHECK. Do not use tools, read files, access memory, or perform network actions.

No sync request, no hook invocation request, no transcript extraction. Allow at most **60 seconds** for this turn; cancel if it exceeds the operator deadline and mark the test failed/incomplete. Leave the session open after the final answer: closing tests SessionEnd, not Stop. If an existing handler continues/blocks, attribute it separately; do not weaken it. The 5-second native handler timeout and 2-second child deadline bound the candidate, not other handlers/model time.

From a second local Terminal, retain the same `$RUN`/`$REPO` values and inspect only minimized diagnostics:

```sh
sqlite3 -readonly "$RUN/probe/probe.sqlite3" 'SELECT id, detail FROM observations ORDER BY id;'
```

Require one started/finished pair caused by that operator turn. Copy **session/turn IDs from the captured native event**, not from an old outbox. Match session identity to the selected session's native UI/metadata where available; retain only IDs, not messages. If independent native session identification is unavailable, report that limitation rather than claiming independent correlation. The verifier proves row identity against the hook input, not that a hand-crafted invocation originated in Codex.

```sh
SESSION='REPLACE_WITH_CAPTURED_NATIVE_SESSION_ID'
TURN='REPLACE_WITH_CAPTURED_NATIVE_TURN_ID'
PYTHONPATH="$REPO/src" "$PY" "$REPO/tools/codex_stop_probe.py" verify \
  --state "$RUN/probe" --outbox "$RUN/outbox" --profile synthetic-mac \
  --session "$SESSION" --turn "$TURN"
PYTHONPATH="$REPO/src" "$PY" "$REPO/tools/codex_stop_probe.py" replay \
  --state "$RUN/probe" --outbox "$RUN/outbox" --profile synthetic-mac \
  --session "$SESSION" --turn "$TURN"
```

Both must exit 0. Preserve the safe verifier result (event key/IDs/count/child latency) and observed native hook completion status; no transcript/assistant text. Fresh nonexistent outbox before the turn + exactly one row after proves the count delta. Replay must remain one identical row. Child latency excludes wrapper startup/native scheduling; record native completion/duration separately from `/hooks` diagnostics if exposed, otherwise report that metric unavailable. No invented latency bound for the whole turn.

If exec is the **intended** surface, approve/test it separately with the already observed command and a fresh probe/outbox registration. A successful model response alone is not a pass. If exec still does not invoke Stop, record **exec coverage failed, cause unresolved unless demonstrated**, rollback, and require the interactive procedure above with human participation. Do not silently switch surfaces and call exec supported. Source suggests hook handling exists but does not explain the prior runtime result.

For **App or IDE**, require operator interaction in that actual installed surface, identify bundled CLI/app-server version and server-side `CODEX_HOME`, inspect its native hook review/diagnostics, then run the same synthetic turn and independent fresh outbox checks. Do not infer coverage from Terminal tests, an installed editor, or the CLI's `app` command. If there is no usable native trust/diagnostic UI, stop at an explicit unverified surface; no unsupported GUI workaround is provided here.

## 6. Decision tree and rollback

| Observation | Classification / safe next check |
|---|---|
| No probe database | **No confirmed command entry**. `/hooks`: is the command listed in the selected surface? Wrong home/profile/config layer, hooks disabled, disabled/untrusted/changed handler, old loaded session/server, or different/remote runtime. If listed/trusted, inspect native failure status for shell/path/permission/spawn failure. Not enough evidence to blame SQLite. |
| Only `started` | Python entered, not a completed enqueue. Input missing/invalid/oversize, ineligible recursive Stop, adapter timeout, interruption, or command/runtime error. Check native status/timeouts; no raw stdin dump. Wrapper has a fixed failure diagnostic; start-only is intentionally not a detailed root-cause claim. |
| Finished with nonzero exit / failed stdout protocol | Command ran but adapter failed. Validate absolute interpreter/src path using offline tests. Inspect outbox ownership/modes, symlink ancestors, hard links, disk space, lock contention and 10,000-row cap; never chmod broadly/delete a journal to get green. |
| Finished exit 0, no exact matching row | Skip guard/profile/outbox mismatch, wrong IDs, or data changed. This is **failure**, even if `{}` appeared. Check exact command arguments and sanitized event, not just total row count. |
| Row exists but verifier fails | Stale/multiple invocations, mismatched event key/policy/profile/IDs, extra payload fields, wrong state or latency failure. Preserve evidence and stop; do not reset evidence to hide failures. |
| Verify passes but replay changes queue/fails | Idempotency gate failed. No rollout. Preserve stable event key and journal for investigation. |
| All checks pass | Only this exact surface/runtime/config has synthetic metadata-enqueue coverage. No automatic memory delivery, GUI/IDE, restart or sleep/wake claim. |

Read-only path checks (run as the actual hook user; do not print private rows or config):

```sh
id -un
stat -f '%Su %Lp %HT' "$RUN" "$RUN/outbox" "$RUN/outbox/outbox.sqlite3"
ls -ld "$RUN/outbox" "$RUN/outbox/outbox.sqlite3"
df -h "$RUN"
```

Use offline regression tests for corruption/permissions/lock failures; do not inject faults into the native evidence outbox. Never use production memory as a debugging fallback.

Rollback immediately on failure or after the bounded test, preserving exact backups. First close the synthetic session and ensure no probe command is running. Verify no concurrent hook/config edit occurred. Restore **only if both comparisons pass**; otherwise stop for a selective operator merge rather than overwriting someone else's changes:

```sh
cmp -s "$CH/hooks.json" "$RUN/hooks.candidate.json" || exit 1
cmp -s "$CH/config.toml" "$RUN/config.after-review.toml" || exit 1
cp -p "$RUN/hooks.before.json" "$CH/hooks.mnemosyne-restore.tmp"
mv "$CH/hooks.mnemosyne-restore.tmp" "$CH/hooks.json"
cp -p "$RUN/config.before.toml" "$CH/config.mnemosyne-restore.tmp"
mv "$CH/config.mnemosyne-restore.tmp" "$CH/config.toml"
cmp -s "$CH/hooks.json" "$RUN/hooks.before.json" || exit 1
cmp -s "$CH/config.toml" "$RUN/config.before.toml" || exit 1
```

If stopping **before** any trust UI change, compare config with `config.before.toml` instead; do not depend on a nonexistent after-review snapshot. If failed before candidate installation, leave originals untouched. Reopen the selected surface and inspect `/hooks` to verify PoC absence and original handlers/trust retained. If other active layers or trust stores were changed, rollback those only from their separately captured exact backups; this procedure authorizes none. Keep private synthetic evidence/backup for review; do not commit it. No server ledger or production data is ever removed.

## Preparation verification (not native firing)

- Linux Python 3.13.5: **36 tests passed**, with `ResourceWarning` treated as an error; compileall of `src`, `tests`, `tools` passed.
- Mac Homebrew Python 3.14.7: **12 offline adapter/probe tests passed**; compileall passed. Temporary synthetic files were removed and absence verified. No packages, hooks, config or trust were installed/changed.
- The literal candidate-generation, atomic registration and exact-backup restore shell blocks were exercised against **local synthetic config files**. Existing Stop and PostToolUse groups remained identical; wrapper → adapter → verify/replay passed with one row; both original config files restored byte-for-byte. This was not a Mac/native install.
- TDD: the new wrapper contract failed first because the tool was absent, then passed; the non-object safe-error regression failed first on an escaping exception/empty stdout, then passed after explicit object validation.

**Future install gate:** explicit operator approval of the exact local interactive CLI (or separately verified App/IDE), reviewed candidate command and five-second timeout, supported absolute Python, reviewed existing hooks, exact private hooks/config backups, selective trust and collision-safe rollback. Then require fresh native invocation → matching minimized row → exit/latency checks → same-event replay unchanged → verified rollback. This preparation does not open that gate or authorize persistent installation.
