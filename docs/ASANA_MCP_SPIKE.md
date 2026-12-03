# Spike: Asana MCP adapter for the review queue

Status: **spiked, read-only proof completed 2026-12-02.** This document is the
verification record for the adapter acceptance checklist in
[PORTABILITY.md](PORTABILITY.md). The spike proves the integration path only;
nothing here is a production connector.

## What was built

- `asana_mcp.py` - a standard-library-only client for Asana's hosted MCP
  server (`https://mcp.asana.com/v2/mcp`, Streamable HTTP transport):
  OAuth authorization-url construction with PKCE, code exchange, refresh,
  `initialize` / `tools/list` / `tools/call`, and SSE response parsing.
  Write tools are refused structurally: `call_tool` raises for any tool not
  on an explicit read allowlist before any HTTP request is made.
- `demo_mcp_spike.py` - runnable spike harness. `--selftest` runs against an
  in-memory MCP double (no credentials, no network); with
  `ASANA_MCP_ACCESS_TOKEN` set it runs the live read-only proof and prints
  counts and structural facts only, never workspace content.
- `tests/test_asana_mcp.py` - 19 offline tests covering PKCE, the OAuth
  request shapes, protocol framing, SSE parsing, the read-only guard
  (including that a blocked call sends no HTTP), the data-envelope handling
  and the task-to-record mapping. No test touches the network.

## Authentication approach (as implemented and proven)

Asana's V2 MCP server requires OAuth with a **pre-registered MCP app**;
dynamic client registration is not supported, and personal access tokens do
not work with the MCP server (they are REST-only by design - MCP-app tokens
are likewise MCP-only, which limits blast radius).

1. Created an "Asana MCP" app in the developer console
   (`app.asana.com/0/my-apps`). The client ID is public; the client secret
   stays in the developer console and is never committed here.
2. Distribution restricted to one specific test workspace. Redirect URL
   registered exactly as used by the client.
3. Authorization: standard Asana code flow plus `resource=https://mcp.asana.com/v2`
   and PKCE (S256). Consent screen shows the app's requested permissions;
   MCP apps are not scope-granular, so the granted token can call write
   tools - which is exactly why the read-only guard lives in the client.
4. Tokens: bearer, `expires_in` 3600 seconds, with a refresh token. Token
   storage for the spike was a local 0600-permission file outside the repo;
   a real deployment needs a secrets manager and per-user tokens.

Useful endpoints: protected-resource metadata at
`https://mcp.asana.com/v2/.well-known/oauth-protected-resource`,
authorization-server metadata at
`https://app.asana.com/.well-known/oauth-authorization-server`.

## Live read-only proof (2026-12-02, trial workspace)

Against a fresh Asana trial workspace seeded only with Asana's own
"Active accounts tracker" template content:

- Session opened: protocol `2025-06-18`; server exposed **52 tools**. All 9
  allowlisted read tools were present (`search_objects`, `search_tasks`,
  `get_task`, `get_tasks`, `get_my_tasks`, `get_task_stories`,
  `get_notifications`, `get_project`, `get_projects`). The remaining 43
  tools - every write tool plus read tools not yet reviewed - stayed
  blocked by default.
- `create_task` was attempted once deliberately: `WriteToolBlocked` was
  raised **before any HTTP request**, confirming the guard.
- `get_my_tasks` returned the caller's open tasks (2).
- `get_tasks` on the template project returned 8 tasks.
- `get_task` on one task returned its 3 custom fields (Health score,
  Renewal status, Primary contact, all template sample values) and the task
  mapped cleanly into the local `account_tasks` contract via
  `task_to_account_record`, ready for `TeammateReviewQueue`.
- No writes were made through MCP at any point. The only account changes
  happened in the web UI: creating the trial account, the OAuth app, and
  its settings.

Schema notes a production adapter must keep handling: tool payloads wrap
objects in a `data` envelope (`unwrap_data` handles the single-object
case); `get_tasks` filters by `project`, not `project_id`; tool schemas
change over time, so `tools/list` at session start is the source of truth.

## Adapter acceptance checklist (PORTABILITY.md) - spike answers

- **Read-only vs mutating operations:** this adapter is read-only by
  construction (allowlist refusal before HTTP). Every write tool is
  unreachable through it.
- **Accessible fields/projects/workspaces:** whatever the consenting user's
  token can see, in the one workspace the app's distribution allows. No
  narrower enforcement exists - flagged as a production gap.
- **Approval and action scope authentication:** OAuth consent by the real
  user, PKCE-bound code exchange, workspace-restricted app distribution.
  Approval of individual *actions* is out of scope for a read-only spike.
- **Source links for proposals:** `task_to_account_record` preserves the
  task `gid`, and `get_task` returns `permalink_url`; evidence traceability
  is preserved.
- **Partial reads:** the demo harness prints counts and stops explicitly
  when a listing is empty; no completeness claims are made from partial
  reads. Pagination was not exercised (small workspace) - open item.
- **Retries across restarts:** not implemented; tokens expire in one hour
  and the refresh flow is implemented but a durable token store is not.
  Open item.
- **Existing/changed/stale values:** unchanged from the core prototype -
  the review queue's stale-value and approval-hash gates apply after
  mapping, not inside the adapter.
- **Uncertain responses:** JSON-RPC errors and non-200 HTTP raise `McpError`;
  nothing is retried silently.
- **Logs/redaction:** the demo prints counts and structural facts only; no
  workspace content is logged. The live run's output was not committed.
- **Environments tested:** Python 3.10 stdlib client, live against
  `mcp.asana.com/v2/mcp` on 2026-12-02; no other MCP client or provider
  tested.

## What this spike does not claim

No write path exists or was tested. No production auth storage, pagination,
rate-limit handling, or multi-user consent. Asana's tool set evolves; the
allowlist must be re-reviewed against `tools/list` before any real use.
This repository remains not affiliated with or endorsed by Asana.
