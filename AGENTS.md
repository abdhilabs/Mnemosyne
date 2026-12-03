# Mnemosyne Agent Instructions

## Project

Mnemosyne is a Python MCP server that exposes scoped memory and allowlisted persona data to authenticated clients. Memory providers use a strategy contract; Honcho is currently the only implemented adapter. Keep the implementation small and preserve existing behavior unless a change is requested.

## Before changing code

- Read the relevant source, tests, and README first.
- Do not copy deployment-specific endpoints, identities, tokens, digests, private persona content, or infrastructure configuration from the original private deployment into this repository.
- Keep secrets, live configs, and generated artifacts out of Git. Use the example config with synthetic values for tests.

## Implementation

- Prefer Python standard library and the smallest effective change.
- Validate config and untrusted input at boundaries; do not weaken authentication, scope checks, or Honcho memory-pair filtering.
- Do not add dependencies unless the existing MCP SDK cannot provide the required behavior.
- Keep documentation and code comments in English.

## Memory Provider Integration

At the end of every substantive session, agents may invoke `mnemosyne-sync` before the final handoff. The configured memory provider is the source of truth; Honcho is one supported example, not a requirement. Check for existing coverage, write only durable domain-relevant facts to the authorized scope, read the entry back, and report `synced`, `already covered`, `updated`, or `not synced`. Never claim sync without readback.

Agents must respect provider tenancy, workspace, project, person, and shared-memory boundaries. Do not expose one person's private data to another or into a public project repository. If an agent lacks the required provider integration or cannot determine authorized scope, report `not synced` and why. Never store credentials, secrets, or unnecessary sensitive content.

This repository provides a reusable skill and integration patterns; it does not assume a particular user, organization, agent product, or memory backend.

## Verification

Run the focused tests after changes:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

For packaging changes, build a wheel with `python3 -m pip wheel --no-deps --no-build-isolation . -w /tmp/mnemosyne-dist` when the installed build backend supports it.

## Git

Use Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`). Inspect `git diff` and `git status` before committing. Never force-push unless explicitly requested by the user.
