# API Contract — SVG-Project-Completion verification adapter

**Status:** STABLE for consumers · **ADK tip floor:** PR #2 `feat/review-correction-workflow`  
**Auth:** Bearer token (existing `/api/v1/auth/token`); no credential changes in this revision.  
**Models:** Local LM Studio only (`LOCAL_BASE_URL` port **1234** SSOT).  
**Review/correct model (local fallback):** `google/gemma-4-e4b` (A4B / 26B never auto-loaded).  
**Routing (additive):** `ADK_ROUTING_POLICY` default `CREDIT_FIRST` — see `docs/API-CONTRACT-LLM-PLATFORM.md`.  
**Runtime peer:** shared-libraries **`efa81f0`** (compose mount; no peer edits).

## Purpose

SVG-Project-Completion calls AutoNoGaDa-ADK as an independent code verifier.
This contract is the only surface Completion Toolkit should depend on for
review / bounded correction / evidence binding.

## Endpoints

| Method | Path | Role |
|--------|------|------|
| `POST` | `/api/v1/pipeline/review` | Fail-closed dual text + `json_schema` review |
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
  "llm_review": "[text]\n…\nVERDICT: FAIL\n\n[json_schema]\n{\"verdict\":\"FAIL\",\"feedback\":\"…\"}",
  "static_errors": [],
  "code_sha256": "<sha256 hex of exact source>",
  "artifact_hash": "<same as code_sha256>",
  "latency_ms": 1234,
  "tokens_estimated": 100,
  "tokens_input": 80,
  "tokens_output": 120,
  "tokens_source": "provider",
  "verdict_source": "dual_agree",
  "runtime_base_url": "http://host.docker.internal:1234/v1",
  "sanitize_notes": [],
  "ontology_passed": null,
  "ontology_summary": ""
}
```

### Semantics

| Field | Rule |
|-------|------|
| `passed` | `true` only if static OK **and** reconciled dual verdict is `PASS` |
| `verdict` | `PASS` \| `FAIL`; never invent PASS on empty/ambiguous/conflicting completions |
| `feedback` | Starts with `LLM_UNAVAILABLE:` when the LLM path cannot yield a verdict |
| `code_sha256` / `artifact_hash` | SHA-256 of LF-normalized source; both required and must match |
| `expected_sha256` (request) | Optional; mismatch → fail-closed before LLM |
| `tokens_source` | `"provider"` when LM Studio usage is present; else `"estimated"` — never invent zeros |
| `verdict_source` | `dual_agree` \| `text_only` \| `json_schema_only` \| `dual_conflict` \| `agent_mock` |
| `runtime_base_url` | Actual LM Studio base or provider provenance string |
| `provider` | Additive: `local` \| `openai` \| `google` (default local) |
| `routing_policy` | Additive: `LOCAL_ONLY` \| `CREDIT_FIRST` \| `QUALITY_FIRST` \| `CONSENSUS` |
| `deferred` | Additive: true when queued awaiting provider recovery |
| `latency_ms` / `tokens_*` | Measured values; consumers must not invent `0` when absent |
| `ontology_*` | Informational only — must not alone decide `passed` |
| `review_meta` | Optional additive diagnostics (`language`, finish reasons, `verdict_requery`, `chunk_count`, per-chunk verdicts, context source, and — since the chunk-quality fix — `context_trimmed`, `window_splits`, `fragmented_files`, `chunk_conflicts_initial`/`_resolved`, per-chunk `files`/`fragment`/`conflict_*`; see `docs/XPN-001-CHUNK-QUALITY.md`). Consumers may ignore; absent/`null` means UNKNOWN, never `0`. |
| Context overflow | `feedback` is `LLM_UNAVAILABLE: CONTEXT_EXCEEDED` when the provider reports context overflow and a decisive split review is not possible. |

### Dual review (text vs json_schema)

Live `/review` runs **two** E4B completions in parallel against LM Studio:

1. **Text** — strict last-line `VERDICT: PASS|FAIL` (trailing text rejected).  
2. **JSON** — LM Studio `response_format.type=json_schema` with `verdict` ∈ {PASS,FAIL}.

Reconciliation (fail-closed):

| Text | JSON | Result |
|------|------|--------|
| agree | agree | that verdict (`dual_agree`; PASS only accepted here) |
| only FAIL | — | FAIL (`text_only_fail` / `json_schema_only_fail`) |
| only PASS | — | `LLM_UNAVAILABLE:` (single-mode PASS rejected) |
| conflict | conflict | `LLM_UNAVAILABLE:` (no PASS) |
| neither | neither | `LLM_UNAVAILABLE:` |

Text parser is **not** relaxed. `json_object` is unsupported by this LM Studio build; only `json_schema` / `text`.

### Decision classes (for Toolkit metrics)

| Class | Meaning |
|-------|---------|
| `PASS` | `passed=true` + reconciled `PASS` |
| `FAIL` | LLM verdict FAIL (not UNAVAILABLE) |
| `STATIC_REJECT` | Non-empty `static_errors` |
| `UNAVAILABLE` | `feedback` starts with `LLM_UNAVAILABLE:` |
| `HTTP_ERROR` | Transport / HTTP failure |

Report **decision coverage** = decisive / N and **conditional accuracy** on decisive cases only.  
Target decision coverage ≥0.90 without raising false acceptance; if missed, record limitation (no indefinite tuning).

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
  "tokens_reviewer_total": 0,
  "tokens_fixer_total": 0,
  "stop_reason": "passed",
  "model": "google/gemma-4-e4b",
  "last_review": {}
}
```

