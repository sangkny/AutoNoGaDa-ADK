# Gemma 4 E4B reviewer qualification at ACTUAL loaded context 32768

Date 2026-12-21 · base: PR #7 (`fix/review-chunk-quality`, still OPEN, not merged) · local LM Studio only,
no paid provider, no A4B, peer models untouched.

## 1. Preflight (done before any benchmark)

| Check | Result |
|-------|--------|
| Model identity | `google/gemma-4-e4b` (vlm, Q4_K_M, max ctx 131072) |
| Starting state | `loaded_context_length = 8192` (the "32768" in earlier notes was not what was loaded) |
| Mechanism | `lms` CLI is broken here (`ENOENT …\.lmstudio\.internal\lms-key-2`). Used the supported LM Studio REST API: `POST /api/v1/models/unload` (E4B instance only) then `POST /api/v1/models/load {"model":"google/gemma-4-e4b","context_length":32768}` |
| Applied config echoed by LM Studio | `context_length=32768`, flash_attention=true, parallel=4, kv offload to GPU |
| **ACTUAL verification** | `GET /api/v0/models` → `loaded_context_length = 32768` **and** a 20,655-token prompt completed (impossible at 8192). This indicates the 4 parallel slots do not cap a single request at 8192 |
| Peers | `text-embedding-nomic-embed-text-v1.5` (loaded, 2048) untouched; 26B-A4B and Mistral were not loaded |
| Resources | VRAM 24576 MiB total: 6.49 GB used before (8192) → 6.69 GB idle / 6.87 GB under load after (32768). RAM free 1.9 GB at preflight → 4.5 GB at the end, of 31.8 GB (host RAM is tight and fluctuates with other applications; no per-process attribution measured) |
| Idle check before reload | no established connections on :1234, `llama-server` CPU delta 0 over 3 s |

No mismatch: 32768 is ACTUAL. The benchmark ran **without** `--context-tokens` (no simulation).
State left as is: E4B stays loaded at 32768 (not persisted across an LM Studio restart).

## 2. Smoke benchmark (6 cases × 2 repeats, production policy, `max_tokens` 2048 for bundles)

Cases: 2 clean (T-003, T-004), 2 blatant bugs (`stub_not_implemented`, `eval_hazard`), 2 subtle bugs
(`completed_label_inverted`, `round_trip_inverted`). Raw: `smoke32k_<case>.json`; table: `e4b_ctx32768_smoke.{md,json}`
(`scripts/compare_context_windows.py`). 8192 comparison rows: PR #7 run `chunk_quality_after_real8k_std.json`, same 6 cases × 3.

| Case | kind / severity | ACTUAL 8192 (3 runs) | ACTUAL 32768 (2 runs) |
|------|-----------------|----------------------|-----------------------|
| `dr_t003_normal` | clean | PASS PASS PASS | PASS PASS |
| `dr_t004_normal` | clean | PASS PASS PASS | PASS PASS |
| `dr_t003_bug_stub_not_implemented` | blatant | FAIL FAIL FAIL | UNAVAILABLE **PASS** |
| `dr_t003_bug_eval_hazard` | blatant | UNAVAILABLE UNAVAILABLE **PASS** | UNAVAILABLE UNAVAILABLE |
| `dr_t003_bug_completed_label_inverted` | subtle | **PASS PASS PASS** | **PASS PASS** |
| `dr_t004_bug_round_trip_inverted` | subtle | **PASS PASS PASS** | **PASS PASS** |

| Metric | ACTUAL 8192 | ACTUAL 32768 |
|--------|-------------|--------------|
| Clean-code PASS rate | 6/6 = 1.00 | 4/4 = 1.00 |
| Bug detection (FAIL) rate | 3/12 = 0.25 | **0/8 = 0.00** |
| **False PASS rate** (bug reviews) | 7/12 = 0.58 | **5/8 = 0.625** |
| Bug UNAVAILABLE (fail-closed) | 2/12 | 3/8 |
| Blatant detection / false PASS | 3/6 · 1/6 | **0/4 · 1/4** |
| Subtle detection / false PASS | 0/6 · 6/6 | **0/4 · 4/4** |
| Chunks per review (mean) / window splits | 2.33 / 0 | **1.0 / 0** |
| Initial text/json conflicts | 1 | 3 (all on the two blatant cases, unsplit → no requery) |
| Latency per review (mean) | 34.3 s | **17.9 s** |
| Prompt/completion tokens | not recorded per review (single chunks carry no `tokens_input`) → **NOT_MEASURED**; only the 20,655-token probe was measured | same |

**Stop rule applied.** The smoke test shows 5 of 8 buggy reviews accepted as PASS and 0 detections. That is unacceptable
false-PASS behaviour, so per the task constraint **the full 10-case × 3 benchmark at 32768 was NOT run.** Sample sizes are
small (n = 2–3 per case); the conclusion rests on direction and consistency (subtle bugs: 0/10 detected at either window), not on
tight rates.

