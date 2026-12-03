# AutoNoGaDa-ADK Architecture

Independent FastAPI service exposing `shared-libraries` Orchestrator (`PIPELINE`) and
`OntologyValidator(SOFTWARE)`. No mandatory peer-product UI or design-system coupling.

## Runtime shape

| Layer | Responsibility |
|-------|----------------|
| `main.py` | FastAPI app, observability install, Redis platform events |
| `api/*` | Auth, tasks, pipeline, SVG, architecture, billing/Stripe, monitor, ontology stats |
| `services/*` | Pipeline runner, Git, knowledge/cost, quota, ontology stats, build meta |
| `models/*` | `software_*`, ADK KB, SVG, billing/Stripe sidecar ORM |
| `alembic` | Schema via `alembic_version_autonogada` |

Host port **8002** → container **8000** (`projects/docker-compose.dev.yml`).

## API surfaces (product)

- Pipeline generate / review / fix with SOFTWARE ontology gates
- Monitor + JSON dashboard (`/api/v1/dashboard`)
- Ontology daily stats (`GET /api/v1/ontology/stats`) — CodeTask primary + optional `software_executions` slice (`adk_code_executions`); contract: `docs/API-CONTRACT-ONTOLOGY-STATS.md`
- Billing / Stripe (feature-flagged; `STRIPE_ENABLED` default off) with B-8 webhook event ledger
- Health with build meta: `version`, `commit_sha`, `build_timestamp`
- Polyglot validation via optional `code-sandbox` (fail-closed when unreachable)
- Git snippet commits bounded to in-repo relative paths under `generated/snippets/`

## Independence rules

- Own release authority and GitHub remote (`sangkny/AutoNoGaDa-ADK`)
- Optional consumption of `shared-libraries` only as a library path / installable package
- No required clone of EyeCare / CoOps / LookScan for builds or CI
- Astryx / `@mediiot/design-system` are **not** runtime dependencies (see `ASTRYX-APPLICABILITY.md`)
