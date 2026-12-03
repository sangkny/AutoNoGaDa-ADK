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
| Reliability 2026-12-03 | Execution stats slice + sandbox/git boundaries + B-8 tests | this checkpoint |

## Next approved product work (ordered)

1. **Evidence packaging** — persist pipeline quality_report summaries into a queryable audit view (no fabricated metrics)
2. **CI workflow** — non-empty GitHub Actions only when secrets + local gate policy ready (`CI_DEFERRED` until then)
3. **Greenfield ops UI (optional)** — if a future SPA is approved, evaluate Astryx / `@mediiot/design-system` as optional packages without forcing migration of JSON monitor APIs

## Explicit non-goals

- Mandatory Meta Astryx adoption on this API service
- Peer repository cloning for design tokens
- Equating GitHub push with production release approval
- Live Stripe charges (`STRIPE_ENABLED=0` remains default)
