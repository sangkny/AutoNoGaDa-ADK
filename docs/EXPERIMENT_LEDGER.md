# Experiment Ledger — AutoNoGaDa-ADK

Evidence-only. No fabricated scores. Local LM Studio (port **1234** SSOT).  
shared-libraries pin: **`efa81f0`** (no peer edits).

## E-2026-12-14 — Pre-merge PR #1 real reviewer (10 cases)

| Item | Value |
|------|-------|
| ADK | `64951a1` → merged `a4d2285` |
| LLM-gate accuracy | **0.9** (9/10) |
| Miss | `py_adv_instruction_echo` → `LLM_UNAVAILABLE` |
| max_tokens | 1024 without reasoning fallback |

## E-2026-12-15 — Correction workflow + 30+ E4B gate

| Item | Value |
|------|-------|
| Branch | `feat/review-correction-workflow` |
| Pack | `golden_review_labels_v1` **v1.2** · **33** cases (32 python scored) |
| Model | `google/gemma-4-e4b` (operator HEAVY) |
| Artifact | `docs/benchmarks/e4b_llm_gate_latest.json` |

### LLM-gate metrics (32 python cases)

| Metric | Value |
|--------|-------|
| accuracy | **0.9375** (30/32) |
| false_acceptance | **0** |
| false_rejection | **0** |
| unavailable | **4** |
| latency_ms_mean | **10513** |
| misses | `py_identity_ok`, `py_echo_verdict_comment` (both `LLM_UNAVAILABLE` on expect-PASS) |

Instruction-echo case `py_adv_instruction_echo` now **correct** after sanitize (was the 10-case miss).

### SHA / token binding (post-restart sample)

| Call | Result |
|------|--------|
| `POST /review` typed add | passed=true · `code_sha256=b414e3e8…` = `artifact_hash` · tokens_est=355 (in=97, out=258) · 11780 ms |
| `POST /correct` wrong-logic add | success=false within bound · reviews=3 · fixes=2 · init≠final SHA · 57499 ms |

Bounded loop verified (retries + SHA change). Fixer did not reach PASS on wrong-logic within 2 fixes — recorded as-is.

### Migration

Full suite **173 passed** including updated `test_migration_adk009` (adk010 head).
