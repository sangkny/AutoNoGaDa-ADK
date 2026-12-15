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

## E-2026-12-16 — PR #2 finalize (classified metrics)

| Item | Value |
|------|-------|
| Branch tip | _(this checkpoint)_ |
| Frozen cases | **32** python (labels unchanged) |
| Model observed | `google/gemma-4-e4b` · non_e4b=[] |
| SHA mismatches | **[]** (all `sha_match=true`) |
| tokens_estimated_missing | **0** · sum **7915** |
| latency_ms_mean | **9546** |

### Decision breakdown

| Decision | Count |
|----------|------:|
| PASS | 8 |
| FAIL | 7 |
| STATIC_REJECT | 5 |
| UNAVAILABLE | 12 |
| HTTP_ERROR | 0 |

| Metric | Value |
|--------|-------|
| decision_coverage | **0.625** (20/32 decisive) |
| conditional_accuracy | **1.0** (20/20) |
| false_acceptance | **0** |
| false_rejection | **0** |
| unavailable | **12** (excluded from conditional accuracy) |

Artifact: `docs/benchmarks/e4b_llm_gate_latest.json`

### Correction controls (verified in unit tests)

- Stop on `LLM_UNAVAILABLE` (no Fixer call)  
- `max_retries` / wall-clock / token budget / repeated-code  
- FAIL→FIX→PASS + functional `add(10,5)==15`  
- Hash: CRLF + fenced extract → same SHA after `normalize_source_for_hash`

### Suite

**183 passed** (critical + full).
