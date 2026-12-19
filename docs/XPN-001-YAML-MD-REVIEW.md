# XPN-001 — YAML/Markdown review VERDICT reliability + context split

**From:** AutoNoGaDa-ADK (ownership: code-platform)  
**To:** SVG-Project-Completion (PCT) consumer owners / parent-platform  
**Date:** 2026-12-19  
**Action:** Notification only — **no peer-repo edits**, **no gitlink bump**, **no auto-merge**.

## Intent (one paragraph)

ADK keeps `POST /api/v1/pipeline/review` request/response required fields unchanged and adds optional `review_meta`. YAML/Markdown reviews use document-specific instructions and isolate source VERDICT text. Long inputs are estimated against LM Studio loaded context length (or explicit `LOCAL_LLM_REVIEW_CONTEXT_TOKENS`) and, when needed, split by file then section; chunk verdicts merge fail-closed (all PASS / any FAIL / any undecidable → UNAVAILABLE). Unknown context is not guessed. Confirmed overflow is `LLM_UNAVAILABLE: CONTEXT_EXCEEDED`. Local LM Studio E4B only.

## Consumer impact

| Item | Change |
|------|--------|
| Request | Unchanged |
| Response | Additive optional `review_meta` including chunk diagnostics |
| Fail-closed | Unchanged; overflow classified as `CONTEXT_EXCEEDED` |
| Breaking? | No |

## Ask of SVG-PCT

1. Ignore unknown `review_meta` if unused.  
2. Treat `LLM_UNAVAILABLE:` including `CONTEXT_EXCEEDED` as NOT_RUN / fail-closed.  
3. Do not edit ADK or bump parent gitlinks from Toolkit.
