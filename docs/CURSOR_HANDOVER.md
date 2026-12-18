# AutoNoGaDa-ADK — Cursor Handover

> Updated: 2026-12-19 · Host: MEDIIOT-SKLEE · Branch: `feat/xpn001-auth-model-metadata`

## Checkpoint

| Item | Value |
|------|-------|
| `main` floor | PR #4 merge `2cfb122` (+ docs `46b4d2e`) |
| Focus branch | `feat/xpn001-auth-model-metadata` |
| Shared-libraries | **`efa81f0`** pin · tip may be `257562e` (no peer edits) |
| Portfolio | `PORTFOLIO-ARCH-2026-12-03.2` @ parent `2570cce` |
| Astryx | `NOT_APPLICABLE` |
| CI | `CI_DEFERRED` · Docker pytest preferred |
| Docs depth | **FULL D1–D8** for this XPN-001 change |

## What this branch does

- Additive auth `expires_in` / `expires_at` from issued JWT (SVG-PCT proactive renew)
- Discovery/status model layers with UNKNOWN provenance (no invented loaded/inference)
- Separate provider-state vs discovery freshness
- CREDIT_FIRST + UNKNOWN-credit blocking unchanged

## Verify locally

```bash
docker exec -w /app autonogada-api-dev pytest tests/test_xpn001_auth_model_metadata.py tests/test_llm_platform.py tests/test_p0_acceptance.py -q
# Optional live (no secrets in logs):
# POST /api/v1/auth/token → expect expires_in + expires_at
# GET  /api/v1/llm/v1/status → expect loaded_models_* / inference_verified_* / freshness
```

## Next

Owner merge after gates; SVG-PCT re-checks proactive renew. Optional follow-up: persist `last_success_model` so inference_verified can become KNOWN without new probes.
