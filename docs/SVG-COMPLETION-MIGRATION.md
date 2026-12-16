# SVG-Project-Completion — consumer migration (AutoNoGaDa-ADK verifier)

**ADK floor:** PR #2 tip on `feat/review-correction-workflow` (merge only with Owner YES)  
**Runtime peer:** shared-libraries **`efa81f0`** (compose mount; do not bump from Toolkit)  
**Model (local fallback):** `google/gemma-4-e4b` (A4B never auto-loaded)  
**Review path:** dual text VERDICT + `json_schema` via credit-aware router (default `CREDIT_FIRST`; external off unless authorized)  
**Platform contract:** `docs/API-CONTRACT-LLM-PLATFORM.md`  
**Consumer contract (versioned):** `docs/API-CONTRACT-SVG-LLM-CONSUMER-v1.md` → `GET /api/v1/llm/v1/status`

## Replace local LM Studio reviewer

| Before (Toolkit local) | After (ADK) |
|------------------------|-------------|
| Direct LM Studio chat + ad-hoc parse | `POST /api/v1/pipeline/review` |
| Manual fix loops | `POST /api/v1/pipeline/correct` (`max_retries` 0–3) |
| No artifact binding | Require `code_sha256` / `artifact_hash` equality with local SHA-256(LF-normalized source) |

Base URL (dev): `http://localhost:8002` (compose host) → container `:8000`.  
Auth: existing `POST /api/v1/auth/token` (Bearer). Re-issue on HTTP 401 once.

## Required client checks

1. **Fail-closed:** treat `feedback` starting with `LLM_UNAVAILABLE:` as non-decision — do **not** accept the artifact; do **not** call `/fix` or continue `/correct` (server already stops).  
2. **Static reject:** non-empty `static_errors` → syntax gate; no LLM.  
3. **SHA bind:** `sha256(normalize_newlines(code)) == response.code_sha256 == response.artifact_hash`. Optional request `expected_sha256` for early reject.  
4. **Model provenance:** `model == "google/gemma-4-e4b"` (reject A4B). Persist `runtime_base_url` when present.  
5. **Evidence fields:** persist `latency_ms`, `tokens_estimated` / `tokens_input` / `tokens_output`, and `tokens_source` (`provider` vs `estimated`); **never invent 0** for missing values.  
6. **Verdict provenance:** honor `verdict_source` (`dual_agree` / `text_only` / `json_schema_only`); treat conflict as unavailable.  
7. **Correct stop reasons:** honor `stop_reason` ∈ `passed | verifier_unavailable | max_retries | timeout | token_budget | token_budget_reviewer | token_budget_fixer | repeated_code | empty_fix | hash_missing | hash_mismatch | exhausted`.

## Suggested call sequence

```
1. POST /pipeline/review  { code, language, expected_sha256? }
2. if passed → accept (bind sha)
3. else if LLM_UNAVAILABLE or static_errors → fail closed
4. else POST /pipeline/correct { code, language, max_retries: 2 }
5. if success → re-check final_code_sha256 + optional functional smoke
```

## Contract SSOT

`docs/API-CONTRACT-SVG-VERIFICATION.md`

## Out of scope for Toolkit

- Loading Gemma 4 A4B / 26B for ADK verification  
- Editing shared-libraries or peer repos  
- Fabricating accuracy or inventing token/latency zeros  
- Asking ADK to relax the VERDICT parser for coverage  
