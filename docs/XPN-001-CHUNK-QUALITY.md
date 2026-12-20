# XPN-001 — Split-review chunk quality (additive `review_meta` fields)

**From:** AutoNoGaDa-ADK (ownership: code-platform)  
**To:** SVG-Project-Completion (PCT) consumer owners / parent-platform  
**Date:** 2026-12-20  
**Action:** Notification only — **no peer-repo edits**, **no gitlink bump**, **no auto-merge**. PR stays open until Owner approval.

## Intent (one paragraph)

`POST /api/v1/pipeline/review` keeps every required request/response field unchanged. Split review (inputs larger than the loaded LM Studio context) now packs whole files into as few chunks as fit the budget, cuts an oversized Python file only at top-level `def`/`class` boundaries (each part carries a file overview and a "part of a file" instruction), trims a task context larger than 25% of the input budget (head + tail, flagged), merges chunk verdicts with *confirmed FAIL > undecidable > PASS*, and re-asks one conflicting chunk once with a verdict-only prompt. Multi-file code bundles (≥ 2 `# --- file: … ---` markers) now get the same 2048 completion floor as YAML/Markdown, because E4B otherwise exhausts 1024 tokens on reasoning and returns no VERDICT line. Fail-closed rules are unchanged: PASS still needs text and `json_schema` to agree; no-verdict is never PASS; the `VERDICT:` parser is not relaxed. Local LM Studio E4B only.

## Consumer impact

| Item | Change |
|------|--------|
| Request | Unchanged |
| Response required fields | Unchanged |
| `review_meta` (optional, additive) | `context_trimmed`, `window_splits`, `fragmented_files`, `chunk_conflicts_initial`, `chunk_conflicts_resolved`; per chunk: `files`, `fragment`, `tokens_estimated`, `tokens_input`, `conflict_initial`, `conflict_resolved`, `context_exceeded` |
| `review_meta.split` | Same values (`none`/`file`/`section`/`file+section`); `file` now means "files packed into several chunks" |
| Chunk ids | Now `first_file+N` or `file#part` instead of one id per file |
| Merge | Any confirmed FAIL chunk → `FAIL` even if another chunk is undecidable (previously `LLM_UNAVAILABLE`); PASS only if every chunk is a decisive PASS |
| Completion budget | Multi-file code bundles: `max_tokens ≥ 2048` (was 1024) |
| Breaking? | No (additive); behaviour change: fewer `LLM_UNAVAILABLE` on bundles, more completed verdicts |

## Ask of SVG-PCT

1. Ignore unknown `review_meta` keys if unused.  
2. Keep running the local pytest/openapi/fixtures gates (`PCT_REVIEW_LOCAL_GATES`): the E4B review is **not** a reliable bug detector (see `docs/benchmarks/chunk_quality_report.md`); a completed `PASS` is not proof of correctness.  
3. Do not edit ADK or bump parent gitlinks from the Toolkit.
