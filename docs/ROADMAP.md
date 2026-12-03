# AutoNoGaDa-ADK Roadmap

## Completed (published on `main`)

| Phase | Scope | Notes |
|-------|-------|--------|
| Phase 1 | Core PIPELINE + SOFTWARE ontology + Git snippets | `v1.0.0` tag lineage |
| Phase 2 Month 1 | SVG, monitoring, polyglot | W1–W3 |
| Phase 2 W5–W11 | Knowledge, cost, JWT/ontology audit | |
| Phase 2 M3 | Chunking + Prometheus metrics | |
| Biz Track B-0–B-7 | SaaS billing + Stripe Checkout/Portal/Webhook | R3 aligned |
| Checkpoint 2026-12-03 | Ontology dashboard restore + health build meta + B-8 | `2d92762` |
| Reliability 2026-12-03 | Execution stats slice + sandbox/git boundaries + B-8 tests | |
| Portfolio align 2026-12-03 | `PORTFOLIO-ARCH-2026-12-03.1` local docs + XPN-001 AGENTS | |
| Evidence packaging | `GET /api/v1/ontology/evidence` DB-backed list | |
| Evidence enrichment | latest `TaskReview` on `code_task` evidence items | this checkpoint |

## Next approved product work (ordered)

1. **CI workflow** — non-empty GitHub Actions only when secrets + local gate policy ready (`CI_DEFERRED` until then)
2. **Greenfield ops UI (optional)** — if approved, evaluate Astryx / Design System as optional packages only
3. **Parent gitlink** — owner-only after smoke (≥ `2d92762`); ADK agents never auto-update

## Explicit non-goals

- Mandatory Meta Astryx adoption on this API service
- Peer repository cloning for design tokens
- Equating GitHub push with production release approval
- Live Stripe charges (`STRIPE_ENABLED=0` remains default)
- Automatic parent gitlink updates
