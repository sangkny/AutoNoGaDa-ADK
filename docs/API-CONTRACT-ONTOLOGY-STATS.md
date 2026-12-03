# API contract — `GET /api/v1/ontology/stats`

Stable fields for parent-platform Dashboard (additive evolution only):

| Field | Type | Meaning |
|-------|------|---------|
| `domain` | string | Always `"software"` (CodeTask primary) |
| `today_validations` | int | CodeTask rows today with non-null `ontology_passed` (UTC day) |
| `pass_rate` | float 0..1 | CodeTask pass ratio; `1.0` when empty |
| `top_errors` | list | From TaskReview feedback + failure patterns |
| `generated_at` | string | ISO timestamp |
| `service` | string | `"autonogada-adk"` |
| `domains_detail` | list | Includes `software` + `software_executions` slices |

Additive (safe for older clients that ignore unknown keys):

| Field | Type | Meaning |
|-------|------|---------|
| `window_start_utc` | string | UTC day floor ISO |
| `execution_rows_today` | int | `adk_code_executions` count in window |

`software_executions` slice uses labeled fixtures (including zero-vector embeddings) when real embedders are unavailable. Counts are never invented without DB rows.
