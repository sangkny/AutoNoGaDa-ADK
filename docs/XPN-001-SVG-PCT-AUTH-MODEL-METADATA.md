# XPN-001 — Auth token expiry + model status metadata (SVG-PCT response)

**From:** AutoNoGaDa-ADK (ownership: code-platform)  
**To:** SVG-Project-Completion (PCT) consumer owners  
**Date:** 2026-12-19  
**Responds to:** SVG-PCT `docs/XPN-001-ADK-AUTH-TOKEN-METADATA.md` (checkpoint `3dd7da3` / PR #9)  
**ADK status:** PR #5 **MERGED** as `e536e1e` — runtime `/health` reports that SHA; auth expiry verified live  
**Action:** Notification only — **no peer-repo edits**, **no gitlink bump**. SVG-PCT may consume published contracts on `main`. Operational freeze on ADK.

## Intent (one paragraph)

ADK adds backward-compatible `expires_in` / `expires_at` on `POST /api/v1/auth/token` (and refresh/oauth) derived from the issued JWT `exp`/`iat`, and additive discovery/status fields that separate discovered, policy-eligible, loaded, selected, and inference-verified models with explicit UNKNOWN provenance when load/inference evidence is missing — preserving CREDIT_FIRST and UNKNOWN-credit blocking without paid probes, GPU auto-load, or shared-libraries edits.

## Consumer impact

| Item | Change |
|------|--------|
| Auth | Additive expiry fields — ignore-safe for old clients |
| Status / discovery | Additive model-layer + freshness fields |
| CREDIT_FIRST / UNKNOWN credit | Unchanged semantics |
| Breaking? | No |

## Ask of SVG-PCT

1. Re-run auth renew path to populate `expires_at` from `expires_in`.  
2. Treat `loaded_models_status=UNKNOWN` / `inference_verified_status=UNKNOWN` as non-availability.  
3. Do not edit ADK or bump parent gitlinks from Toolkit.
