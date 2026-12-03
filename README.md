# Mnemosyne

Mnemosyne is a self-hosted MCP server for sharing scoped memory and persona data between AI clients. Memory access uses a provider strategy; **Honcho is the only implemented provider in the current release**. The separately packaged `mnemosyne-sync` skill is provider-neutral, but that does not make this MCP server compatible with other providers yet.

## Features

- Search and read memory records; optionally write records through the selected provider strategy.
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

Create a protected `secrets/token` file containing the token matching your configured digest. Replace these example Honcho settings with your deployment values. Run from the repository root:

```sh
export MNEMOSYNE_CONFIG="$PWD/config.json"
export MNEMOSYNE_TOKEN_FILE="$PWD/secrets/token"
export HONCHO_BASE_URL="http://localhost:8000"
export HONCHO_WORKSPACE="example-workspace"
export HONCHO_OBSERVER="example-agent"
export HONCHO_OBSERVED="example-person"
PYTHONPATH=src python -m mnemosyne.server
```

## Configuration

- `MNEMOSYNE_CONFIG`: client/persona JSON file; default `/etc/mnemosyne/config.json`.
- `MNEMOSYNE_TOKEN_FILE`: protected file containing this server instance's bearer token. Prefer this over `MNEMOSYNE_TOKEN`.
- `MNEMOSYNE_TOKEN`: direct token value; avoid where process environments are visible.
- `MEMORY_PROVIDER`: selects the memory adapter; currently only `honcho` is implemented (default `honcho`). Unsupported values fail initialization.
- `HONCHO_BASE_URL`: Honcho API base URL; required when `MEMORY_PROVIDER=honcho`.
- `HONCHO_WORKSPACE`: Honcho workspace slug; required when `MEMORY_PROVIDER=honcho`.
- `HONCHO_OBSERVER`, `HONCHO_OBSERVED`: Honcho peer IDs; required when `MEMORY_PROVIDER=honcho`.
- `MNEMOSYNE_BIND`, `MNEMOSYNE_PORT`: listen address and port; defaults `0.0.0.0` and `19080`.
- `MNEMOSYNE_RESOURCE_URL`: externally advertised MCP resource URL.

The sample client configuration is in [`examples/config.example.json`](examples/config.example.json). Each client entry specifies a `token_sha256`, scopes (`memory`, `memory:write`, `personas`), and allowed persona aliases.

## Memory Provider Strategy

The server depends on the `MemoryStore` contract (`search`, `read`, `conclude`) rather than a concrete backend. `create_memory_store` selects an implemented adapter from `MEMORY_PROVIDER`. This release registers only `honcho`; other providers are unsupported until an adapter implements the contract and has provider-specific tests.

## Security

Use a unique high-entropy token per client and keep token files and deployment configuration out of version control. Grant `memory:write` only when needed. Persona entries are visible to authorized clients; do not place secrets or private information there. The server does not provide TLS: keep it on a trusted private network or put it behind a properly secured TLS proxy. Review the configuration and deployment before use; the project has not received an independent security audit.

## License

MIT. See [LICENSE](LICENSE).

## Container configuration

The image runs as UID/GID `10001:10001`. Mount configuration and token files read-only, for example `--mount type=bind,src=/absolute/config.json,dst=/etc/mnemosyne/config.json,readonly` and `--mount type=bind,src=/absolute/token,dst=/run/secrets/mnemosyne-token,readonly`. Set `MNEMOSYNE_TOKEN_FILE=/run/secrets/mnemosyne-token` and the required `HONCHO_*` settings. Ensure UID 10001 can read both files (and traverse parent directories), without making the token world-readable.
