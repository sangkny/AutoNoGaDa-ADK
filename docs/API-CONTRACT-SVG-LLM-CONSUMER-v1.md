# SVG-Project-Completion — LLM verification consumer contract (v1)

**API version:** `v1`  
**ADK floor:** `main` includes merged PR #2 (`137af1e` dual E4B review) + `feat/credit-aware-multi-provider`  
**Status:** **PUBLISHED on `main`** — PR #4 `2cfb122` + PR #5 `e536e1e` (auth expiry + model layers)  
**shared-libraries:** `efa81f0` pin · `llm.contracts` v0.1.0 adopted in ADK discovery/errors  
**XPN-001:** `docs/XPN-001-SVG-PCT-AUTH-MODEL-METADATA.md` (auth/model metadata; no peer edits)  
**Acceptance / merge:** `docs/PR5-MERGED.md` · operational freeze  

**Base URL (dev):** `http://localhost:8002` → container `:8000`

## Endpoints (versioned)

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/v1/llm/v1/status` | Provider status + discovery (SSOT) |
| `GET` | `/api/v1/llm/providers` | Alias of `/v1/status` |
| `GET` | `/api/v1/llm/discovery/live` | Probe-only snapshot |
| `GET` | `/api/v1/llm/deferred` | Deferred jobs |
| `POST` | `/api/v1/llm/deferred/resume` | Resume due jobs |
| `POST` | `/api/v1/pipeline/review` | Fail-closed dual review |
| `POST` | `/api/v1/pipeline/correct` | Bounded correction |

Auth: Bearer via `POST /api/v1/auth/token`.

### Auth token response (additive — XPN-001)

| Field | Rule |
|-------|------|
| `access_token` | Unchanged |
| `token_type` | `"bearer"` |
| `expires_in` | Seconds — derived from issued JWT `exp−iat` (**not** invented) |
| `expires_at` | ISO-8601 UTC from JWT `exp` |
| `expiry_provenance` | `jwt_exp_claim` \| `UNKNOWN` |

Existing consumers that ignore unknown fields remain compatible.

## `/api/v1/llm/v1/status` fields

| Field | Rule |
|-------|------|
| `api_version` | `"v1"` |
| `credentials_present` | Booleans only — **never** secret values |
| `providers[].status` | `available` \| `cooldown` \| `blocked` \| `unknown` |
| `providers[].selected_model` | Concrete model id (E4B / gpt-… / gemini-…) |
| `providers[].discovered_models` / `models` | Probe inventory |
| `providers[].policy_eligible_models` | ADK may select under current policy/credit gates |
| `providers[].loaded_models` | Only when status=`KNOWN`; else `[]` + provenance |
| `providers[].loaded_models_status` | `KNOWN` \| `UNKNOWN` |
| `providers[].loaded_models_provenance` | e.g. `lm_studio_models_list` \| `not_applicable_remote_api` |
| `providers[].inference_verified_models` | Only when status=`KNOWN`; else `[]` |
| `providers[].inference_verified_status` | `KNOWN` \| `UNKNOWN` |
| `providers[].inference_verified_provenance` | Explicit evidence source or `no_inference_probe_this_session` |
| `providers[].next_retry_at` | ISO timestamp or **null** (never invented) |
| `providers[].reset_source` | `retry_after_header` \| `circuit_breaker_default` \| `operator_allowance` \| `probe` \| `none` |
| `providers[].balance_source` | `LOCAL_UNLIMITED` \| `PROVIDER_API` \| `OPERATOR_ALLOWANCE` \| `UNKNOWN` \| `MANUAL_CHECK_REQUIRED` |
| `providers[].credit_balance` | Numeric **only** when `balance_source=PROVIDER_API`; else null |
| `providers[].blocked_reason` | `temporary_rate_limit` \| `daily_quota_exhausted` \| `spend_cap_reached` \| `credit_exhausted` \| `authentication_error` \| `service_outage` \| … |
| `providers[].unknown_balance_is_not_free` | `true` when balance is UNKNOWN / MANUAL_CHECK_REQUIRED |
| `provider_state_freshness` | `LIVE` \| `STALE` \| `UNKNOWN` (from persisted `updated_at`) |
| `discovery_freshness` | `LIVE` \| `STALE` \| `UNKNOWN` (from live `probed_at`) |

**Hard rule:** `UNKNOWN` or `MANUAL_CHECK_REQUIRED` is **not** proof of free credits.  
**Hard rule:** `loaded_models_status=UNKNOWN` / `inference_verified_status=UNKNOWN` is **not** proof the model is available or verified.

## Routing policies

`ADK_ROUTING_POLICY`: `LOCAL_ONLY` \| `CREDIT_FIRST` (dev default) \| `QUALITY_FIRST` \| `CONSENSUS`

`CREDIT_FIRST`: prefer **confirmed** commercial capacity (`OPERATOR_ALLOWANCE` / `PROVIDER_API` with remaining) before local E4B. `UNKNOWN` / `MANUAL_CHECK_REQUIRED` is not free. See `docs/ENV-INTEGRATION-STATUS.md` and `GET /api/v1/llm/v1/env-status`.

External review requires `ADK_REVIEW_ALLOW_EXTERNAL=1`. Confidential/clinical data must not leave local without authorization.

## Review response (backward compatible with PR #2)

Additive fields: `provider`, `routing_policy`, `route_attempts`, `deferred`, `tokens_source`, `verdict_source`, `review_meta`.

YAML/Markdown reviews use document-specific instructions. Long inputs may be split by file/section; `review_meta.chunk_count` and per-chunk verdicts are additive. Required request/response fields are unchanged. Fail-closed dual reconcile is unchanged. Overflow without a decisive split is `LLM_UNAVAILABLE: CONTEXT_EXCEEDED`. Chunk merge: a confirmed FAIL chunk yields `FAIL` even when another chunk is undecidable; PASS only if every chunk is a decisive PASS (`docs/XPN-001-CHUNK-QUALITY.md`).

Fail-closed, SHA binding (`code_sha256` / `artifact_hash`), and dual text/`json_schema` reconcile remain mandatory.

Local fallback model: **`google/gemma-4-e4b` only** (A4B never auto-loaded).

## Operator controls (no purchase)

```
ADK_ROUTING_POLICY=CREDIT_FIRST
ADK_REVIEW_ALLOW_EXTERNAL=0
ADK_OPENAI_FREE_ALLOWANCE=…          # optional operator-declared units
ADK_OPENAI_SPEND_CAP_USD=…           # optional
ADK_OPENAI_ALLOW_PAID=0
ADK_GOOGLE_ALLOW_PAID=0
```

No automatic purchases or top-ups.

## Related docs

- `docs/API-CONTRACT-SVG-VERIFICATION.md` — review/correct surface  
- `docs/API-CONTRACT-LLM-PLATFORM.md` — platform design notes  
- `docs/SVG-COMPLETION-MIGRATION.md` — migration checklist  
