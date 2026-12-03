# AutoNoGaDa-ADK Roadmap

## Completed (published on `main`)

| Phase | Scope | Notes |
|-------|-------|--------|
| Phase 1 | Core PIPELINE + SOFTWARE ontology + Git snippets | `v1.0.0` tag lineage |
| Phase 2 Month 1 | SVG, monitoring, polyglot | W1–W3 |
| Phase 2 W5–W11 | Knowledge, cost, JWT/ontology audit | |
| Phase 2 M3 | Chunking + Prometheus metrics | |
| Biz Track B-0–B-7 | SaaS billing + Stripe Checkout/Portal/Webhook | R3 aligned |

## 2026-12-03 checkpoint

- Restore missing SOFTWARE ontology dashboard (`/api/v1/ontology/stats`) that `api/__init__.py` already mounted
- Expose build version / commit SHA / timestamp on `/health`
- Record Astryx applicability = **N/A** (API-only product; no web UI surface)

## Next approved product work (ordered)

1. **Ontology stats hardening** — optional execution-table slice (`adk_code_executions`) when embedding writes are reliable in env
2. **Stripe B-8 / ops** — webhook idempotency + admin reconciliation smoke (local only; Stripe live keys remain gated)
3. **CI workflow** — non-empty GitHub Actions only when secrets + local gate policy ready (`CI_DEFERRED` until then)
4. **Greenfield ops UI (optional)** — if a future SPA is approved, evaluate Astryx / `@mediiot/design-system` as optional packages without forcing migration of JSON monitor APIs

## Explicit non-goals

- Mandatory Meta Astryx adoption on this API service
- Peer repository cloning for design tokens
- Equating GitHub push with production release approval
