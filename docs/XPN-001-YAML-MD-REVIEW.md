# XPN-001 — YAML/Markdown review VERDICT reliability

**From:** AutoNoGaDa-ADK (ownership: code-platform)  
**To:** SVG-Project-Completion (PCT) consumer owners / parent-platform  
**Date:** 2026-12-19  
**Action:** Notification only — **no peer-repo edits**, **no gitlink bump**, **no auto-merge**.

## Intent (one paragraph)

ADK keeps `POST /api/v1/pipeline/review` request/response required fields unchanged and adds optional `review_meta`. YAML and Markdown reviews now use document-specific instructions, isolate the reviewed body from VERDICT parsing, raise the document completion budget, and may requery once for a last `VERDICT: PASS|FAIL` line. Fail-closed dual reconcile is unchanged: missing VERDICT is not PASS, parser regex is not relaxed, and text/json conflict is not resolved as PASS. Local LM Studio E4B only.

## Consumer impact

| Item | Change |
|------|--------|
| Request | Unchanged (`code`, `language`, optional `context`, optional `expected_sha256`) |
| Response | Additive optional `review_meta` |
| Fail-closed | Unchanged |
| Breaking? | No |

## Ask of SVG-PCT

1. Ignore unknown `review_meta` if unused.  
2. Continue treating `LLM_UNAVAILABLE:` as NOT_RUN / fail-closed.  
3. Do not edit ADK or bump parent gitlinks from Toolkit.
