# Mnemosyne

Mnemosyne is a self-hosted MCP server for sharing scoped memory and persona data between AI clients. It uses Honcho as the memory backend.

## Features

- Search and read Honcho conclusions; optionally write conclusions.
- Read explicitly allowlisted persona entries.
- Authenticate clients independently with bearer tokens and per-client scopes.
- Serve MCP over Streamable HTTP.

## Requirements

- Python 3.11+
- Honcho with the v3 conclusions API

## Run

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp examples/config.example.json config.json
```

Edit `config.json` for your clients, token SHA-256 digests, scopes, and persona allowlists. Set the `HONCHO_*` and `MNEMOSYNE_*` environment variables for your deployment, including a protected token file via `MNEMOSYNE_TOKEN_FILE`. See [Configuration](#configuration).

Run from the repository root:

```sh
PYTHONPATH=src python -m mnemosyne.server
```

## Configuration

- `MNEMOSYNE_CONFIG`: client/persona JSON file; default `/etc/mnemosyne/config.json`.
- `MNEMOSYNE_TOKEN_FILE`: protected file containing this server instance's bearer token. Prefer this over `MNEMOSYNE_TOKEN`.
- `MNEMOSYNE_TOKEN`: direct token value; avoid where process environments are visible.
- `HONCHO_BASE_URL`: Honcho API base URL; default `http://honcho-api-1:8000`.
- `HONCHO_WORKSPACE`: workspace slug; default `abdhilabs-homelab`.
- `HONCHO_OBSERVER`, `HONCHO_OBSERVED`: Honcho peer IDs; defaults `zann` and `abdhi`.
- `MNEMOSYNE_BIND`, `MNEMOSYNE_PORT`: listen address and port; defaults `0.0.0.0` and `19080`.
- `MNEMOSYNE_RESOURCE_URL`: externally advertised MCP resource URL.

The sample client configuration is in [`examples/config.example.json`](examples/config.example.json). Each client entry specifies a `token_sha256`, scopes (`memory`, `memory:write`, `personas`), and allowed persona aliases.

## Security

Use a unique high-entropy token per client and keep token files and deployment configuration out of version control. Grant `memory:write` only when needed. Persona entries are visible to authorized clients; do not place secrets or private information there. The server does not provide TLS: keep it on a trusted private network or put it behind a properly secured TLS proxy. Review the configuration and deployment before use; the project has not received an independent security audit.

## Metadata-only Codex Stop queue PoC (not deployed)

The experimental branch `feat/mnemosyne-codex-autosync-poc` contains an offline Stop adapter and a separate, optional server receipt tool. The historical branch and filenames retain “autosync”; this is not full auto-sync.

- The adapter durably queues session/turn metadata as `awaiting_review`. It does not read transcripts, extract facts, call a model or provider, or deliver memories.
- The optional `memory_sync` tool accepts already approved content under authenticated server routing. It is not connected to the adapter and does not drain or acknowledge the queue. Legacy `memory_conclude` is not made idempotent.
- Native hook firing remains unverified. An earlier `codex exec` attempt produced no row; the cause is unresolved. GUI/IDE, restart, and sleep/wake coverage are not certified. The full Mac offline gate, including literal shell-stage tests, still needs an operator run.

Start with the [PoC checkout, offline tests, queue inspection, and limits](docs/mac-mini-autosync-poc.md). Use the authoritative [Codex Stop validation and no-row diagnosis runbook](docs/codex-stop-validation.md) for the tested shell stages, native acceptance, and exact-backup rollback. The [TDD verification record](docs/autosync-tdd.md) records implementation checks, not native coverage.

Use Python 3.11 or later; Mac system Python 3.9 is unsupported. Offline adapter/probe/runbook tests need only the standard library. The full suite needs an isolated environment already provisioned with `mcp==2.3.0`; provider tests use synthetic loopback HTTP, not production memory.

Checking out or testing this branch is neither a merge into `main` nor a deployment. The reviewed PoC predates the independent provider-strategy/hardening and reusable-skill changes on `main`; those changes are not included here. Do not combine configuration assumptions across branches. No hook, worker, or service is installed by these tests. Native hook installation, config/trust changes, model turns, and optional server writes each require separate explicit approval.

## License

MIT. See [LICENSE](LICENSE).
