# API contract — `GET /api/v1/ontology/evidence`

Additive ontology surface for evidence packaging (parent Dashboard may ignore).

| Field | Type | Meaning |
|-------|------|---------|
| `service` | string | `autonogada-adk` |
| `limit` | int | requested cap (1..100) |
| `count` | int | returned item count |
| `items` | list | DB-backed rows only |
| `generated_at` | string | ISO timestamp |
| `note` | string | provenance reminder |

Item fields: `source` (`code_task` \| `code_execution`), `id`, `ontology_passed`,
`success` (executions only), `language`, `summary`, `created_at`.

**Non-goals:** inventing pass rates, backfilling missing embeddings, or claiming
pipeline runs that are not stored.
