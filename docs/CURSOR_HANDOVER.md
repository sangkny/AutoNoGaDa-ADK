# AutoNoGaDa-ADK — Cursor Handover

> Updated: 2026-12-15 · Host: MEDIIOT-SKLEE · Branch: `feat/review-correction-workflow`

## Checkpoint

| Item | Value |
|------|-------|
| Merged floor | PR #1 `a4d2285` on `main` |
| Focus branch | `feat/review-correction-workflow` |
| Shared-libraries | **`efa81f0`** (no peer edits) |
| Portfolio | `PORTFOLIO-ARCH-2026-12-03.2` @ parent `2570cce` |
| Astryx | `NOT_APPLICABLE` |
| CI | `CI_DEFERRED` + `scripts/ci_local.sh` |

## What landed on this branch

- ADK009 migration test fixed for adk010 head (full suite green)
- Golden pack **v1.2** · **33** independently labeled cases
- Instruction-echo sanitize for LLM preview; fail-closed verdict parse unchanged
- `POST /pipeline/correct` bounded correction + SHA binding on review responses
- SVG verification contract + Experiment Ledger

## Verify locally

```bash
docker exec -w /app autonogada-api-dev pytest tests/ -q
docker exec -w /app autonogada-api-dev python scripts/run_e4b_llm_gate_benchmark.py
curl -s http://localhost:8002/api/v1/pipeline/evidence/accuracy
```

## Next implementation task

**Owner review** of this PR; then CI workflow when secrets policy is ready (keep empty `.github/` stubs untracked).
