# API contract — evidence-driven automation

Local-first endpoints under `/api/v1/pipeline/evidence/*`.
Evaluator default: `local_fixture` (syntax + SOFTWARE ontology). No fabricated LLM reviews.

## `POST /evidence/evaluate`

Persists optional `adk_automation_evidence` row bound to `code_sha256`.

## `POST /evidence/stale-check`

Compares stored evidence SHA to current code. Flags: `stale_review`, `missing_evidence`, `failed_review`.

## `POST /evidence/cycle`

Bounded correction + re-verification (`max_iterations` 1..3). Returns `metrics`:

| Metric | Meaning |
|--------|---------|
| `task_success` | final execution/evaluate passed |
| `review_accuracy` | `null` on cycle responses; use `/evidence/accuracy` for pack score |
| `correction_effectiveness` | 1.0 if corrections>0 and final success, else 0.0 / null |
| `latency_ms_total` / `tokens_estimated_total` | measured locally |

## `GET /evidence/accuracy`

Scores `local_fixture` against offline pack `fixtures/golden_review_labels_v1.json`.

| Field | Meaning |
|-------|---------|
| `review_accuracy` | `correct_cases / labeled_cases`, or `null` if pack missing |
| `pack_missing` | `true` when no labels — never invent a score |
| `cases` | per-case correct/mismatch detail |

TS fail-closed cases are skipped when `CODE_SANDBOX_URL` is set (environment contradicts offline assumption).

Ledger table: `adk_automation_evidence` (alembic `adk010`).
