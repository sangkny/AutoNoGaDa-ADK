# AutoNoGaDa-ADK — Cursor Handover

> Updated: 2026-12-04 · Host: MEDIIOT-SKLEE · Branch: `main`

## Checkpoint

| Item | Value |
|------|-------|
| Prior tip | `7f63a17768e7781405d8eeed1b58be331f598703` |
| Portfolio revision | `PORTFOLIO-ARCH-2026-12-03.2` |
| Parent published SHA | `2570cce5aafe860b4ec399323185b29a21d3ceb3` |
| Focus | Evidence-driven automation (SHA provenance, stale/conflict, bounded cycle) |
| Astryx | `NOT_APPLICABLE` |
| Agent rules | `AGENTS.md` (XPN-001) |
| CI | `CI_DEFERRED` + local `scripts/ci_local.sh` (no empty workflow stubs) |

## Parent owner report

Gitlink lag still open: `docs/reports/PARENT-OWNER-DISCREPANCY-2026-12-03.md` (XPN-001).

## Verify locally

```bash
docker exec -w /app autonogada-api-dev alembic upgrade head
docker exec -w /app autonogada-api-dev pytest tests/test_evidence_automation.py -q
curl -s http://localhost:8002/api/v1/pipeline/evidence/evaluate \
  -H 'Content-Type: application/json' \
  -d '{"code":"def add(a,b):\n    return a+b\n","language":"python"}'
```

## Next implementation task

**Golden-label review accuracy** — add an optional offline labeled fixture pack to measure `review_accuracy` without inventing scores when labels are absent.
