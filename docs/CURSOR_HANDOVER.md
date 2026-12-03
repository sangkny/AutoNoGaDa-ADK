# AutoNoGaDa-ADK — Cursor Handover

> Updated: 2026-12-03 · Host: MEDIIOT-SKLEE · Branch: `main`

## Checkpoint

| Item | Value |
|------|-------|
| Prior tip | `97d74a887150f79c6f5ac07d08cebe234b0b3ca6` |
| Portfolio revision | `PORTFOLIO-ARCH-2026-12-03.1` (DoD already met @ `8260e1f`/`97d74a8`) |
| Parent published SHA | `297920876882772beb6f08ce8f3e76b28566b489` |
| Focus | Evidence enrichment (`review_feedback` on `/ontology/evidence`) |
| Astryx | `NOT_APPLICABLE` |
| Agent rules | `AGENTS.md` (XPN-001) |
| Empty `.github/*` | untracked (`CI_DEFERRED`) |

## Parent owner report

Discrepancies (gitlink lag `e180dd8` vs tip ≥ floor `2d92762`):  
`docs/reports/PARENT-OWNER-DISCREPANCY-2026-12-03.md` — XPN-001 notify only.

## Verify locally

```bash
curl -s http://localhost:8090/api/code/health
curl -s http://localhost:8002/api/v1/ontology/stats
curl -s http://localhost:8002/api/v1/ontology/evidence?limit=5
docker exec -w /app autonogada-api-dev pytest \
  tests/test_ontology_evidence.py tests/test_ontology_dashboard.py -q
```

## Next implementation task

**CI workflow** — author a non-empty local-first GitHub Actions workflow only when secrets policy is ready; until then keep `CI_DEFERRED` and empty `.github/` untracked.
