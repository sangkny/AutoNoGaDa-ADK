# API Contract — Credit-aware multi-provider LLM platform

**Status:** **PUBLISHED on `main`** · PR #4 merge `2cfb122`  
**Baseline:** PR #2 tip `137af1e` (E4B dual review) remains valid.  
**Runtime peer:** shared-libraries **`efa81f0`** (documented pin) — providers reused, not duplicated.  
**Contracts:** adopts `llm.contracts` **v0.1.0** (local tip may be descendant, e.g. `257562e`).  
**Default policy (dev):** `CREDIT_FIRST`  
**Evidence:** `docs/PR4-MERGED.md` · `docs/PR4-PREMERGE-ACCEPTANCE.md` · XPN-001 `docs/XPN-001-PR4-SVG-PCT.md`

## Design principles

1. Reuse `llm.client._build_provider` / `LocalProvider` / `OpenAIProvider` / `GoogleProvider`.  
2. No automatic purchases, top-ups, or unapproved paid spend (`ADK_<PROVIDER>_ALLOW_PAID` default off).  
3. Never fabricate `credit_balance`, `quota_reset_at`, or `next_retry_at` from guesses — unknown stays `null`; cooldowns use explicit `Retry-After` or bounded circuit defaults (source recorded).  
4. `balance_source`: `LOCAL_UNLIMITED` \| `PROVIDER_API` \| `OPERATOR_ALLOWANCE` \| `UNKNOWN` \| `MANUAL_CHECK_REQUIRED`. **UNKNOWN / MANUAL_CHECK_REQUIRED ≠ free.**  
5. Local fallback is **Gemma 4 E4B only** — A4B / 26B never auto-loaded.  
6. External review requires `ADK_REVIEW_ALLOW_EXTERNAL=1` (confidential/clinical stay local without authorization).  
7. Fail-closed verification, SHA binding, and dual text/`json_schema` reconcile are preserved.  
8. Versioned consumer SSOT: `GET /api/v1/llm/v1/status` · `docs/API-CONTRACT-SVG-LLM-CONSUMER-v1.md`.

## Routing policies

| Policy | Behavior |
|--------|----------|
| `LOCAL_ONLY` | LM Studio E4B only |
| `CREDIT_FIRST` | Prefer **confirmed** commercial capacity (`OPERATOR_ALLOWANCE` / `PROVIDER_API` with remaining) before local E4B; without confirmed capacity, local-first. `UNKNOWN` ≠ free |
| `QUALITY_FIRST` | Prefer higher-quality configured providers when allowance permits, else local |
| `CONSENSUS` | Parallel calls to up to two available providers; first success by credit rank |

Env: `ADK_ROUTING_POLICY` (default `CREDIT_FIRST`).

## Provider discovery & status

| Method | Path | Role |
|--------|------|------|
| `GET` | `/api/v1/llm/v1/status` | Versioned SSOT status for SVG consumers |
| `GET` | `/api/v1/llm/providers` | Alias of `/v1/status` |
| `GET` | `/api/v1/llm/discovery/live` | Probe-only snapshot |
| `GET` | `/api/v1/llm/v1/env-status` | Owner `.env` key classification (no secrets) |
| `GET` | `/api/v1/llm/v1/cse-status` | Google CSE quota (separate from Gemini) |
| `GET` | `/api/v1/llm/deferred` | Deferred jobs |
| `POST` | `/api/v1/llm/deferred/resume` | Resume due jobs |

### Status fields

`status` ∈ `available | cooldown | blocked | unknown`  
`blocked_reason` ∈ `temporary_rate_limit | daily_quota_exhausted | credit_exhausted | authentication_error | service_outage | timeout | …`  
`next_retry_at` / `reset_source` — only when known (`retry_after_header` | `circuit_breaker_default` | `operator_allowance` | `probe` | `none`)  
`credit_balance` / `credit_expires_at` — null unless observed  
`free_allowance_remaining` — from `ADK_<PROVIDER>_FREE_ALLOWANCE` (authorized free units; decremented on success)

### Model inventory layers (additive — XPN-001)

| Layer | Field | Evidence rule |
|-------|-------|---------------|
| discovered | `models` / `discovered_models` | Provider probe list |
| policy_eligible | `policy_eligible_models` | ADK routing under CREDIT_FIRST / external gates |
| loaded | `loaded_models` + `*_status` + `*_provenance` | Local: LM Studio `/models`; remote: **UNKNOWN** |
| selected | `selected_model` | Unchanged |
| inference_verified | `inference_verified_models` + status/provenance | **UNKNOWN** unless concrete model success recorded |

`provider_state_freshness` vs `discovery_freshness` are reported separately (`LIVE`/`STALE`/`UNKNOWN`).

### Auth token expiry (additive — XPN-001)

`POST /api/v1/auth/token` (and refresh/oauth): `expires_in` + `expires_at` derived from issued JWT `exp`/`iat`. No shared-libraries peer edit.

## Review response (backward compatible)

Existing fields unchanged. Additive:

| Field | Meaning |
|-------|---------|
| `provider` | `local` \| `openai` \| `google` |
| `routing_policy` | Active policy |
| `route_attempts` | Attempt log |
| `deferred` | True when queued for resume |

`model` remains the concrete model id (E4B / gpt-4o-mini / gemini-…)。

## Operator env (no purchase)

See `.env.example`. Key points:

```
ADK_ROUTING_POLICY=CREDIT_FIRST
ADK_REVIEW_ALLOW_EXTERNAL=0
ADK_REQUIRE_CONFIRMED_CREDIT=true
ADK_ALLOW_UNKNOWN_CREDIT=false
ADK_AUTO_TOPUP_ENABLED=false
ADK_OPENAI_FREE_ALLOWANCE=50
ADK_GOOGLE_FREE_ALLOWANCE=50
ADK_OPENAI_ALLOW_PAID=0
ADK_GOOGLE_ALLOW_PAID=0
# GOOGLE_API_KEY ↔ GEMINI_API_KEY aliases (must match if both set)
GOOGLE_API_KEY=...
GEMINI_API_KEY=...
# CSE separate from Gemini
GOOGLE_SEARCH_API_KEY=...
GOOGLE_SEARCH_ENGINE_ID=...
ADK_GOOGLE_CSE_DAILY_LIMIT=100
ADK_GOOGLE_CSE_SPEND_CAP_USD=0
LOCAL_LLM_AUTO_LOAD_HEAVY=false
LOCAL_LLM_MAX_CONCURRENT=1
```

Bootstrap (`services/llm_platform/env_bootstrap.py`) loads `.env`, resolves aliases, forces `ADK_AUTO_TOPUP_ENABLED=false` / `ADK_LOG_API_KEYS=false`, and classifies every owner key as `ACTIVE` \| `ALIAS` \| `UNUSED` \| `CONFLICT` \| `NOT_IMPLEMENTED`.

## Non-goals

- Duplicating shared-libraries provider stacks  
- Forced consumer migration off PR #2 contract  
- Auto-loading Gemma 4 A4B under memory pressure  
- Inventing wallet balances or reset clocks  
- Committing or logging API key values  

