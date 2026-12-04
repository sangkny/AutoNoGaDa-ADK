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
