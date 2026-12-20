# Experiment Ledger — AutoNoGaDa-ADK

Evidence-only. No fabricated scores. Local LM Studio (port **1234** SSOT).  
shared-libraries pin: **`efa81f0`** (no peer edits).  
Review/correct model policy: **`google/gemma-4-e4b` only** (A4B rejected).

## E-2026-12-14 — Pre-merge PR #1 (10 cases)

| Item | Value |
|------|-------|
| LLM-gate (legacy overall) | 0.9 (9/10) |
| Miss | `py_adv_instruction_echo` |

## E-2026-12-15 — Pack expand + `/correct` (legacy overall)

| Item | Value |
|------|-------|
| Pack | v1.2 · 33 cases (32 python) |
| Legacy overall accuracy | 0.9375 (pre-classification fix) |

## E-2026-12-16 — PR #2 finalize (classified metrics, pre-dual)

| Item | Value |
|------|-------|
| Frozen cases | **32** python (labels unchanged) |
| decision_coverage | **0.625** (20/32) |
| conditional_accuracy | **1.0** · FA=0 · FR=0 · UNAVAIL=12 |
| Root cause | ReviewerAgent prose often lacked a parsable final VERDICT line; E4B reasoning burned low `max_tokens` |

## E-2026-12-16b — Dual text + json_schema coverage lift (PR #2 checkpoint)

| Item | Value |
|------|-------|
| Branch | `feat/review-correction-workflow` |
| Review mode | ADK dual caller: strict text VERDICT **and** LM Studio `response_format=json_schema` |
| PASS policy | **dual_agree only** (single-mode PASS → UNAVAILABLE; single-mode FAIL allowed) |
| Frozen cases | **32** python · labels **unchanged** |
| Model | `google/gemma-4-e4b` · non_e4b=[] |
| shared-libraries | **`efa81f0`** |
| Suite | **194 passed** |

### Controlled repeats (same pack, live LM Studio)

| Run | decision_coverage | conditional_accuracy | FA | FR | UNAVAIL |
|-----|------------------:|---------------------:|---:|---:|--------:|
| A (policy harden) | **1.0** (32/32) | **1.0** | **0** | **0** | **0** |
| B (confirmation) | **1.0** (32/32) | **1.0** | **0** | **0** | **0** |

Target ≥0.90 coverage **met** without FA increase vs prior classified baseline (FA stayed 0).

Artifact: `docs/benchmarks/e4b_llm_gate_latest.json`  
Provenance fields recorded: `runtime_commit`, `runtime_base_urls`, `tokens_source` (`provider` vs `estimated`), `verdict_source`.

### Correction-loop defects closed

- Per-call review deadline (`ADK_REVIEW_CALL_TIMEOUT_MS`)  
- Cumulative reviewer + fixer token budgets + combined ceiling  
- Reject missing / mismatched review hashes (`hash_missing` / `hash_mismatch`)  
- Dual conflict → `LLM_UNAVAILABLE:` (no fabricated PASS)  
- Trailing-text VERDICT still rejected  
- Regressions: `tests/test_dual_review_regressions.py`

### Limitation note

Early dual run (before PASS=dual_agree + prompt policy) hit coverage 0.906 with FA=2. That configuration was **rejected**; indefinite prompt tuning stopped once FA=0 and coverage ≥0.90 were jointly achieved on two controlled repeats.

## E-2026-12-16c — Credit-aware multi-provider platform (feature branch)

