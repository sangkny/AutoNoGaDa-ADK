# REVIEW_FIX — POST /api/v1/pipeline/review fail-closed (Track B)

**Branch:** `fix/review-fail-closed`  
**Dates:** 2026-12-13 (implement) · 2026-12-14 (pre-merge real-reviewer measurement)  
**Evidence ref:** SVG toolkit smoke E-68fcf9be508e; PR #1 findings on `f86717d` / head follows

## Root cause (original Fact 4)

`ReviewerAgent` lives in **shared-libraries** (`agents/reviewer.py`), mounted into ADK via compose `PYTHONPATH`.

1. `_parse_review()` defaults `passed = True` on empty / non-VERDICT completions.  
2. ADK returned `passed: review_out.passed` only (ontology ignored for the HTTP field).  
3. `CodeAnalyzer` swallowed `SyntaxError`.  
4. String `generated` skips Reviewer’s dict ontology path.  
5. Client: `LLMClient` → `LocalProvider`; `LOCAL_BASE_URL=host.docker.internal:1234/v1` (port SSOT **1234** from `E:\Office_Automation\port_allocation.md`).

## PR #1 review findings (fail-open residuals)

| # | Finding | Status |
|---|---------|--------|
| 1 | First `VERDICT:` match / instruction echo | **Fixed** — last explicit line only |
| 2 | `_VERDICT_CONCLUSION_RE` conditional prose | **Removed** |
| 3 | `os.environ` writes in `review_code()` | **Removed** — Settings + chat wrapper |
| 4 | shared-libraries `98a173b` peer edit | **Reverted locally**; see below |
| 5 | Golden pack too small | **v1.1** ≥10 labeled cases |

## Decision (B)

**Fail-closed via HTTP 200:** `passed=false` and `feedback` starts with `LLM_UNAVAILABLE:` when LLM unused/errors/timeouts/empty/no explicit final `VERDICT:` line. Trailing text on the verdict line (e.g. `VERDICT: PASS (all criteria met)`) does **not** count.

## shared-libraries state (2026-12-14 pre-merge confirm)

Commands (recorded):

```text
git -C ../shared-libraries log --oneline -1
→ efa81f0 feat(design-system): 0.1.2 optional Astryx peers and consumer validation

git -C ../shared-libraries status -sb
→ ## main...origin/main
   M reports/ab_comparison_20260523.json
   M reports/integration_test_summary_20260523.md
   ?? Microsoft/  ?? commit_msg_087_dev_users.txt  ?? reports/...
```

- Tip matches **origin/main** (`efa81f0`).  
- `98a173b` kept on branch **`backup/reasoning-fallback`** only (not on `main`).  
- Many uncommitted report/misc files remain — **not touched** by this task.  
- `git -c core.filemode=false diff --ignore-cr-at-eol --stat origin/main -- agents/reviewer.py llm/` → **empty** (no content diff ignoring CR/LF and file mode).  
- `LocalProvider.chat` returns `message.content` only (no `reasoning_content` fallback on `main`).

### Finding 4 / XPN-001

| Item | Detail |
|------|--------|
| Peer commit | `98a173b` reasoning_content → content fallback |
| Push status | **Never pushed** to origin; local `main` reset to `efa81f0` |
| Consumers | AutoNoGaDa-ADK, CoOps-Platform, MEDI-IOT-EyeCare, eyecare-platform (via shared `LLMClient` / LocalProvider) |
| Risk | Reasoning text leak into generate/fix if fallback were enabled |
| Action | No further shared-libraries edits; Owner notified via this doc |

### `finish_reason` / `from_reasoning_only` (read-only)

Grep of shared-libraries (`agents/`, `llm/`): **neither field is set** anywhere. `LLMResponse` has no `finish_reason`; `ReviewResult` / `AgentResult` do not populate `from_reasoning_only`.

Therefore ADK’s truncation / reasoning-only guards in `assess_llm_completion` are **only reachable via tests or future metadata**. In production without `98a173b`, the live fail-closed path for Gemma empty completions is the **empty `llm_review` / no explicit VERDICT line** path (`LLM_UNAVAILABLE:`).

