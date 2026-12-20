# Split-review chunk quality — before / after (`fix/review-chunk-quality`)

Local LM Studio **E4B only** (`google/gemma-4-e4b`), no paid provider, port 8002 unchanged, no A4B.
"Before" = `main` @ `f754dce` (run from a read-only `git worktree`), "after" = this branch.
Raw data: `chunk_quality_{before,after}_*.json`, merged table: `chunk_quality_summary.md|json`,
estimator evidence: `token_estimate_calibration.json`, YAML/MD regression:
`yaml_md_review_after_chunkfix.json`.

## Runtime fact that shapes the numbers

LM Studio now reports **`loaded_context_length = 8192`** for E4B (`/api/v0/models`; the PR #6 ledger recorded 32768).
I did not reload the model. Therefore:

* **8192 = real** runs (what production sees right now).
* **32768 = simulated**: only the resolver result is patched (`--context-tokens 32768`); the real model keeps 8192, so
  the simulated runs only use inputs that really fit (short task context). The 32768 planner claims are also checked
  **offline** (below). Real 32768 was **NOT_RUN**.

## Method

* Pack `fixtures/golden_delivery_route_review_v1.json` (built by `scripts/build_delivery_route_golden.py`):
  T-003 (`delivery_route/__init__.py`, `excel_io.py`, `pytest.ini`, `tests/conftest.py`, `tests/test_excel.py`) and
  T-004 (`BLOCKED.md`, `__init__.py`, `optimizer.py`, `requirements.txt`, `tests/test_optimizer.py`) in toolkit format
  (`# --- file: … ---`, label `python (multiple files, …): …`), read-only copies from `delivery-route-app`
  `feat/delivery-mvp` @ `649c53f`. 2 normal cases (expected PASS) + 8 bug variants (expected FAIL):
  4 **subtle** logic bugs (inverted label, skipped first row, inverted round-trip leg, inverted negative check) and
  4 **blatant** ones (`NotImplementedError` stub, `eval()` hazard ×2, early `return RouteResult([], 0, True)`).
* `scripts/run_chunk_quality_benchmark.py` runs inside the API container through the same path as the API
  (`sanitize` → `routed_dual_review` LOCAL_ONLY → `dual_review_code`), 3 repeats per case.
  Before-rows were produced with `max_tokens=1024` (the production value then); after-rows with the production policy
  (see finding G) and, in a separate arm, forced to 1024.
* Context variants: *short* = the toolkit task prompt only; *long* = prompt + `docs/architecture.md` + `api/openapi.yaml`
  (38 KB; the toolkit now caps context at 12000 chars, ADK must defend itself anyway).

## Results

### 8192 window (real) + short context — the production case today

| metric | before | after |
|--------|--------|-------|
| reviews / cases | 30 / 10 | 30 / 10 |
| chunks per review (mean, max) | 10.0 (13) | **2.5 (3)** |
| chunks reviewed (total) | 300 | 75 |
| line-window splits | 15 | **0** |
| chunk conflicts (conflicts / chunk) | 30 (0.100) | **3 (0.040)** |
| normal PASS ratio (3 runs) | 0.000 | **1.000** |
| normal UNAVAILABLE ratio | 0.833 | 0.000 |
| label match rate | 0.033 | 0.300 |
| bug FAIL ratio — all / blatant / subtle | 0.042 / 0.083 / 0.000 | 0.125 / 0.250 / 0.000 |
| **bug variants accepted as PASS** | 3 | **17** |
| elapsed per review | 85.3 s | **36.7 s** |

### 8192 window (real) + 38 KB context

| metric | before | after |
|--------|--------|-------|
| chunks per review (mean, max) | 63.1 (81) | **3.5 (4)** |
| line-window splits | 585 | **0** |
| `CONTEXT_EXCEEDED` reviews | **30 / 30** | **0 / 30** |
| context trimmed | n/a | yes (`context_trimmed=true`) |
| chunk conflicts → resolved by chunk requery | 0 | 6 → **5** |
| normal PASS ratio | 0.000 | 1.000 |
| bug FAIL ratio — all / blatant / subtle | 0 / 0 / 0 | 0.208 / 0.417 / 0.000 |
| bug variants accepted as PASS | 0 | 18 |
| elapsed per review | 9.6 s (fails fast) | 44.8 s |

### 32768 window (simulated) + short context

| metric | before | after |
|--------|--------|-------|
| chunks per review / line-window splits | 1 / 0 | 1 / 0 |
| normal PASS ratio | 0.167 | **1.000** |
| normal UNAVAILABLE ratio | 0.833 | 0.000 |
| bug FAIL ratio — all / blatant / subtle | 0.125 / 0.25 / 0 | 0.125 / 0.25 / 0 |
| bug variants accepted as PASS | 3 | **17** |
| elapsed per review | 22.0 s | 24.1 s |
| chunk conflicts (rate) | 2 (0.067) | 4 (0.133) |

### Offline planner check at the real 32768 budget (no LLM)

`input_token_budget(32768, 2048) = 25724` (unchanged), `(32768, 1024) = 26748`. `plan_review_chunks_ex` on the two
normal bundles: **T-003 → 1 chunk (est 6.5k tokens), T-004 → 1 chunk (est 5.9k)**, 0 line-window splits (required: ≤ 2, 0).
At the real 8192 window the same bundles pack into **2 chunks each**, 0 line-window splits
(`tests/test_review_chunk_quality.py::test_delivery_route_inputs_fit_two_chunks_without_line_windows`).

### Isolating chunking from the token floor (8192 real, `max_tokens` forced 1024, after code)

chunks 2.0, window splits 0, conflicts 0, normal PASS **0.333** (UNAVAILABLE 0.667: text mode hits
`finish_reason=length`), bug accepted as PASS 8. So the chunk changes alone fix the structure (chunk count, windows,
conflicts, elapsed) but not the missing-VERDICT problem — that is finding G.

### Existing YAML/Markdown golden pack (`golden_yaml_md_review_v1`, 25 cases × 3, via the API, real 8192)

parse **1.0000** (≥ 0.95), label **0.9867**, `finish_reason=length` 0, `CONTEXT_EXCEEDED` **0**, expected-FAIL cases
accepted as PASS **0**, provider `local` 75/75. Long cases now split into 4 / 5 / 9 chunks (`yaml_openapi_long_900`,
`md_architecture_ko_300`, `doc_combined_long_yaml_md`) and still PASS 3/3. An intermediate run (before the YAML
packing fix below) gave label 0.92 with the two long YAML cases FAIL 3/3 — it was discarded, not hidden.

## Token estimate calibration (D)

Method (`scripts/measure_token_estimate.py`): `usage.prompt_tokens(sample) − usage.prompt_tokens(empty body)` vs
`estimate_review_tokens(sample)`, real review prompt, `max_tokens=1`, 10 samples (≤ 5.2k tokens each).

| class | samples | est / actual (total) | min – max |
|-------|---------|----------------------|-----------|
| Python with Korean comments | 4 | **1.062** | 1.000 – 1.095 |
| YAML (ASCII) | 3 | 1.299 | 1.269 – 1.335 |
| Korean Markdown | 3 | 1.261 | **0.937** – 1.384 |

Least squares: 0.278 token / ASCII char (3.6 chars per token), 0.749 token / non-ASCII char. Fixed template cost
365–427 tokens (constant `PROMPT_OVERHEAD_TOKENS=900`, > 2× margin). Whole T-003 prompt: estimate ≈ 6.5k vs
`prompt_tokens` 6405 (incl. template).

**Conclusion:** over-estimation is *not large* (≤ 1.4×, ≈ 1.06× for Python) and one sample is *under*-estimated (0.937),
so **no correction was applied**. A config knob `LOCAL_LLM_REVIEW_TOKEN_ESTIMATE_SCALE` (default 1.0, range 0.5–3.0)
exists for re-calibration with new measurements; it changes nothing by default.
The 4096-token fixed safety margin was 50 % of an 8192 window; it is now `max(1024, 12.5 % of the window)`
(32768 → 4096 as before, 8192 → 1024). Worst measured under-estimate (6 %) × budget ≈ 315 tokens < 1024 + the 473-token
unused template allowance.

## Findings beyond A–F (reported, not hidden)

1. **G — completion budget (changes behaviour, separate commit).** Single-chunk normal reviews were not PASS in 5/6
   runs (UNAVAILABLE) because E4B spends 946–1021 of 1024 completion tokens on reasoning (`finish_reason=length`, no VERDICT line;
   json mode finishes). Multi-file code bundles (≥ 2 file markers) now use the 2048 floor already used for documents
   (`review_response_max_tokens`). With 2048 the same prompt returned `dual_agree` PASS 2/2 in a diagnostic run.
2. **E4B does not reliably detect bugs, before or after.** Blatant bugs (stub, `eval`) are caught in 25–42 % of reviews,
   subtle logic bugs in 0 %. Before the fix this was hidden by the missing-VERDICT failures (UNAVAILABLE, i.e. accidentally
   fail-closed); now that reviews complete, **more buggy bundles are accepted as PASS (3 → 17 of 24 bug reviews)**. The
   requirement "bug variants must be FAIL" is therefore **NOT met** and cannot be met by chunking. Mitigation stays
   outside this review: the toolkit's local pytest/openapi/fixtures gates (the variants were **not** run against the
   app's own tests here — NOT_RUN — so that they would fail them is an expectation, not evidence).
3. **Pre-existing YAML split defects fixed:** `_split_yaml_sections` stripped the indentation of the first line of each
   section (`  /path:` → `/path:`) and repeated the document header inside a packed chunk, which made E4B FAIL long
   OpenAPI chunks as "repeated root keys". Sections are now `rstrip`ped only and a chunk carries the header once.
4. Single (unsplit) reviews have no conflict requery (spec: chunk only); their conflict rate rose 2 → 4 of 30 because
   text mode now completes instead of returning no verdict.

## Limitations / UNKNOWN / NOT_RUN

* Real 32768-token window: **NOT_RUN** (LM Studio runs E4B at 8192; no reload performed). 32768 results are simulated/offline.
* The delivery-route pack was measured in-process, not over HTTP; the YAML/MD pack was measured over HTTP.
* 3 repeats per case at temperature 0.1: ratios have wide error bars (6 reviews per normal arm).
* Paid providers and A4B: not used. `STRIPE_ENABLED=0` untouched.
* The conflict requery lets a verdict-only text answer replace the original text verdict; PASS still needs the replaced
  text verdict and the `json_schema` verdict to agree (observed: 5 of 6 conflicts resolved in the long-context arm).
