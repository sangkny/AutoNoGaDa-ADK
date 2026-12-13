# REVIEW_FIX — POST /api/v1/pipeline/review fail-closed (Track B)

**Branch:** `fix/review-fail-closed`  
**Date:** 2026-12-13 (PR #1 follow-up)  
**Evidence ref:** SVG toolkit smoke E-68fcf9be508e; PR #1 review findings on head `f86717d`

## Root cause (original Fact 4)

`ReviewerAgent` lives in **shared-libraries** (`agents/reviewer.py`), mounted into ADK via compose `PYTHONPATH`.

1. `_parse_review()` defaults `passed = True` on empty / non-VERDICT completions.  
2. ADK returned `passed: review_out.passed` only (ontology ignored for the HTTP field).  
3. `CodeAnalyzer` swallowed `SyntaxError`.  
4. String `generated` skips Reviewer’s dict ontology path.  
5. Client: `LLMClient` → `LocalProvider`; `LOCAL_BASE_URL=host.docker.internal:1234/v1` (port SSOT **1234**).

## PR #1 review findings (fail-open residuals)

| # | Finding | Status |
|---|---------|--------|
| 1 | `parse_llm_verdict` took the **first** `VERDICT:` match; instruction echo `"end with VERDICT: PASS or VERDICT: FAIL"` could yield PASS before a final `VERDICT: FAIL` | **Fixed** — last explicit line only |
| 2 | `_VERDICT_CONCLUSION_RE` accepted conditional prose (`verdict must be PASS`) | **Removed** |
| 3 | `review_code()` wrote `os.environ` (`REVIEWER_RESPONSE_MAX_TOKENS`, `LOCAL_HEAVY_MODEL`) every request | **Removed** — Settings + chat wrapper only |
| 4 | shared-libraries `LocalProvider` `98a173b` (reasoning_content fallback) — peer edit, XPN-001 | **Not pushed**; ADK fail-closed without it; see below |
| 5 | Golden pack had only 4 scored cases | **Expanded** to ≥10 labeled cases (v1.1) |

## Decision (B)

**Fail-closed via HTTP 200 body:** `passed=false` and `feedback` starts with `LLM_UNAVAILABLE:` when LLM is unused, errors, times out, returns empty content, is reasoning-only, is truncated (`finish_reason=length`), or has no **explicit final** `VERDICT:` line.

## Changes (follow-up)

| Area | Change |
|------|--------|
| `services/review_static.py` | Explicit-line regex; **last** match wins; remove conclusion fallback; `assess_llm_completion` for reasoning-only / truncated |
| `services/pipeline_runner.py` | No `os.environ` writes; Settings-driven max_tokens / optional model via `llm.chat` wrapper; ask for VERDICT as final answer line |
| `config.py` | `review_response_max_tokens` ← `REVIEWER_RESPONSE_MAX_TOKENS` / `ADK_REVIEW_MAX_TOKENS` (default 1024); `review_model` ← `ADK_REVIEW_MODEL` (empty = provider HEAVY as operator configured) |
| `fixtures/golden_review_labels_v1.json` | v1.1 — six adversarial cases added |
| tests | Echo→FAIL, conditional→UNAVAILABLE, reasoning/truncated→UNAVAILABLE, last-line wins, environ unchanged |

## Finding 4 — shared-libraries `98a173b` (XPN-001)

**Commit:** `98a173b` `fix(local): fall back to reasoning_content when chat content empty`  
**Branch:** `shared-libraries` `main` — **ahead of `origin/main` by 1; not pushed** (do not push).

**What changed:** When OpenAI-compatible `message.content` is empty, `LocalProvider.chat` copied `reasoning_content` into the returned `LLMResponse.content`.

**Who imports `LocalProvider` (read-only grep of `projects/`):**

- `shared-libraries` itself (`llm/client.py`, agents, scripts)  
- **AutoNoGaDa-ADK** (compose `PYTHONPATH=/app/shared-libraries`) — generate / review / fix / knowledge / polyglot / svg  
- **CoOps-Platform** (same compose mount pattern)  
- **MEDI-IOT-EyeCare** (vendored / `sl-ci` / `shared-libraries` copies and `LLMClient` consumers)  
- **eyecare-platform** (`eyecare-api` llm_gateway path via shared stack)

**Risk:** Reasoning traces can leak into any consumer that trusts `LLMResponse.content` (generate/fix outputs, not only review). Silent behaviour change across peers without owner approval.

**Recommendation (XPN-001):**

1. **Do not push `98a173b`.** Prefer `git reset` on the unpushed commit to match `origin/main`, or gate any future fallback behind an **opt-in** flag that only the ADK review path would set after owner approval.  
2. Record intent here; notify parent-platform / shared-libraries owner — **no auto-merge, no further peer edits from this task.**  
3. ADK remains fail-closed **without** `98a173b`: empty `content` → empty `llm_review` → `LLM_UNAVAILABLE:` (never PASS).

## Security notes

- Auth / credentials unchanged. Dev lab token still used for local smoke only.

## Configuration (operators)

| Env | Default | Meaning |
|-----|---------|---------|
| `REVIEWER_RESPONSE_MAX_TOKENS` / `ADK_REVIEW_MAX_TOKENS` | `1024` | Review completion budget (Settings → chat wrapper) |
| `ADK_REVIEW_MODEL` | empty | If set, exact LM Studio id for review only; else `LOCAL_HEAVY_MODEL` / provider HEAVY |
| `LOCAL_BASE_URL` | compose `http://host.docker.internal:1234/v1` | LM Studio only for local |
| `LLM_PROVIDER` | `local` | Must stay `local` for this track |

## Before / after smoke

| Case | Before (E-68fcf9be / early PR #1) | After (follow-up) |
|------|----------------------------------|-------------------|
| Instruction echo + final FAIL | Could parse PASS | **FAIL** (last explicit line) |
| Conditional “verdict must be PASS” | Could PASS | **LLM_UNAVAILABLE** |
| Broken syntax | passed=true historically | **passed=false**, static line/col |
| Good typed add | mixed | **passed=true**, `verdict=PASS`, `llm_used=true` (local HEAVY) |
| Wrong LM Studio URL | empty PASS risk | **passed=false**, `LLM_UNAVAILABLE:` |
| `os.environ` during review | mutated | **unchanged** |

## Golden review_accuracy

`GET /api/v1/pipeline/evidence/accuracy` (evaluator=`local_fixture`; deterministic — not the LLM gate):

| Metric | Value |
|--------|-------|
| review_accuracy | **0.9** |
| labeled_cases | **10** (ts_sandbox_required skipped while sandbox URL present) |
| correct_cases | **9** |
| pack_id | golden_review_labels_v1 (v1.1) |
| Note | `py_adv_wrong_logic` human-labeled expect_passed=false; local_fixture cannot detect wrong logic → intentional miss |

### Live smoke (follow-up, local LM Studio only)

| Case | Result |
|------|--------|
| typed `add` | passed=true, verdict=PASS, llm_used=true, model=`google/gemma-4-e4b` (operator HEAVY; final line `VERDICT: PASS`) |
| broken syntax | passed=false, static_errors line/col, llm_used=false |
| wrong URL `:9/v1` | passed=false, `LLM_UNAVAILABLE: Connection error.` |
