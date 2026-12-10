# AutoNoGaDa-ADK — Cursor Handover

> Updated: 2026-12-10 · Host: MEDIIOT-SKLEE · Branch: `main`

## Checkpoint

| Item | Value |
|------|-------|
| Prior tip | `c822fa8821aa5f698ba22c091195b6ea1c50179c` |
| Focus | Golden-label `review_accuracy` (`/pipeline/evidence/accuracy`) |
| Portfolio | `PORTFOLIO-ARCH-2026-12-03.2` @ parent `2570cce` |
| Astryx | `NOT_APPLICABLE` |
| CI | `CI_DEFERRED` + `scripts/ci_local.sh` |

## Verify locally

```bash
docker exec -w /app autonogada-api-dev pytest tests/test_golden_review_accuracy.py -q
curl -s http://localhost:8002/api/v1/pipeline/evidence/accuracy
```

## Next implementation task

**CI workflow** — author a real non-empty GitHub Actions workflow only when secrets policy is ready; keep empty `.github/` stubs untracked until then.
