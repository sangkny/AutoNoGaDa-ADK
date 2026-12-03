# Release record — Checkpoint 2026-12-03

| Field | Value |
|-------|-------|
| Project | AutoNoGaDa-ADK |
| Type | Development checkpoint (not production release approval) |
| Branch | `main` |
| Base SHA | `e180dd884f0f71b82e6ad05c25ae3d6293b2ae3e` |
| Changes | Ontology dashboard restore; health build meta; architecture/roadmap/Astryx docs; Stripe B-8 idempotency |
| Verification | Focused Docker pytest (`test_ontology_dashboard`, `test_stripe_b8`, `test_stripe_r2`) + `/health` + `/api/v1/ontology/stats` |
| CI | Deferred (empty workflow stubs not published) |
| Book / patent | No patent or book artifacts changed |

## Publication eligibility

| Path | Eligible | Reason |
|------|----------|--------|
| `api/ontology_dashboard.py` | Yes | Restores broken import; SOFTWARE stats |
| `services/ontology_stats_service.py` | Yes | Aggregates public task/review data |
| `schemas/ontology_dashboard.py` | Yes | Response models |
| `services/build_meta.py` | Yes | Version/SHA/timestamp helper |
| `api/health.py` | Yes | Expose build meta |
| `tests/test_ontology_dashboard.py` | Yes | Local verification |
| `docs/*` | Yes | Architecture / roadmap / Astryx / handover / release |
| `alembic/.../adk009_*` + stripe B-8 files | Yes | Webhook ledger + admin reconcile |
| `.github/**` (empty stubs) | **No** | Zero-byte CI; keep untracked until real workflows exist |
