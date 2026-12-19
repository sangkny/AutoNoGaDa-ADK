# AutoNoGaDa-ADK Architecture

Independent FastAPI **code API** submodule in the MEDI-IoT parent COMPOSITION.
Exposes `shared-libraries` Orchestrator (`PIPELINE`) and `OntologyValidator(SOFTWARE)`.
No mandatory peer-product UI, Astryx, or Design System coupling.

**Portfolio alignment:** revision `PORTFOLIO-ARCH-2026-12-03.2` · parent SHA
`2570cce5aafe860b4ec399323185b29a21d3ceb3` · details in
[`PARENT-PLATFORM-REFERENCE.md`](PARENT-PLATFORM-REFERENCE.md).

## Portfolio role (confirmed)

| Field | Value |
|-------|-------|
| Ownership | `code-platform` |
| Role | `code_api_submodule` |
| COMPOSITION consumer | parent `projects` (git submodule) |
| RUNTIME_DEPENDENCY | `shared-libraries` via parent compose `PYTHONPATH` mount |
| Gateway consumer | parent nginx `/api/code/` → `autonogada-api:8000` |
| Published alignment floor | `2d92762` (tip may advance independently) |

## Relationship diagram

```mermaid
flowchart TB
  subgraph PARENT["projects COMPOSITION"]
    GW["api-gateway :8090"]
    HA[health-aggregator]
    CS[code-sandbox]
  end
  SL[shared-libraries]
  ADK[AutoNoGaDa-ADK]

  PARENT -->|COMPOSITION gitlink| ADK
  SL -->|RUNTIME_DEPENDENCY PYTHONPATH| ADK
  GW -->|"/api/code/*"| ADK
  HA -->|BACKEND_CODE_URL /health| ADK
  ADK -.->|optional validate| CS

  EC[MEDI-IOT-EyeCare]
  CO[CoOps-Platform]
  LS[LookScan]
  ADK -.->|no mandatory edge| EC
  ADK -.->|no mandatory edge| CO
  ADK -.->|no mandatory edge| LS
```

## Runtime shape

| Layer | Responsibility |
|-------|----------------|
| `main.py` | FastAPI app, observability, Redis platform events |
| `api/*` | Auth, tasks, pipeline, SVG, architecture, billing/Stripe, monitor, ontology |
| `services/*` | Pipeline, Git bounds, knowledge/cost, quota, ontology stats, build meta |
| `models/*` | `software_*`, ADK KB, SVG, billing/Stripe sidecar |
| `alembic` | `alembic_version_autonogada` |

Host port **8002** → container **8000** (`projects/docker-compose.dev.yml`).

## API surfaces (product)

- Pipeline generate / review / fix / **correct** (bounded review→fix→re-review) with SOFTWARE ontology gates
- Fail-closed review: explicit final `VERDICT:` line; `code_sha256` / `artifact_hash` binding; token/latency fields
- YAML/Markdown review: language-specific instructions, document isolation, optional `review_meta` (additive). Parser and dual-agree PASS policy unchanged.
- Long review inputs: estimate tokens against LM Studio `loaded_context_length` (or `LOCAL_LLM_REVIEW_CONTEXT_TOKENS`); split by file then section; merge fail-closed. Unknown context is not guessed. Overflow is `LLM_UNAVAILABLE: CONTEXT_EXCEEDED`.
- SVG-Project-Completion adapter contract: `API-CONTRACT-SVG-VERIFICATION.md`
- Auth token responses (ADK `api/auth.py`, no shared-libraries edit): additive `expires_in` / `expires_at` from JWT claims
- LLM status/discovery: model layers `discovered` / `policy_eligible` / `loaded` / `selected` / `inference_verified` with explicit UNKNOWN provenance; separate `provider_state_freshness` vs `discovery_freshness`
- Monitor + JSON dashboard (`/api/v1/dashboard`)
- Ontology daily stats (`GET /api/v1/ontology/stats`) — contract: `API-CONTRACT-ONTOLOGY-STATS.md`
- Ontology evidence list (`GET /api/v1/ontology/evidence`) — DB-backed rows only
- Evidence automation (`/pipeline/evidence/evaluate|stale-check|cycle|accuracy`) — SHA-bound local review/fix/verify + golden-label accuracy
- Billing / Stripe (`STRIPE_ENABLED` default off) with B-8 webhook ledger
- Health build meta: `version`, `commit_sha`, `build_timestamp`
- Polyglot validation via optional `code-sandbox` (fail-closed)
- Git snippets under in-repo `generated/snippets/` only

## Runtime dependency pin

| Peer | Pin | Rule |
|------|-----|------|
| `shared-libraries` | **`efa81f0`** | Compose `PYTHONPATH` mount only; **no peer edits** (XPN-001) |

## Independence rules

- Own release authority: `sangkny/AutoNoGaDa-ADK`
- No required clone of EyeCare / CoOps / LookScan / SVG-Analyzer
- Astryx / `@mediiot/design-system` = **NOT_APPLICABLE** (`ASTRYX-APPLICABILITY.md`)
- Parent gitlink updates are owner-authorized only (XPN-001; never auto)
