---
name: mnemosyne-sync
description: Use for memory sync and coverage checks.
version: 0.1.0
author: Mnemosyne contributors
license: MIT
platforms: [linux, macos, windows]
metadata:
  hermes:
    tags: [memory, session-sync, provider-integration]
    related_skills: []
---

# Mnemosyne Sync

Use this skill to keep a configured memory provider current across compatible agents. Honcho is the default example, not a requirement. It handles durable knowledge from any substantive session, regardless of agent or domain. It does not mirror transcripts, bypass privacy rules, or claim sync without readback verification.

## When to Use

- Before ending a substantive agent session or handing work to another agent.
- When the user asks whether information is synced, remembered, or already covered.
- Skip greetings, routine tool chatter, empty sessions, and work with no durable result.

## Scope Rules

- Treat the configured memory provider as the source of truth; local notes are pointers or work records, not competing memory stores.
- Follow the provider's workspace, tenant, person, project, and shared-scope boundaries. Keep private information in its authorized scope and never disclose one person's data to another.
- Record only durable facts relevant to the agent's domain, such as decisions, outcomes, verification evidence, and unresolved work.
- Never write credentials, tokens, private keys, raw secrets, or unnecessary sensitive details to memory.
- Prefer one concise, self-contained conclusion per coherent subject; retain provenance such as agent, project/person scope, and date when supported.

## Procedure

1. Extract durable facts: lasting decisions, preferences, commitments, meaningful outcomes, and open follow-ups. Separate observed facts from inference; omit unsupported claims.
2. Choose scope: select the correct provider, tenant/workspace, and person/project/shared scope. Establish identity and authorization before recording scoped personal information. If identity or privacy scope is uncertain, do not write; report the uncertainty.
3. Check coverage: search the configured provider for the same subject, session, or decision. If already present and accurate, report `already covered`; do not duplicate it. If stale or contradicted, record a concise correction with provenance rather than silently overwriting history.
4. Write using this client’s authenticated provider integration. Include only needed context and evidence. Do not substitute an unrelated provider or local file.
5. Verify by reading or searching the same provider again. Confirm the record is retrievable in the intended scope. Capture its record ID when available.
6. Report one status: `synced`, `already covered`, `updated`, or `not synced`. Include scope, concise subject, record/session ID when available, and unresolved issues. If write or readback failed, say `not synced`; never imply success.

## Answering Coverage Questions

When asked whether something is already covered, search the configured memory provider for that subject and cite record IDs or dates when available. When asked whether everything is synced, define the time range and participating agents; check each agent's completion receipt or session record. Say `unknown` for agents/sessions without a verified receipt. One successful write or healthy provider connection does not prove global completeness.

## End-of-Session Automation

Each participating agent should invoke this skill at the end of every substantive session, before its final handoff. Prefer an agent-native completion hook when it can run the same check-and-verify procedure. Otherwise place a short persistent instruction in that agent's own instructions to invoke `mnemosyne-sync` before ending substantive work. Do not create transcript-ingestion cron or bulk-copy conversations by default; that duplicates ephemeral/private material and bypasses identity checks.

## Completion Criterion

A run is complete only when `synced` or `updated` has a successful provider write and readback, `already covered` has a retrieved matching record, or `not synced` is reported with the failure.
