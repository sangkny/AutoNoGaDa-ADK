# XPN-001 — PR #4 credit-aware LLM platform (SVG-PCT notify)

**From:** AutoNoGaDa-ADK (ownership: code-platform)  
**To:** SVG-Project-Completion (SVG-PCT) consumer owners · parent-platform COMPOSITION/gateway contacts  
**Date:** 2026-12-16  
**PR:** https://github.com/sangkny/AutoNoGaDa-ADK/pull/4 · **MERGED** as `2cfb122` (2026-12-16)  
**Runtime:** `/health` reports `commit_sha=2cfb122…` · `llm.contracts` v0.1.0  
**Action:** Notification only — **no peer-repo edits**, **no gitlink bump**. SVG-PCT may consume published contracts on `main`.

## Intent (one paragraph)

ADK PR #4 publishes an additive, versioned LLM verification consumer contract (`GET /api/v1/llm/v1/status`, `docs/API-CONTRACT-SVG-LLM-CONSUMER-v1.md`) with CREDIT_FIRST routing that prefers **confirmed** commercial capacity before local Gemma 4 E4B, adopts shared-libraries `llm.contracts` v0.1.0 (runtime tip `257562e`, documented pin `efa81f0`), keeps A4B non-automatic under memory pressure, and fail-closes Gemini spend when `ADK_GOOGLE_FREE_ALLOWANCE` is unset (`MANUAL_CHECK_REQUIRED` ≠ free). Dual-review, functional gates, and SHA binding from PR #2 remain required.

## Consumer impact

| Item | Change |
|------|--------|
| Review/correct paths | Additive fields (`provider`, `routing_policy`, `route_attempts`, `deferred`) — backward compatible |
| Status SSOT | Prefer `/api/v1/llm/v1/status` over ad-hoc probes |
| External Gemini/OpenAI | Requires `ADK_REVIEW_ALLOW_EXTERNAL` **and** confirmed credit / operator allowance |
| Breaking? | No — additive API; LOCAL_ONLY still available |

## Ask of parent / SVG-PCT

1. Acknowledge contract path for SVG-PCT integration.  
2. Update `PROJECT-RELATIONSHIPS.yaml` notes only if parent owner agrees (ADK will not edit parent).  
3. Do not bump shared-libraries gitlink from Toolkit; RUNTIME mount remains owner-controlled.

## Evidence

- `docs/PR4-PREMERGE-ACCEPTANCE.md`  
- `docs/benchmarks/pr4_acceptance_latest.json`  
- P0 Docker pytest: 52 passed  