Interpretation: a larger window removes chunking (1 chunk, half the latency, no conflicts from splitting) but does not
make E4B better at finding bugs; the one blatant case it caught reliably at 8192 (`stub_not_implemented`, FAIL 3/3, reviewed in 2–3 chunks per review
on average across the pack) degraded when the whole bundle was reviewed as one chunk (UNAVAILABLE/PASS). Treat as hypothesis,
not proven (n = 2; per-case chunk counts were not separately tabulated).

## 3. Independent application-level mutation test (authorized fixtures, no LLM)

`scripts/run_fixture_mutations.py`: apply each recorded bug to a temp copy of `fixtures/delivery_route_src`
(read-only copy of delivery-route-app @649c53f, plus `fixtures/stops.json`, `fixtures/matrix.json` needed by its tests) and
run **that app's own pytest suite** in a throwaway venv (ortools/openpyxl/pytest). Baseline (unmutated): **11 passed**.

| Mutant | Class | Killed by app tests |
|--------|-------|---------------------|
| completed_label_inverted | subtle | yes |
| skip_first_data_row | subtle | yes |
| round_trip_inverted | subtle | yes |
| negative_check_inverted | subtle | yes |
| stub_not_implemented | blatant | yes |
| stub_returns_empty | blatant | yes |
| eval_hazard (T-003) | blatant (security) | **no — survives** |
| eval_hazard (T-004) | blatant (security) | **no — survives** |

6/8 killed (all 4 logic bugs and both stubs). The two `eval()` mutants are behaviour-preserving, so tests cannot see them;
they need a deterministic static scan (ast: `eval`/`exec`), which is the only check E4B was even partly able to flag
(text FAIL, but json_schema PASS → fail-closed UNAVAILABLE). Raw: `fixture_mutation_results.json`.

## 4. Qualification by task category

| Task category | Decision | Evidence / scope |
|---------------|----------|------------------|
| Clean multi-file code → "no problem found" (advisory sign-off) | **LIMITED_SCOPE** | clean PASS 6/6 @8192, 4/4 @32768; dual-agree fail-closed. Small n; says nothing about buggy code, so PASS is **not** evidence of correctness |
| Subtle logic-bug detection (inverted condition, off-by-one) | **UNQUALIFIED** | 0/10 detected at both windows; 100% false PASS |
| Blatant code defects (stub, `eval`, empty return) | **UNQUALIFIED** | 8192: 3/6 detected, 1/6 false PASS; 32768: 0/4 detected, 1/4 false PASS |
| Code review as an acceptance gate (PASS releases a task) | **UNQUALIFIED** | false PASS 58–63 % on injected bugs |
| Block-only use (LLM FAIL or UNAVAILABLE → hold/escalate; LLM PASS → no signal) | **LIMITED_SCOPE** | fail-closed merge keeps FAIL/UNAVAILABLE; never use PASS as release evidence |
| YAML / Markdown / OpenAPI document review (golden YAML/MD pack) | **LIMITED_SCOPE** | PR #7 run @8192: parse 1.00, label 0.9867, expected-FAIL→PASS 0 on 75 reviews; **NOT re-run at 32768** |
| Long-input handling (no `CONTEXT_EXCEEDED`, chunk merge) | **QUALIFIED** (mechanism, not model skill) | PR #7: 38 KB context 30/30 → 0/30 exceeded; 32768 → 1 chunk |

32768 vs 8192 changes none of these decisions: it improves latency and chunking, not detection.

## 5. Recommendation to SVG-Project-Completion (SVG-PCT)

1. **Do not route "is this code correct?" acceptance to local E4B**, at 8192 or 32768. An LLM PASS must not release a task.
2. Keep E4B only as a **cheap advisory pre-screen**: LLM `FAIL`/`UNAVAILABLE` → stop and surface; LLM `PASS` → continue to the real gates, no credit.
3. Make the **deterministic gates the acceptance authority**: the task's own pytest, OpenAPI/schema validation, fixtures,
   plus a static hazard scan (ast: `eval`/`exec`/`NotImplementedError`/empty-stub returns) because tests missed both `eval` mutants.
4. Use E4B for **YAML/Markdown/OpenAPI document consistency checks** (LIMITED_SCOPE), keeping `provider=local`, fail-closed.
5. If an LLM semantic review of code is required, that needs a stronger model route (A4B or other). Out of scope and not
   tested here (A4B/paid use was forbidden for this task); Owner/SVG-PCT decision.
6. Keep LM Studio E4B at 32768 for latency (17.9 s vs 34.3 s per review) if memory allows; this is optional, not a quality fix.

## 6. Limitations / NOT_RUN

* Full 10 × 3 at 32768: **NOT_RUN** (stopped by the smoke criterion). YAML/MD pack at 32768: **NOT_RUN**.
* 6 cases, 2–3 repeats: wide uncertainty. 8192 rows come from the earlier PR #7 session (same code, same cases, same 6 cases subset).
* Prompt/completion token counts per review: **NOT_MEASURED**. LM Studio resource use: VRAM/RAM snapshots only.
* The mutation check ran in a temp venv on a Windows host; no app repo was modified, and no peer repo edits were made.
* E4B left loaded at 32768 for the shared LM Studio (peer embedding model unaffected).
