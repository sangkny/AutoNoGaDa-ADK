# Agent operating instructions — AutoNoGaDa-ADK

## Product identity

- Independent **code API** (`ownership: code-platform`).
- Parent COMPOSITION member; RUNTIME on `shared-libraries` only via parent compose mount.
- Astryx / `@mediiot/design-system`: **NOT_APPLICABLE** (API-only).

## Canonical portfolio reference

- Revision: `PORTFOLIO-ARCH-2026-12-03.2` (completes `…03.1`)
- Parent published SHA: `2570cce5aafe860b4ec399323185b29a21d3ceb3`
- Read locally via parent tree: `projects/docs/PORTFOLIO-ARCHITECTURE.md`, `PROJECT-RELATIONSHIPS.yaml`
- Local summary: `docs/PARENT-PLATFORM-REFERENCE.md` (do not fork the portfolio SSOT)

## XPN-001 — cross-project change notification

When a change is portfolio-visible (breaking API, shared auth/policy assumption, gitlink candidate, new runtime dep proposal):

1. Record a one-paragraph intent in **this** repo’s docs (Architecture / Handover / report).  
2. Ask parent owner to update `PROJECT-RELATIONSHIPS.yaml` status/notes if needed — **do not edit parent or peers**.  
3. Notify consumer ownership contacts (parent-platform for COMPOSITION/gateway). **No auto-merge.**  
4. Leave PROPOSED items PROPOSED until code + approval.

**Forbidden:** automatic submodule pointer updates · peer-repo edits · clinical merges · mandatory Design System/Astryx · inventing runtime deps via docs alone · fabricating execution/validation evidence.

## Implementation guardrails

- Preserve Dashboard contracts (`docs/API-CONTRACT-*.md`); additive fields only.  
- `STRIPE_ENABLED=0` default; test fixtures / skip-signature paths only.  
- Do not publish empty `.github/` stubs (`CI_DEFERRED`).  
- Prefer focused Docker pytest over cloud CI.  
- Continue roadmap in `docs/ROADMAP.md` without waiting on unrelated products.

## Documentation depth — LIGHT vs FULL

When changing this repo, choose a documentation depth and record it in the PR/report.

### LIGHT (default for focused code/docs fixes)

Update only the docs that the change directly touches (usually API contract + brief ledger note). Skip Architecture/Roadmap/Handover unless behavior or roadmap status changes.

### FULL (API contract / portfolio-visible / XPN-001)

Complete **D1–D8** before claiming done:

| ID | Artifact | Required content |
|----|----------|------------------|
| D1 | `docs/ARCHITECTURE.md` | Surface / ownership / additive contract note |
| D2 | `docs/ROADMAP.md` | Status of the change (done / next / non-goal) |
| D3 | `docs/API-CONTRACT-*.md` | Additive fields + compatibility + UNKNOWN rules |
| D4 | `docs/EXPERIMENT_LEDGER.md` | Evidence / NOT_RUN / SHA |
| D5 | `docs/CURSOR_HANDOVER.md` | Checkpoint + verify commands |
| D6 | XPN-001 consumer notice | One-paragraph intent; no peer edits; no auto-merge |
| D7 | Regression evidence | Focused Docker pytest (prefer over cloud CI) |
| D8 | Limitations | Explicit UNKNOWN / NOT_RUN / non-goals |

**Forbidden in both modes:** fabricating execution evidence · peer-repo edits · automatic gitlink updates · logging secrets.


## Local review model policy (E4B)

- Local `google/gemma-4-e4b` review is **not** an acceptance gate: it detects injected bugs poorly (0/8 at actual 32768, 3/12 at actual 8192) and a `PASS` must never release a task (`docs/benchmarks/e4b_ctx32768_qualification.md`).
- Allowed roles: advisory block-only pre-screen (`FAIL`/`UNAVAILABLE` hold; `PASS` no credit) and YAML/Markdown/OpenAPI consistency review (LIMITED_SCOPE). Deterministic local gates are the authority.
- Always verify the ACTUAL `loaded_context_length` from `/api/v0/models` before any benchmark; never present simulated or offline context as measured evidence. Reload only E4B (never peers) and prefer the LM Studio REST API (`lms` CLI is unreliable here).