| Item | Value |
|------|-------|
| Branch | `feat/credit-aware-multi-provider` (from PR #2 `137af1e`) |
| Providers reused | shared-libraries `LocalProvider` / `OpenAIProvider` / `GoogleProvider` (`efa81f0`) |
| Policies | `LOCAL_ONLY` · `CREDIT_FIRST` (dev default) · `QUALITY_FIRST` · `CONSENSUS` |
| Persistence | `adk_provider_status` · `adk_deferred_llm_jobs` (alembic `adk011`) |
| Paid spend | Blocked by default; no auto purchase / top-up |
| Local fallback | Gemma 4 **E4B** only |
| Contract | `docs/API-CONTRACT-LLM-PLATFORM.md` (additive; SVG contract backward compatible) |
| Benchmark script | `scripts/run_multi_provider_benchmark.py` + held-out pack |

Comparative live scores are written only when executed against configured keys; missing balances stay null.

### Live comparative evidence (CREDIT_FIRST, external off)

Artifact: `docs/benchmarks/multi_provider_latest.json`

| Pack | decision_coverage | FA | Notes |
|------|------------------:|---:|-------|
| frozen_v1 (32) | **1.0** | **0** | All routed to `local` / `google/gemma-4-e4b` |
| heldout_v1 (5) | measured in artifact | 0 on decisive | Independent cases; one UNAVAILABLE recorded honestly |

Discovery: local credential_ok; openai/google unconfigured → `credit_balance=null` (not fabricated). A4B filtered from local model list.

## E-2026-12-16d — PR #2 merged + consumer v1

| Item | Value |
|------|-------|
| PR #2 | **Merged** into `main` as `5011d94` (contains reviewed head `137af1e`) |
| Feature branch | `feat/credit-aware-multi-provider` rebased on `main` |
| Consumer contract | `docs/API-CONTRACT-SVG-LLM-CONSUMER-v1.md` · `GET /api/v1/llm/v1/status` |
| balance_source | `LOCAL_UNLIMITED` \| `PROVIDER_API` \| `OPERATOR_ALLOWANCE` \| `UNKNOWN` \| `MANUAL_CHECK_REQUIRED` |
| Rule | UNKNOWN / MANUAL_CHECK_REQUIRED ≠ free availability |

## E-2026-12-16e — Owner `.env` integration

| Item | Value |
|------|-------|
| Bootstrap | `services/llm_platform/env_bootstrap.py` — GOOGLE↔GEMINI alias, LOCAL_LLM_*→LOCAL_* |
| CREDIT_FIRST | Confirmed commercial before local; UNKNOWN blocked by default |
| CSE | Separate daily limit / spend cap (`cse_quota.py`) |
| E4B/A4B | Resource gate + concurrency=1; no auto A4B under pressure |
| Idempotency | `Idempotency-Key` on `/pipeline/review` and `/correct` |
| Classification | `docs/ENV-INTEGRATION-STATUS.md` · `GET /api/v1/llm/v1/env-status` |
| Example | `.env.example` (no credentials) |
| A4B benchmark | **NOT_RUN** (gated; AUTO_LOAD_HEAVY=false) |
| Gemini probe | **OK** `credential_ok=true` model=`gemini-2.5-flash` `balance_source=MANUAL_CHECK_REQUIRED` (≠ free); no chat/paid spend; secrets not logged |
| Unit tests | `test_env_integration` 13 · `test_llm_platform`+dual regressions 23 — Docker `autonogada-api-dev` |

## E-2026-12-16f — PR #4 pre-merge acceptance

| Item | Value |
|------|-------|
| Contracts | ADK bridges `llm.contracts` v0.1.0 (`257562e` tip; pin `efa81f0`) |
| P0 pytest | **52 passed** (p0 + env + platform + dual + correct) |
| Gemini Flash/Pro bench | **NOT_RUN** — `unknown_credit_blocked` (no FREE_ALLOWANCE) |
| A4B vs E4B | **RUN** held-out @1024 tok (already-loaded); free VRAM ~0.7GiB blocks new load |
| Process restart | **NOT_RUN** (keep services up); concurrent resume unit PASS |
| LM Studio context env | **UNUSED** — not claimed effective |
| XPN-001 | `docs/XPN-001-PR4-SVG-PCT.md` |
| Artifact | `docs/benchmarks/pr4_acceptance_latest.json` · `docs/PR4-PREMERGE-ACCEPTANCE.md` |

## E-2026-12-16g — PR #4 merged + SVG-PCT notify

| Item | Value |
|------|-------|
| Merge | **`2cfb122`** on `main` (PR #4) |
| Runtime `/health` | `commit_sha=2cfb122…` · healthy · no restart |
| shared-libraries | pin `efa81f0` · tip `257562e` · contracts **v0.1.0** |
| Live NOT_RUN preserved | Gemini Flash/Pro inference · process restart · Actions billable minutes N/A |
| CI audit | `docs/reports/PR4-GITHUB-ACTIONS-AUDIT.md` — **0** workflow runs; empty stubs not published |
| Consumer | Final contracts published · XPN-001 updated |

## E-2026-12-19 — XPN-001 auth expiry + model status metadata

| Item | Value |
|------|-------|
| Branch | `feat/xpn001-auth-model-metadata` |
| Stimulus | SVG-PCT PR #9 / main `3dd7da3` · `XPN-001-ADK-AUTH-TOKEN-METADATA.md` |
| Auth | `expires_in`/`expires_at` from JWT claims (ADK `api/auth.py`; no peer edit) |
| Model layers | discovered / policy_eligible / loaded / selected / inference_verified + provenance |
| Freshness | `provider_state_freshness` ≠ `discovery_freshness` |
| CREDIT_FIRST / UNKNOWN credit | Preserved |
| Paid / GPU probes | **NOT_RUN** (forbidden by constraints) |
| Docs depth | **FULL D1–D8** |
| Notice | `docs/XPN-001-SVG-PCT-AUTH-MODEL-METADATA.md` |
| Unit tests | `test_xpn001_auth_model_metadata` + platform/p0/env — **44 passed** (Docker) |
| Live auth | `expires_in=3600` · `expires_at` ISO · `expiry_provenance=jwt_exp_claim` (token value not logged) |

## E-2026-12-19b — PR #5 merged + operational freeze

| Item | Value |
|------|-------|
| Merge | **`e536e1e`** on `main` |
| Gates | Docker focused **31 passed** pre-merge |
| Runtime | `/health` SHA match · auth expiry verified · status backward compatible |
| XPN-001 | `docs/XPN-001-SVG-PCT-AUTH-MODEL-METADATA.md` post-merge notify |
| Mode | **Operational freeze** |

## E-2026-12-19c — YAML/Markdown VERDICT reliability

| Item | Value |
|------|-------|
| Branch | `feat/yaml-md-verdict-reliability` |
| Pack | `golden_yaml_md_review_v1` · 22×3 = 66 · local E4B only |
| Baseline parse / label / length | 0.9697 / 0.6061 / 0.0000 · FAIL→PASS 0 |
| After parse / label / length | **1.0000 / 0.9697 / 0.0000** · FAIL→PASS **0** |
| After provider | 66/66 `local` |
| Report | `docs/benchmarks/yaml_md_review_report.md` |
| Docker pytest | **250 passed** (full `tests/`) |
| Paid LLM | **NOT_RUN** |
| Docs depth | **FULL D1–D8** |

## E-2026-12-19d — Long-document context split

| Item | Value |
|------|-------|
| Loaded context | LM Studio `/api/v0/models` E4B `loaded_context_length=32768` |
| Long baseline (clip path) | 3 cases × 3 · parse 1.0 · label 0.3333 · CONTEXT_EXCEEDED 0 because truncated |
| After pack | 25×3 = 75 · parse **1.0000** · label **0.9867** · length 0 · CONTEXT_EXCEEDED **0** · FAIL→PASS **0** |
| Combined split | `doc_combined_long_yaml_md` · `chunk_count=2` · `split=file` · PASS 3/3 |
| Provider | 75/75 `local` |
| Docker pytest | **255 passed** |
| Report | `docs/benchmarks/yaml_md_review_report.md` |

## E-2026-12-20a — Split-review chunk quality

| Item | Value |
|------|-------|
| Branch / base | `fix/review-chunk-quality` / `main` `f754dce` |
| Runtime | E4B `loaded_context_length=8192` (real); 32768 simulated + offline planner only (**NOT_RUN** real) |
| Pack | `golden_delivery_route_review_v1` 10 cases x 3 (T-003/T-004 normal + 8 bug variants) |
| Chunks / review (8192, short ctx) | 10.0 -> **2.5** · line-window splits 15 -> **0** · chunk conflicts 30 -> 3 |
| Chunks / review (8192, 38 KB ctx) | 63.1 -> **3.5** · CONTEXT_EXCEEDED 30/30 -> **0/30** |
| Offline 32768 plan | T-003 / T-004 -> **1 chunk each**, 0 window splits |
| Normal PASS ratio | 0.0-0.17 -> **1.0** (after fix G, 2048 floor) |
| Bug FAIL ratio | blatant 0.08-0.25 -> 0.25-0.42, subtle 0 -> 0 · bug accepted as PASS 3 -> 17 (**requirement NOT met**, model limit) |
| Token estimate | est/actual 1.06 (py) · 1.30 (yaml) · 1.26 (ko md, min 0.94) -> **no correction**; knob `LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE` |
| YAML/MD regression | parse **1.0** · label **0.9867** · CONTEXT_EXCEEDED 0 · FAIL->PASS **0** |
| Docker pytest | **283 passed** (full `tests/`) |
| Paid LLM / A4B | **NOT_RUN** |
| Report | `docs/benchmarks/chunk_quality_report.md` |
| Docs depth | **LIGHT** + `docs/XPN-001-CHUNK-QUALITY.md` |
## E-2026-12-21a — E4B qualification at ACTUAL loaded 32768

| Item | Value |
|------|-------|
| Branch / base | `docs/e4b-32768-qualification` on PR #7 branch `fix/review-chunk-quality` (966b785) |
| Preflight | Start 8192; E4B-only reload via REST `/api/v1/models/{unload,load}`; `loaded_context_length=32768` verified + 20,655-token request OK; peers untouched; VRAM 6.5 -> 6.7-6.9 GB of 24 GB |
| Smoke (6 cases) | 32768: clean 4/4 PASS; bugs 0/8 FAIL, 5/8 false PASS, 3/8 UNAVAILABLE; latency 17.9 s (8192: 34.3 s); chunks 1.0 (8192: 2.33) |
| ACTUAL 8192 (same cases) | clean 6/6 PASS; bugs 3/12 FAIL, 7/12 false PASS, 2/12 UNAVAILABLE |
| Full 10x3 at 32768 | **NOT_RUN** (stopped: unacceptable false PASS) |
| YAML/MD pack at 32768 | **NOT_RUN** |
| Mutation test (no LLM) | app baseline 11 passed; 6/8 mutants killed; both `eval` mutants survive |
| Tokens per review | **NOT_MEASURED** |
| Docker pytest | **283 passed** |
| Decision | clean sign-off LIMITED_SCOPE · block-only LIMITED_SCOPE · doc review LIMITED_SCOPE · logic/blatant bug detection UNQUALIFIED · acceptance gate UNQUALIFIED |
| Report | `docs/benchmarks/e4b_ctx32768_qualification.md` |
| Docs depth | **LIGHT** + `docs/XPN-001-E4B-QUALIFICATION.md` (no API change) |