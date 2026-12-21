# AutoNoGaDa-ADK — Cursor Handover

> Updated: 2026-12-20 · Host: MEDIIOT-SKLEE · Branch: `fix/review-chunk-quality`

## Checkpoint

| Item | Value |
|------|-------|
| `main` tip | PR #6 merge **`f754dce`** |
| This branch | Split-review chunk quality (pack files, python def/class split, context trim, merge priority, chunk conflict requery) |
| Shared-libraries | **`efa81f0`** pin (no peer edits) |
| Portfolio | `PORTFOLIO-ARCH-2026-12-03.2` @ parent `2570cce` |
| Astryx | `NOT_APPLICABLE` |
| CI | `CI_DEFERRED` · Docker pytest preferred |
| LM Studio E4B | `loaded_context_length` = **8192** at measurement time (32768 earlier) |
| Mode | PR open; **do not merge** until Owner approval |

## Verify

```text
docker restart autonogada-api-dev   # then wait for /health (uvicorn --reload is unreliable on the bind mount)
docker exec autonogada-api-dev pytest tests -q --tb=line
docker exec autonogada-api-dev python scripts/run_chunk_quality_benchmark.py --help
python scripts/run_yaml_md_review_benchmark.py --phase after --repeats 3
python scripts/summarize_chunk_quality.py
```

Expect: 283 passed; YAML/MD parse ≥ 0.95, CONTEXT_EXCEEDED = 0, expected-FAIL cases PASS = 0, `provider=local`.

Report: `docs/benchmarks/chunk_quality_report.md` · XPN notice: `docs/XPN-001-CHUNK-QUALITY.md`.

## Open risks (Owner decisions)

* E4B does not detect injected bugs (blatant 25–42 %, subtle 0 %); completed reviews accept more buggy bundles than
  before (fewer UNAVAILABLE). Rely on toolkit local gates; consider a deterministic static hazard scan.
* Finding G (2048 `max_tokens` floor for multi-file bundles) is a separate, revertable commit.
* Real 32768 window: NOT_RUN. Token estimator: no correction applied (knob only).

## Docs depth

**LIGHT** + XPN doc for the optional `review_meta` fields (no required-field change).

## Next

Wait for Owner review of the PR. No peer-repo edits. No parent gitlink bump.

## Checkpoint 2026-12-21 — E4B at ACTUAL 32768 (branch `docs/e4b-32768-qualification`)

- LM Studio E4B reloaded at 32768 (REST API), verified; left loaded. Smoke: 0/8 bugs detected, 5/8 false PASS -> full benchmark not run; PR #7 remains open/unmerged.
- Verify: `python scripts/compare_context_windows.py`; mutation check `python scripts/run_fixture_mutations.py --out docs/benchmarks/fixture_mutation_results.json` (venv with ortools/openpyxl/pytest, `PYTHONUTF8=1`); `docker exec autonogada-api-dev pytest tests -q` (283 passed).
- Decision table and SVG-PCT routing: `docs/benchmarks/e4b_ctx32768_qualification.md`, `docs/XPN-001-E4B-QUALIFICATION.md`. Depth LIGHT + XPN.