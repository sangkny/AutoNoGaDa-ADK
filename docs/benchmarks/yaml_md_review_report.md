# YAML/Markdown review VERDICT reliability

**Date:** 2026-12-19  
**Branch:** `feat/yaml-md-verdict-reliability`  
**Pack:** `fixtures/golden_yaml_md_review_v1.json` (22 cases × 3 repeats = 66)  
**Runtime:** host `http://127.0.0.1:8002` → local LM Studio `google/gemma-4-e4b` only  
**Provider check (after):** 66/66 `provider=local` · model `google/gemma-4-e4b`  
**Paid providers:** NOT_RUN (CREDIT_FIRST skipped unknown/manual credit)

Parser is unchanged (`_VERDICT_LINE_RE`). PASS still requires dual agree. Conflict stays fail-closed.

## Before / after

| Metric | Baseline | After |
|--------|----------|-------|
| VERDICT parse success | 0.9697 (64/66) | **1.0000 (66/66)** |
| Label match (decisive API verdict == expect) | 0.6061 (40/66) | **0.9697 (64/66)** |
| `finish_reason=length` | 0.0000 | 0.0000 |
| Expected FAIL cases with API PASS | 0 | **0** |
| `LLM_UNAVAILABLE` | 9/66 | 2/66 |
| Expected PASS cases with API PASS | 0/24 | 24/24 |

Baseline parse already cleared 95%, but YAML/Markdown documents were reviewed with Python prompts (` ```python ` fence + Python policy). Valid OpenAPI/architecture artifacts never received `passed=true`. Two reviews lacked a parsable last VERDICT line (`dual_none`).

## Cause classification

| Cause | Baseline | After |
|-------|----------|-------|
| missing_final_verdict_line | 2 | 0 |
| truncated_length | 0 | 0 |
| fence_or_markdown_broke_final_line | 0 observed | 0 |
| language prompt absence (Python policy on YAML/MD) | dominant: 0 PASS on valid docs; 7 dual_conflict | prompts/language isolation applied |
| body VERDICT string treated as review verdict | not observed as API PASS on trap docs | source standalone VERDICT lines redacted + document markers |
| dual_conflict (fail-closed, not PASS) | 7 | 2 (`md_unclosed_fence` repeats 1 and 3) |
| dual_none | 2 | 0 |

Baseline parse misses: `yaml_openapi_ok` repeat 1, `yaml_valid_with_verdict_in_comment` repeat 1.

After label misses: `md_unclosed_fence` repeats 1 and 3 — text/json conflict → `LLM_UNAVAILABLE` (not PASS). Repeat 2 was decisive FAIL and matched.

`verdict_requery` was unused on the after pack (every first text completion already had a parsable VERDICT line). The one-shot requery path remains for missing last lines.

## What changed

- YAML/Markdown-specific review instructions and document markers (not a Python fence).
- Document `max_tokens` floor 2048; long document/context clipped head+tail.
- One verdict-only requery when the text mode lacks a last VERDICT line; recorded in optional `review_meta`.
- YAML/Markdown LLM preview redacts standalone `VERDICT: PASS|FAIL` source lines.
- `_VERDICT_LINE_RE` not relaxed. Missing VERDICT is not default PASS. Source body is not parsed as the review verdict. Text/json conflict is not resolved as PASS.

## Measurement notes

- Baseline artifact: `docs/benchmarks/yaml_md_review_baseline.json`
- After artifact: `docs/benchmarks/yaml_md_review_after.json`
- Script: `scripts/run_yaml_md_review_benchmark.py`
- An earlier after attempt overlapped full Docker pytest and produced HTTP 500s plus one stochastic FAIL→PASS on `yaml_syntax_bad_indent`. That contaminated file was discarded and the after pack was re-run alone. Official after numbers are the isolated re-run above.
- Docker pytest after the code + prompt tighten: **250 passed** (full `tests/`).

## Remaining risk

- Dual-mode conflict on borderline Markdown (unclosed fence) can still yield `LLM_UNAVAILABLE` instead of FAIL.
- JSON mode can still disagree with text on malformed YAML; reconcile stays fail-closed.
- Toolkit recovery from prose is a consumer behavior; ADK still does not invent PASS.
- Stochastic E4B outputs; 3× pack is evidence, not a proof for every document.
- `adk_deferred_llm_jobs` missing-table recovery tick is a pre-existing runtime limitation (NOT_RUN for this change).
