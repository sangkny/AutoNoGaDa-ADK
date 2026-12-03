# Parent platform reference (AutoNoGaDa-ADK)

Canonical portfolio SSOT lives in parent repo `sangkny/projects` — **do not duplicate**.

| Field | Value |
|-------|-------|
| Architecture revision | `PORTFOLIO-ARCH-2026-12-03.1` |
| Published parent SHA | `297920876882772beb6f08ce8f3e76b28566b489` |
| Narrative | `docs/PORTFOLIO-ARCHITECTURE.md` |
| Registry | `docs/PROJECT-RELATIONSHIPS.yaml` |
| Parent runtime | `docs/PLATFORM-ARCHITECTURE.md` |
| Integration | `docs/CROSS-PROJECT-INTEGRATION.md` |
| Ports | `PORT-ALLOCATION.md` (host collision only; ≠ app deps) |

## Local verification vs registry (2026-12-03)

| Relationship | Registry status | Implementation check | Runtime integration |
|--------------|-----------------|----------------------|---------------------|
| COMPOSITION (parent←ADK) | CONFIRMED | Independent git remote; nested under `projects/AutoNoGaDa-ADK` | Parent gitlink still `e180dd8` while tip ≥ `8300f5b` — **gitlink lag** (owner decision) |
| RUNTIME shared-libraries | CONFIRMED | `PYTHONPATH` mount in compose; `import ontology,saas,auth` OK | Verified in `autonogada-api-dev` |
| Gateway `/api/code` | CONFIRMED (parent infra) | `nginx.conf` rewrite to `autonogada-api:8000` | `GET http://localhost:8090/api/code/health` → 200 |
| Health aggregator | DOCUMENTED parent | `BACKEND_CODE_URL` → ADK `/health` | Depends on compose stack |
| Design System / Astryx | n/a for ADK | Not installed | NOT_APPLICABLE |
| EyeCare / LookScan / SVG-Analyzer | no edge | No imports / compose deps | Confirmed absent |

Published registry checkpoint floor: **`2d92762`**. Local tip may be newer; floor is satisfied.

## Interface contracts (ADK-owned)

| Interface | Doc |
|-----------|-----|
| Ontology stats Dashboard fields | `API-CONTRACT-ONTOLOGY-STATS.md` |
| Ontology evidence list | `API-CONTRACT-ONTOLOGY-EVIDENCE.md` |
| Stripe live billing | gated `STRIPE_ENABLED=0` |

## Dependency versions (local)

| Dep | Constraint | Notes |
|-----|------------|-------|
| shared-libraries | compose mount tip; compat smoke vs `b1b945c` | No mandatory Design System |
| code-sandbox | optional `CODE_SANDBOX_URL` | Fail-closed for TS/Rust |
| PostgreSQL / Redis | parent compose | Shared `mediiot` DB schemas via alembic_autonogada |

## Discrepancies for parent architecture owner

See [`reports/PARENT-OWNER-DISCREPANCY-2026-12-03.md`](reports/PARENT-OWNER-DISCREPANCY-2026-12-03.md).
**No parent gitlink or peer edits performed from this repo.**
