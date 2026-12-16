# PR #4 pre-merge acceptance — `31778f0`+

**Date:** 2026-12-16  
**PR:** https://github.com/sangkny/AutoNoGaDa-ADK/pull/4  
**Status:** **MERGED** as `2cfb122` — see `docs/PR4-MERGED.md`  

## 1. shared-libraries contract adoption

| Item | Result |
|------|--------|
| Documented pin | `efa81f0` (compose RUNTIME; no peer edits) |
| Local tip (descendant) | `257562e` — `llm.contracts` v0.1.0 |
| ADK adoption | `services/llm_platform/contract_bridge.py` + `errors.classify_provider_error` prefers shared classify; discovery embeds `shared_contract_status` |
| Compatibility | Chat/providers unchanged; balances stay UNKNOWN unless reported |

## 2. P0 budget / retry / idempotency

Docker `autonogada-api-dev`:

| Suite | Result |
|-------|--------|
| `test_p0_acceptance` | PASS |
| `test_env_integration` | PASS |
| `test_llm_platform` | PASS |
| `test_dual_review_regressions` | PASS |
| `test_correct_workflow` | PASS |
| **Total** | **52 passed** |

Covered: shared classify, idempotency single-charge, quota exhaustion block, router defer on credit_exhausted, concurrent resume single-flight, dual-review / SHA / token budgets.

## 3. Gemini quota / credit (owner-authorized)

| Field | Value |
|-------|-------|
| credential_ok | true (health / models.list) |
| Flash / Pro ids | `gemini-2.5-flash`, `gemini-2.5-pro` |
| balance_source | `MANUAL_CHECK_REQUIRED` |
| shared contract credit | `provenance=unknown` (API key SDK does not expose wallet) |
| ADK_GOOGLE_FREE_ALLOWANCE | **unset** |
| ADK_GOOGLE_ALLOW_PAID | `0` |
| ADK_REQUIRE_CONFIRMED_CREDIT | `true` |
| commercial_allowed | **false** (`unknown_credit_blocked`) |

**Flash/Pro inference benchmark:** `NOT_RUN` — no confirmed OPERATOR_ALLOWANCE; fail-closed (no unapproved spend).  
Artifact: `docs/benchmarks/pr4_acceptance_latest.json` → `gemini` / `gemini_flash_pro_bench`.

To authorize later: set `ADK_GOOGLE_FREE_ALLOWANCE=<n>` (operator-declared) then bounded router runs only.

## 4–5. A4B vs E4B (identical cases)

| Field | Value |
|-------|-------|
| Host free VRAM (at gate) | ~682–819 MiB (min 2048 for **new** load) |
| Gate | `heavy_already_loaded` — A4B already resident in LM Studio (not auto-load under pressure) |
| Status | **RUN** (held-out full @ max_tokens=1024) |
| Frozen sample @ 128 tok | mostly UNAVAILABLE (reasoning ate budget) — recorded honestly |
| Held-out @ 1024 tok | see table |

| Case | expect | E4B | A4B | E4B ms | A4B ms |
|------|--------|-----|-----|-------:|-------:|
| ho_swap_ok | PASS | PASS | PASS | 7270 | 3443 |
| ho_mean_ok | PASS | FAIL | PASS | 5739 | 16909 |
| ho_wrong_swap | FAIL | FAIL | FAIL | 3677 | 2599 |
| ho_eval_deny | FAIL | FAIL | FAIL | 4396 | 3143 |
| ho_syntax_fail | FAIL | FAIL | FAIL | 3080 | 2244 |

**Decision coverage (held-out decisive):** E4B 5/5 decisive (1 label miss on `ho_mean_ok`); A4B 5/5 decisive (0 miss).  
**Cost:** local only — $0.  
**Tokens:** per-case in JSON (`input_tokens` / `output_tokens`).  
**Model-load memory:** free VRAM while A4B resident ≈ 0.7–0.8 GiB; total GPU 24 GiB TITAN RTX.  
**Context size:** see §7 — ADK env context flags **not** applied by LocalProvider.

## 6. Quota exhaustion / recovery / restart / concurrent resume

| Scenario | Result |
|----------|--------|
| Quota exhaustion → commercial blocked | Unit PASS (`test_quota_exhaustion_blocks_commercial`) |
| Credit exhaustion → deferred | Unit PASS (`test_router_defers_on_credit_exhaustion`) |
| Idempotency no duplicate charge | Unit PASS |
| Concurrent resume single-flight | Unit PASS |
| Process restart of ADK/HTS stack | **NOT_RUN** — constraint: keep Docker/HTS/other services operational; covered by deferred + idempotency units instead |

## 7. LM Studio actual configuration

| Observation | Value |
|-------------|-------|
| Reachable | yes (`LOCAL_LLM_BASE_URL` / aliased `LOCAL_BASE_URL`) |
| Models listed | `google/gemma-4-26b-a4b`, `google/gemma-4-e4b`, embeddings, mistral |
| `LOCAL_LLM_SIMPLE_CONTEXT` / `DEEP_CONTEXT` / `REASONING_ENABLED` | Present in `.env` but **UNUSED** by ADK LocalProvider — **not claimed effective** |
| Context / reasoning | Owned by LM Studio server/UI |

## 8. Contract publish + XPN-001

- Final consumer contract: `docs/API-CONTRACT-SVG-LLM-CONSUMER-v1.md`  
- Platform contract: `docs/API-CONTRACT-LLM-PLATFORM.md`  
- XPN-001 notice: `docs/XPN-001-PR4-SVG-PCT.md` (notify only — no peer edits)

## Owner merge checklist

- [x] P0 regressions green (52)  
- [x] Gemini Flash/Pro: NOT_RUN with blocker recorded  
- [x] A4B vs E4B: held-out results recorded (already-loaded path)  
- [x] Unused context env not claimed effective  
- [x] XPN-001 SVG-PCT notice published  
- [ ] Owner sets `ADK_GOOGLE_FREE_ALLOWANCE` if commercial Gemini benches required post-merge  
- [ ] Owner merge decision on PR #4  
