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
