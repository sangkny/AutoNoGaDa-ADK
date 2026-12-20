# XPN-001 — E4B reviewer qualification and SVG-PCT routing (notification only)

**From:** AutoNoGaDa-ADK (ownership: code-platform)  
**To:** SVG-Project-Completion (PCT) consumer owners / parent-platform  
**Date:** 2026-12-21  
**Action:** Notification only. **No peer-repo edits, no gitlink bump, no auto-merge.** PR #7 stays unmerged; Owner approval required.

## Intent (one paragraph)

With LM Studio `google/gemma-4-e4b` ACTUALLY loaded at context 32768 (verified via `/api/v0/models` and a 20,655-token request; reload of E4B only through the LM Studio REST API, peers untouched), a 6-case smoke run showed 0/8 injected bugs detected and 5/8 accepted as PASS (clean code 4/4 PASS); at ACTUAL 8192 the same cases gave 3/12 detected and 7/12 false PASS. A larger window fixes chunking and halves latency but not bug detection, so the full 10x3 run was not executed. The delivery-route app's own pytest suite killed 6/8 mutants; both `eval()` mutants survive and need a static scan. Decision per category (details: `docs/benchmarks/e4b_ctx32768_qualification.md`): clean-code sign-off LIMITED_SCOPE; block-only use LIMITED_SCOPE; YAML/Markdown/OpenAPI document review LIMITED_SCOPE (measured at 8192 only); subtle-logic and blatant-defect detection UNQUALIFIED; use as an acceptance gate UNQUALIFIED. No API contract field changes.

## Recommendation to SVG-PCT

1. Do not let a local E4B `PASS` release a code task; `FAIL`/`UNAVAILABLE` may block (fail-closed), `PASS` carries no credit.
2. Acceptance authority = local deterministic gates: task pytest, OpenAPI/schema, fixtures, plus a static hazard scan (`eval`/`exec`/`NotImplementedError`/empty-stub returns).
3. Use E4B for YAML/Markdown/OpenAPI consistency review only (`provider=local`).
4. Any LLM semantic code review needs a stronger route (A4B or other): Owner/SVG-PCT decision, not tested here.

Notice: this is a recommendation; ADK does not change consumer routing and does not edit PCT.