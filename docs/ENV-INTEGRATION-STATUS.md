# Owner `.env` integration status

**Date:** 2026-12-16  
**Branch:** `feat/credit-aware-multi-provider`  
**Rule:** Never log or commit secret values. Classification below is names-only.

## Classification legend

| Status | Meaning |
|--------|---------|
| ACTIVE | Read by ADK Settings / router / discovery / adapters |
| ALIAS | Canonicalized onto another env name at bootstrap |
| UNUSED | Present in owner `.env` but not consumed by current code |
| CONFLICT | Two aliases disagree (bootstrap refuses Google routes) |
| NOT_IMPLEMENTED | Documented for future; absent or not wired |

## Report (owner local `.env`)

| Variable | Status | Notes |
|----------|--------|-------|
| OPENAI_API_KEY | ACTIVE | OpenAIProvider |
| GOOGLE_API_KEY | ACTIVE | GoogleProvider (shared-libraries) |
| GEMINI_API_KEY | ALIAS | Identical to GOOGLE_API_KEY → accepted |
| GOOGLE_SEARCH_API_KEY | ACTIVE | Custom Search (separate quota) |
| GOOGLE_SEARCH_ENGINE_ID | ACTIVE | CSE engine id |
| GOOGLE_FAST_MODEL | ACTIVE | GoogleProvider.model_map FAST |
| GOOGLE_HEAVY_MODEL | ACTIVE | GoogleProvider.model_map HEAVY |
| GOOGLE_BACKUP_MODEL | ACTIVE | GoogleProvider.model_map BACKUP |
| LLM_PROVIDER | ACTIVE | LLMClient provider selection |
| DEFAULT_LLM_BACKEND | UNUSED | Not read by ADK / shared-libraries |
| DEFAULT_LLM_MODEL | UNUSED | Use LOCAL_LLM_MODEL / GOOGLE_* |
| DEFAULT_TEMPERATURE | UNUSED | Review path uses fixed temperature |
| LOCAL_LLM_BASE_URL | ALIAS | → LOCAL_BASE_URL |
| LOCAL_LLM_API_KEY | ALIAS | → LOCAL_API_KEY |
| LOCAL_LLM_MODEL | ALIAS | → LOCAL_FAST_MODEL |
| LOCAL_LLM_MODEL_SIMPLE | ALIAS | → LOCAL_FAST_MODEL (E4B) |
| LOCAL_LLM_MODEL_DEEP | ALIAS | → LOCAL_HEAVY_MODEL (A4B gated) |
| LOCAL_LLM_ENABLE_HEAVY | ACTIVE | A4B enable gate |
| LOCAL_LLM_AUTO_LOAD_HEAVY | ACTIVE | Must stay false under pressure |
| LOCAL_LLM_MAX_CONCURRENT | ACTIVE | Single-concurrency semaphore |
| LOCAL_LLM_RESOURCE_CHECK | ACTIVE | RAM/VRAM gate before A4B |
| LOCAL_LLM_FALLBACK_ENABLED | ACTIVE | Fallback to E4B |
| LOCAL_LLM_MIN_FREE_RAM_MB | ACTIVE | Resource gate |
| LOCAL_LLM_MIN_FREE_VRAM_MB | ACTIVE | Resource gate |
| LOCAL_LLM_SIMPLE_CONTEXT | UNUSED | Not consumed by LocalProvider |
| LOCAL_LLM_DEEP_CONTEXT | UNUSED | Not consumed by LocalProvider |
| LOCAL_LLM_REASONING_ENABLED | UNUSED | Informational |
| ADK_ROUTING_POLICY | ACTIVE | CreditAwareRouter |
| ADK_REVIEW_ALLOW_EXTERNAL | ACTIVE | External review gate |
| ADK_OPENAI_ALLOW_PAID | ACTIVE | Paid spend gate |
| ADK_GOOGLE_ALLOW_PAID | ACTIVE | Paid spend gate |
| ADK_AUTO_RECOVERY_ENABLED | ACTIVE | Deferred resume scheduler |
| ADK_MAX_RETRIES | ACTIVE | Router max_retries |
| ADK_RECOVERY_CHECK_INTERVAL_SECONDS | ACTIVE | Recovery interval |
| ADK_REQUIRE_CONFIRMED_CREDIT | ACTIVE | Blocks UNKNOWN commercial use |
| ADK_ALLOW_UNKNOWN_CREDIT | ACTIVE | Override (default false) |
| ADK_AUTO_TOPUP_ENABLED | ACTIVE | Forced false — no auto purchase |
| ADK_MAX_UNAPPROVED_SPEND_USD | ACTIVE | Hard spend ceiling |
| ADK_IDEMPOTENCY_ENABLED | ACTIVE | Idempotency-Key on review/correct |
| ADK_CONFIDENTIAL_EXTERNAL_ALLOWED | ACTIVE | Clinical/confidential external gate |
| ADK_LOG_API_KEYS | ACTIVE | Forced false |
| ADK_LOG_SENSITIVE_PAYLOADS | ACTIVE | Redaction gate |
| ADK_GOOGLE_CSE_DAILY_LIMIT | ACTIVE | CSE daily ceiling (default 100) |
| ADK_GOOGLE_CSE_SPEND_CAP_USD | ACTIVE | CSE paid ceiling (default 0) |

Live API: `GET /api/v1/llm/v1/env-status` returns the same classification without secrets.

## CREDIT_FIRST behavior

1. Confirmed commercial (`OPERATOR_ALLOWANCE` / `PROVIDER_API` with remaining) ranks **above** local.  
2. Without confirmed capacity → local E4B first.  
3. `UNKNOWN` / `MANUAL_CHECK_REQUIRED` blocked when `ADK_REQUIRE_CONFIRMED_CREDIT=true` and `ADK_ALLOW_UNKNOWN_CREDIT=false`.

## A4B

Automatic load under memory pressure is **forbidden**. Benchmark status: see ledger (`NOT_RUN` unless an authorized gated run is recorded).
