# API Contract — SVG-Project-Completion verification adapter

**Status:** STABLE for consumers · **ADK tip floor:** PR #2 `feat/review-correction-workflow`  
**Auth:** Bearer token (existing `/api/v1/auth/token`); no credential changes in this revision.  
**Models:** Local LM Studio only (`LOCAL_BASE_URL` port **1234** SSOT).  
**Review/correct model:** `google/gemma-4-e4b` only (A4B / 26B rejected on this path).

## Purpose

SVG-Project-Completion calls AutoNoGaDa-ADK as an independent code verifier.
This contract is the only surface Completion Toolkit should depend on for
review / bounded correction / evidence binding.

## Endpoints

| Method | Path | Role |
|--------|------|------|
| `POST` | `/api/v1/pipeline/review` | Fail-closed single-shot review |
| `POST` | `/api/v1/pipeline/fix` | One-shot FixerAgent rewrite |
| `POST` | `/api/v1/pipeline/correct` | Bounded review→fix→re-review |
| `POST` | `/api/v1/pipeline/generate` | Optional codegen (not required for verify) |
| `GET` | `/api/v1/pipeline/evidence/accuracy` | Golden local_fixture score (not LLM gate) |

Base URL (dev compose): `http://localhost:8002` → container `:8000`.

## Review response (stable fields)

```json
{
  "passed": false,
  "verdict": "FAIL",
  "llm_used": true,
  "model": "google/gemma-4-e4b",
  "feedback": "…",
  "llm_review": "…\nVERDICT: FAIL\n",
  "static_errors": [],
  "code_sha256": "<sha256 hex of exact source>",
  "artifact_hash": "<same as code_sha256>",
  "latency_ms": 0,
  "tokens_estimated": 0,
  "tokens_input": 0,
  "tokens_output": 0,
  "sanitize_notes": [],
  "ontology_passed": null,
  "ontology_summary": ""
}
```

### Semantics

| Field | Rule |
|-------|------|
| `passed` | `true` only if static OK **and** final explicit `VERDICT: PASS` line |
| `verdict` | `PASS` \| `FAIL`; never invent PASS on empty/ambiguous completions |
| `feedback` | Starts with `LLM_UNAVAILABLE:` when the LLM path cannot yield a verdict |
| `code_sha256` / `artifact_hash` | SHA-256 of LF-normalized source (trailing EOF newline normalized) |
| `latency_ms` / `tokens_*` | Measured values; consumers must not invent `0` when absent |
| `ontology_*` | Informational only — must not alone decide `passed` |

### Decision classes (for Toolkit metrics)

| Class | Meaning |
|-------|---------|
| `PASS` | `passed=true` + explicit final `VERDICT: PASS` |
| `FAIL` | LLM verdict FAIL (not UNAVAILABLE) |
| `STATIC_REJECT` | Non-empty `static_errors` |
| `UNAVAILABLE` | `feedback` starts with `LLM_UNAVAILABLE:` |
| `HTTP_ERROR` | Transport / HTTP failure |

Report **decision coverage** = decisive / N and **conditional accuracy** on decisive cases only.

## Correct response

```json
{
  "success": true,
  "final_code": "…",
  "final_code_sha256": "…",
  "initial_code_sha256": "…",
  "reviews": 2,
  "fixes": 1,
  "history": [],
  "latency_ms_total": 0,
  "tokens_estimated_total": 0,
  "stop_reason": "passed",
  "model": "google/gemma-4-e4b",
  "last_review": {}
}
```

`max_retries` ∈ `[0, 3]` (default 2) = fix attempts after the first review.  
Budgets: `ADK_CORRECT_MAX_LATENCY_MS` (default 180000), `ADK_CORRECT_MAX_TOKENS` (default 50000).  
Stops on `verifier_unavailable`, `repeated_code`, `timeout`, `token_budget`, `max_retries`, `empty_fix`.

## Fail-closed guarantees

1. Ambiguous / missing / trailing-text verdicts → `passed=false` + `LLM_UNAVAILABLE:`.  
2. Python syntax errors → fail before LLM; `static_errors` populated.  
3. Wrong LM Studio URL / down → never `passed=true`.  
4. Instruction-echo text inside source is redacted for the LLM preview; verdict parse stays strict.  
5. `/correct` does **not** call Fixer after `LLM_UNAVAILABLE`.

## Migration

See `docs/SVG-COMPLETION-MIGRATION.md`.

## Non-goals

- Paid cloud providers  
- Fabricated accuracy scores / label edits to inflate scores  
- shared-libraries peer edits (RUNTIME mount at `efa81f0`)  
- Loading Gemma 4 A4B for verification  

