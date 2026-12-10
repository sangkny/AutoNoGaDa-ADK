# AutoNoGaDa-ADK Roadmap

## Completed (published on `main`)

| Phase | Scope | Notes |
|-------|-------|--------|
| Phase 1–2 + Biz B-0–B-8 | Pipeline, ontology, billing | |
| Portfolio align | `PORTFOLIO-ARCH-2026-12-03.1` then `.2` | parent `2570cce` |
| Evidence packaging + enrichment | `/ontology/evidence` + TaskReview | |
| Evidence-driven automation | SHA-bound evaluate/stale/cycle + `adk010` | |
| Golden-label review accuracy | `fixtures/golden_review_labels_v1.json` + `/evidence/accuracy` | this checkpoint |

## Next approved product work (ordered)

1. **CI workflow** — publish non-empty Actions only with secrets policy; until then `scripts/ci_local.sh` + `CI_DEFERRED`  
2. **Parent gitlink** — owner-only ≥ `2d92762` after smoke  
3. **Expand golden pack** — more languages/policy cases once sandbox matrix is stable  

## Explicit non-goals

- Fabricated review/execution/benchmark evidence  
- Mandatory Astryx / Design System / SVG-Analyzer  
- Automatic parent gitlink updates  
- Empty `.github` workflow stubs  
