# YAML/Markdown review VERDICT + context reliability

**Date:** 2026-12-19  
**Branch:** `feat/yaml-md-verdict-reliability`  
**Runtime:** host `http://127.0.0.1:8002` → local LM Studio `google/gemma-4-e4b` only  
**Loaded context (confirmed):** `GET /api/v0/models` · `google/gemma-4-e4b` · `state=loaded` · `loaded_context_length=32768`  
**Paid providers:** NOT_RUN

Parser `_VERDICT_LINE_RE` is unchanged. PASS still requires dual agree on each chunk. Chunk merge: all PASS → PASS; any FAIL → FAIL; any undecidable → `LLM_UNAVAILABLE`.

## VERDICT golden (22 cases × 3)

| Metric | Baseline | After (first fix) |
|--------|----------|-------------------|
| VERDICT parse success | 0.9697 (64/66) | 1.0000 (66/66) |
| Label match | 0.6061 (40/66) | 0.9697 (64/66) |
| `finish_reason=length` | 0.0000 | 0.0000 |
| Expected FAIL cases with API PASS | 0 | 0 |

Baseline causes: missing final VERDICT line (2); Python prompts on YAML/MD (valid docs never PASSed); dual_conflict (7). Length truncation was 0. Body VERDICT traps did not produce API PASS.

## Long-document / context baseline (before split)

Current clip-to-16k path on the new long cases, 3×3 = 9 reviews. Artifact: `docs/benchmarks/yaml_md_review_context_baseline.json`.

| Metric | Pre-split long baseline |
|--------|-------------------------|
| VERDICT parse success | 1.0000 (9/9) |
| Label match | 0.3333 (3/9) |
| `finish_reason=length` | 0.0000 |
| `CONTEXT_EXCEEDED` | 0 (clip hid overflow by dropping the middle) |
| `yaml_openapi_long_900` | FAIL/unavailable 3/3 (`input_truncated=true`, dual_conflict) |
| `md_architecture_ko_300` | PASS 3/3 but `input_truncated=true` |
| `doc_combined_long_yaml_md` | not PASS 3/3 (`input_truncated=true`) |

The 2026-12-19 T-001 incident (970-line YAML + 308-line Markdown → LM Studio `Context size has been exceeded.` → toolkit NOT_RUN) is the overflow class this split path addresses. Pre-split ADK avoided that error only by truncating, which made long OpenAPI look incomplete.

## After split (25 cases × 3 = 75)

Artifact: `docs/benchmarks/yaml_md_review_after.json`. Provider 75/75 `local`.

| Metric | After |
|--------|-------|
| VERDICT parse success | **1.0000 (75/75)** |
| Label match | **0.9867 (74/75)** |
| `finish_reason=length` | 0.0000 |
| `CONTEXT_EXCEEDED` | **0** |
| Expected FAIL cases with API PASS | **0** |
| Long YAML 1446 lines | PASS 3/3 · `chunk_count=1` (fits loaded 32768) |
| Korean Markdown 881 lines | PASS 3/3 · `chunk_count=1` (fits loaded 32768) |
| Combined YAML+MD toolkit markers | PASS 3/3 · `chunk_count=2` · `split=file` |

One label miss: `yaml_syntax_bad_indent` repeat 2 — dual_conflict → `LLM_UNAVAILABLE`, not PASS.

Section split is covered by unit tests with a forced small budget. Live 32k context did not require section split for the single long YAML/MD files.

Docker pytest after this revision: **255 passed**.

## Cause classification (this revision)

| Cause | Pre-split long / original baseline | After |
|-------|-------------------------------------|-------|
| missing_final_verdict_line | 2 / 66 original | 0 / 75 |
| truncated_length | 0 | 0 |
| silent input clip on long docs | 9 / 9 long baseline | 0 (split or full send) |
| CONTEXT_EXCEEDED | 0 after clip; T-001 live overflow | 0 |
| language prompt absence | original YAML/MD PASS 0 | document prompts |
| body VERDICT confusion | trap FAIL PASS 0 | isolation + redaction |
| dual_conflict | original 7; long YAML 3 | 1 (`yaml_syntax_bad_indent` r2) |

## Remaining risk

- Token estimate can still undershoot; overflow then falls back to split when loaded context is known, else `LLM_UNAVAILABLE: CONTEXT_EXCEEDED`.
- Dual conflict on malformed YAML stays fail-closed.
- Unknown context length is not guessed; without `LOCAL_LLM_REVIEW_CONTEXT_TOKENS` the request is sent once.
- Stochastic E4B output; 3× pack is evidence, not a proof for every artifact.
