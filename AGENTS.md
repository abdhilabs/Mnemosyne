# Mnemosyne Agent Instructions

## Project

Mnemosyne is a Python MCP server that exposes scoped Honcho memory and allowlisted persona data to authenticated clients. Keep the implementation small and preserve existing behavior unless a change is requested.

## Before changing code

- Read the relevant source, tests, and README first.
- Do not copy deployment-specific endpoints, identities, tokens, digests, private persona content, or infrastructure configuration from the original private deployment into this repository.
- Keep secrets, live configs, and generated artifacts out of Git. Use the example config with synthetic values for tests.

## Implementation

- Prefer Python standard library and the smallest effective change.
- Validate config and untrusted input at boundaries; do not weaken authentication, scope checks, or Honcho memory-pair filtering.
- Do not add dependencies unless the existing MCP SDK cannot provide the required behavior.
- Keep documentation and code comments in English.

## Verification

Run the focused tests after changes:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

For packaging changes, build a wheel with `python3 -m pip wheel --no-deps --no-build-isolation . -w /tmp/mnemosyne-dist` when the installed build backend supports it.

## Git

Use Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`). Inspect `git diff` and `git status` before committing. Never force-push unless explicitly requested by the user.
