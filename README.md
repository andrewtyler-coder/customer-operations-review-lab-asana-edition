# Customer Operations Review Lab: Asana Edition

**A synthetic, offline customer-success operations cycle modeled on Asana concepts: an AI Teammate that drafts account updates, an exception queue that escalates to humans, approval-gated changes, and end-of-day handoff narratives.** This is a new portfolio starter, not an export of an employer's system, not an Asana integration, and not affiliated with or endorsed by Asana. No real customer data, company source code, credentials, workspace exports or Git history are included.

## Why I built this

As a Client Success Manager at Klauser Capital, I managed 30+ client accounts at once and built the AI workflows my CSM team used daily for post-call admin, client messaging and daily reporting. I kept expanding them because the team kept using them. The hard problem was never getting an AI to draft something. It was deciding where a human stays in the loop: which evidence is enough to act on, what gets escalated instead of guessed, and how every change leaves a review trail a manager can audit.

This lab is where I work through those decisions in public, on Asana-shaped records, with synthetic data. The workflows behind it were real and ran daily on my team; everything in this repository is a from-scratch prototype with no employer data in it.

## One post-call cycle, no code required

Say a CSM finishes a client call. Here is that afternoon in this lab's synthetic form:

1. **A post-call commitment becomes a draft, not a change.** The teammate reads the human-labeled call note ("Maria will send the revised rollout plan by Friday") and drafts a task with an owner and a due date. Nothing posts. A person approves the exact draft first, and the approval is bound to that exact payload.
2. **Conflicting evidence goes to review, not to a best guess.** When two notes about one account's health disagree, the account lands in the exception queue with both records attached. The teammate never picks a winner, and it never treats a missing value as good news.
3. **An open item carries into the handoff.** Anything still unresolved at the end of the day (a pending approval, a promised follow-up, a missing item) appears in the handoff narrative with its owner and due date, and it stays on tomorrow's list until someone verifies it is done.

That is the operating idea: drafts where drafting is safe, escalation where judgment is needed, and nothing dropped silently.

## Run it

Requires Python 3.10+; standard library only. From this directory:

```sh
python3 workflow.py
python3 demo_operations.py
python3 demo_system.py
python3 demo_followthrough.py
python3 demo_mcp_spike.py --selftest
python3 -m unittest discover -s tests -v
```

The commands print proposed changes, exception queues and review material. They do **not** apply changes or connect to anything. The tests exercise in-memory mock apply operations, never a live workspace.

Expected demonstration: one proposed custom-field update, one account with no evidence, and one account with conflicting evidence. A repeated imported evidence record does not create a second proposal.

## What it demonstrates

- Portfolio health rollup across a book of accounts, where blank health stays unknown instead of being assumed healthy, and accounts without a recent verified review are surfaced as unreviewed.
- Renewal-risk signal triage (utilization, retention score, qualitative changes, support engagement) that flags accounts for human review and escalates missing or contradictory signal data instead of inferring it.
- Workflow-to-capability mapping: a described manual workflow is proposed as an AI Studio rule, an AI Teammate, an MCP integration or manual work, always as a candidate a human validates.
- AI adoption tracking against 30/60/90-day benchmarks, where missing usage data escalates rather than marking an account behind.
- Exact account/field/period evidence matching, deliberately conservative rather than fuzzy.
- Repeated identical evidence deduplication by stable record identity.
- Missing evidence stays blank, not interpreted as proof that an account is fine.
- Ambiguous evidence and existing-value conflicts held in a human-owned exception queue.
- Approval tied to the exact proposal payload, stale-value checks before mock application, idempotent mock application and a local audit record.
- Follow-up cadence tracking that counts only verified outreach, counts identical copies of one verified touch as a single attempt, distinguishes a first trigger from repeat follow-up, shows the exact step still owed, escalates an exhausted ladder to a human and stops on a verified response; status changes are proposals for human approval, never automatic.
- Coverage-accounted daily briefs where every account gets an action or an explicitly named gap, and incomplete reads can never be summarized as "nothing new."
- An approval-bound action protocol: one exact payload approved once, applied once, read back after saving, and any uncertain outcome reconciled by a human before any retry.
- Evidence resolution by exact ID from a primary source with a documented, labeled fallback, where an internal reference never substitutes for a required shareable link and incomplete reads forbid calling anything the latest record.
- An open-loop carryover queue that keeps pending approvals, promised follow-ups and missing items visible with owner and due date until verified completion.
- Dated, day-scoped check-ins: yesterday's attested completion never counts as today's, while open items carry forward until verified done.
- Submit-once closeout verification: the saved record is checked before a closeout counts, and resubmission on doubt is blocked as a duplicate risk.
- End-of-day handoff narratives (comment and status-update drafts) that are recomputed from current drafts and never auto-posted.
- A read-only spike adapter for Asana's hosted MCP server (OAuth + PKCE, structural refusal of every write tool) that maps real tasks and custom fields into the local record contract - see [the spike record](docs/ASANA_MCP_SPIKE.md). The spike proves the integration path only; the core cycle still runs entirely offline.