`max_retries` ∈ `[0, 3]` (default 2) = fix attempts after the first review.  
Budgets:

| Env / Setting | Default | Role |
|---------------|---------|------|
| `ADK_CORRECT_MAX_LATENCY_MS` | 180000 | Wall-clock for `/correct` |
| `ADK_CORRECT_MAX_REVIEWER_TOKENS` | 30000 | Cumulative reviewer tokens |
| `ADK_CORRECT_MAX_FIXER_TOKENS` | 20000 | Cumulative fixer tokens |
| `ADK_CORRECT_MAX_TOKENS` | 50000 | Combined ceiling |
| `ADK_REVIEW_CALL_TIMEOUT_MS` | 90000 | Per-call LM Studio deadline |
| `REVIEWER_RESPONSE_MAX_TOKENS` | 1024 | Completion budget (≥512 required for E4B reasoning) |

Stops on `verifier_unavailable`, `repeated_code`, `timeout`, `token_budget`,
`token_budget_reviewer`, `token_budget_fixer`, `max_retries`, `empty_fix`,
`hash_missing`, `hash_mismatch`.

## Fail-closed guarantees

1. Ambiguous / missing / trailing-text / conflicting dual verdicts → `passed=false` + `LLM_UNAVAILABLE:`.  
2. Python syntax errors → fail before LLM; `static_errors` populated.  
3. Wrong LM Studio URL / down / per-call deadline → never `passed=true`.  
4. Instruction-echo text inside source is redacted for the LLM preview; verdict parse stays strict. YAML/Markdown previews also isolate the document and redact standalone source `VERDICT:` lines. One verdict-only requery may run if the text mode lacks a last VERDICT line; requery is recorded in `review_meta` and does not relax the parser.  
5. `/correct` does **not** call Fixer after `LLM_UNAVAILABLE`.  
6. Missing or mismatched `code_sha256` / `artifact_hash` → stop (`hash_missing` / `hash_mismatch`).

## Migration

See `docs/SVG-COMPLETION-MIGRATION.md`.

## Non-goals

- Paid cloud providers  
- Fabricated accuracy scores / label edits to inflate scores  
- shared-libraries peer edits (RUNTIME mount at `efa81f0`)  
- Loading Gemma 4 A4B for verification  
- Parser relaxation to chase coverage  
