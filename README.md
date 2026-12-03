# Mnemosyne

Mnemosyne is a self-hosted MCP server for sharing scoped memory and persona data between AI clients. This server implementation currently uses Honcho as its backend. The separately packaged `mnemosyne-sync` skill is provider-neutral and can be used with any memory provider that supports search, write, and readback.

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
- `HONCHO_WORKSPACE`: workspace slug; set this to a workspace available to your deployment.
- `HONCHO_OBSERVER`, `HONCHO_OBSERVED`: Honcho peer IDs; set these to the observer and observed peers available to your deployment.
- `MNEMOSYNE_BIND`, `MNEMOSYNE_PORT`: listen address and port; defaults `0.0.0.0` and `19080`.
- `MNEMOSYNE_RESOURCE_URL`: externally advertised MCP resource URL.

The sample client configuration is in [`examples/config.example.json`](examples/config.example.json). Each client entry specifies a `token_sha256`, scopes (`memory`, `memory:write`, `personas`), and allowed persona aliases.

## Security

Use a unique high-entropy token per client and keep token files and deployment configuration out of version control. Grant `memory:write` only when needed. Persona entries are visible to authorized clients; do not place secrets or private information there. The server does not provide TLS: keep it on a trusted private network or put it behind a properly secured TLS proxy. Review the configuration and deployment before use; the project has not received an independent security audit.

## License

MIT. See [LICENSE](LICENSE).