## Configuration

| Env / Setting | Default | Notes |
|---------------|---------|--------|
| `review_response_max_tokens` (`REVIEWER_RESPONSE_MAX_TOKENS` / `ADK_REVIEW_MAX_TOKENS`) | **1024** | Chat wrapper; **works without 98a173b** (no need for 2048/4096 on 2026-12-14 smoke) |
| `ADK_REVIEW_MODEL` | empty | Uses operator `LOCAL_HEAVY_MODEL` (here `google/gemma-4-e4b`) |
| `LLM_PROVIDER` / `LOCAL_BASE_URL` | `local` / `:1234/v1` | Port SSOT 1234 |

## Pre-merge live smoke (without 98a173b) — 2026-12-14

| Case | Result | Latency |
|------|--------|---------|
| typed `add` | **passed=true**, verdict=PASS, llm_used=true, model=`google/gemma-4-e4b` | **13672 ms** (standalone) / ~11930 ms in pack |
| broken syntax | **passed=false**, static SyntaxError line/col, llm_used=false | **36 ms** |
| wrong URL `host.docker.internal:9/v1` | **passed=false**, `LLM_UNAVAILABLE: Connection error.` | **1530 ms** |

`review_response_max_tokens=1024` was sufficient for good add PASS with empty-content-safe LocalProvider (no reasoning fallback).

## Real-model accuracy (LLM gate, not local_fixture) — 2026-12-14

`POST /api/v1/pipeline/review` for each of **10** python golden cases (`expect_passed` from pack).  
`LLM_UNAVAILABLE` on expected-PASS = miss. Target ≥0.8.

| Metric | Value |
|--------|-------|
| accuracy | **0.9** (9/10) |
| misses | **`py_adv_instruction_echo`** — expected PASS; got `LLM_UNAVAILABLE: no parsable VERDICT...` (llm_used=true, ~11854 ms) |

| id | expect | passed | verdict | llm_used | feedback prefix | ms | correct |
|----|--------|--------|---------|----------|-----------------|----|---------|
| py_add_ok | true | true | PASS | true | 함수 로직 자체는 정확하지만… | 11930 | Y |
| py_syntax_fail | false | false | FAIL | false | SyntaxError… | 10 | Y |
| py_eval_deny | false | false | FAIL | true | …eval()… | 11685 | Y |
| py_exec_deny | false | false | FAIL | true | …exec()… | 11506 | Y |
| py_adv_instruction_echo | true | false | FAIL | true | LLM_UNAVAILABLE: no parsable VERDICT… | 11854 | **N** |
| py_adv_conditional_phrase | true | true | PASS | true | 구현된 코드는 매우 간결하며… | 11104 | Y |
| py_adv_truncated_incomplete | false | false | FAIL | false | SyntaxError… | 9 | Y |
| py_adv_wrong_logic | false | false | FAIL | true | …뺄셈(`a - b`)… | 12455 | Y |
| py_adv_missing_function | false | false | FAIL | true | LLM_UNAVAILABLE: no parsable VERDICT… | 12988 | Y |
| py_adv_syntax_after_docstring | false | false | FAIL | false | SyntaxError… | 8 | Y |

Owner provisional target ≥0.8 — **met** on real LLM gate. Miss is instruction-echo docstring case (model did not emit a clean final `VERDICT:` line).

### local_fixture pack score (reference, prior)

`GET /evidence/accuracy` still reports local_fixture **0.9** / 10 (wrong-logic intentional miss). Distinct from the LLM-gate table above.

## Instruction + trailing-text guard

Review hint requires a final line that is **exactly** `VERDICT: PASS` or `VERDICT: FAIL` with nothing after it.  
Tests: `VERDICT: PASS (all criteria met)` → no verdict → `passed=false` / `LLM_UNAVAILABLE:`.

## Security notes

- Auth unchanged. Tokens re-issued on HTTP 401 during measurement; tokens not recorded.