## Credentials

I hold the Asana Foundations Skill Badge and the AI Studio Foundations Skill Badge. They back the platform vocabulary in this lab; the design decisions come from running a book of business, not from the badge courses.

## How I'd measure adoption in a pilot

These are proposed measures, not results. If a team piloted this workflow, I would track three things at 30, 60 and 90 days:

- **Repeat usage.** Are CSMs still running the daily cycle without being asked, or did usage fade after the first week?
- **Rework.** How often does a human edit or reject a draft before it ships? That rate should fall as the evidence rules and prompts improve.
- **Exception follow-up rate.** How quickly does a flagged exception get a human decision, and does anything ever close without one?

No controlled measurement of this kind ran at Klauser; these are the measures I would propose for a pilot, stated as proposals.

## What is real and what is synthetic

- The workflows behind this design were real: my CSM team at Klauser Capital used them daily. No Klauser data, exports, code, customer records or identifiers are in this repository.
- Everything runnable in this repository is synthetic and offline: invented accounts, invented evidence, mock approvals, nothing sent anywhere.
- The Asana MCP spike was a documented, read-only trial against my own trial Asana workspace. It read tasks and custom fields, changed nothing, and its limits are recorded in [docs/ASANA_MCP_SPIKE.md](docs/ASANA_MCP_SPIKE.md).

## Portfolio positioning

Present this as an **AI-assisted CS operations workflow prototype** demonstrating process design, exception handling, human-in-the-loop controls and review boundaries on Asana concepts. Describe your own contribution accurately. This starter was AI-generated; it is not evidence of independently authored production software, measured time savings, customer impact, enterprise deployment, or any relationship with Asana. Add independently verified experience separately, only if you have permission to disclose it.

Suggested truthful headline: "Customer operations workflow design on Asana concepts: AI-teammate proposals, exception queues and approval-gated updates."

See [case study](docs/CASE_STUDY.md), [architecture and limitations](docs/ARCHITECTURE.md), [agent onboarding](docs/AGENT_GUIDE.md), [acceptance checklist](docs/ACCEPTANCE.md) and [publication checklist](docs/PUBLISHING.md).

## Current boundaries

The core cycle has no Asana API, MCP server, OAuth, webhooks, LLM calls, persistent storage, concurrency support or real notifications. A separate, strictly read-only MCP spike adapter (`asana_mcp.py`, see [docs/ASANA_MCP_SPIKE.md](docs/ASANA_MCP_SPIKE.md)) proved the connection path against Asana's hosted MCP server on 2026-12-02; it has no write path, no durable token storage and no pagination handling, and it is not part of the offline cycle. The approval method is a test interface, **not** secure human authentication. Audit records are in memory and not tamper-resistant. The capability mapping is a rules-of-thumb proposal, not a purchasing or architecture recommendation. No production-readiness or legal clearance is claimed. No open-source license has been selected; decide ownership and licensing before public distribution.

## Cold start and expansion

Read [AGENTS.md](AGENTS.md) for a new assistant's operating boundaries, [portability](docs/PORTABILITY.md) for adaptation requirements, [data contracts](docs/CONTRACTS.md) for the local fixture shape, and [workflow roadmap](docs/WORKFLOW_ROADMAP.md) for an explicit working-versus-planned capability map. A real deployment would reach Asana through its MCP server or REST API behind organization-approved authentication, authorization and audit controls; none of that exists here.

## Full local cycle and operating guides

`system.CSWorkspaceCycle` coordinates supplied intake coverage and task coverage, account review preparation, explicit caller-attested mock check-ins, post-engagement proposals, current-draft review and end-of-day handoff. It preserves unresolved decisions across days while daily completions reset with each new day, and it exposes incomplete coverage. This is an executable **offline system demonstration**, not a live Asana integration or automated customer communication.

- [Operating playbook](docs/OPERATING_PLAYBOOK.md): book-of-business configuration, start-of-day, account review preparation, post-engagement work, field updates and EOD/EOW.
- [Agent task templates](docs/AGENT_TEMPLATES.md): cold-start and workflow-specific instructions.
- [Capability map](docs/WORKFLOW_ROADMAP.md): implemented components versus required production work.
- [Source safety](docs/SOURCE_SAFETY.md): untrusted evidence, privacy and adapter boundaries.
- [Org workflow map](docs/ORG_WORKFLOWS.md): how Asana's publicly described CS functions (Portfolio CSMs, At-Risk Renewals, AI Adoption, Support, Education) map to this prototype's components.
- [Demo captures](docs/demo-captures/): real terminal output from the demo entry points, captured November 16, 2026. The system-cycle capture was regenerated on December 2, 2026 after check-ins became day-scoped, and the MCP self-test capture was added the same day.

Meeting statements are human-labeled inputs, not AI transcript extraction. Mock check-ins require an evidence ID but are not independently verified. The offline demonstrations read and update no real Asana records; the separate spike read my own synthetic trial workspace, read-only, as documented in the spike record.
