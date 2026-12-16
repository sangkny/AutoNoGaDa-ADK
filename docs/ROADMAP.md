# AutoNoGaDa-ADK Roadmap

## Completed (published on `main`)

| Phase | Scope | Notes |
|-------|-------|--------|
| Phase 1–2 + Biz B-0–B-8 | Pipeline, ontology, billing | |
| Portfolio align | `PORTFOLIO-ARCH-2026-12-03.1` then `.2` | parent `2570cce` |
| Evidence packaging + enrichment | `/ontology/evidence` + TaskReview | |
| Evidence-driven automation | SHA-bound evaluate/stale/cycle + `adk010` | |
| Fail-closed review (Track B) | PR #1 merge `a4d2285` | `docs/REVIEW_FIX.md` |
| Golden-label review accuracy | `fixtures/golden_review_labels_v1.json` + `/evidence/accuracy` | |

## In flight (`feat/review-correction-workflow`)

| Item | Status |
|------|--------|
| ADK009 migration test vs adk010 head | Fixed |
| Golden pack ≥30 independently labeled cases | v1.2 · 33 cases |
| Instruction-echo sanitize (fail-closed parse kept) | Done |
| Bounded `/pipeline/correct` + SHA binding | Done |
| SVG Completion Toolkit verification contract | `API-CONTRACT-SVG-VERIFICATION.md` |
| E4B LLM-gate benchmark metrics | `EXPERIMENT_LEDGER` + `benchmarks/` |

## Next approved product work (ordered)

1. **CI workflow** — publish non-empty Actions only with secrets policy; until then `scripts/ci_local.sh` + `CI_DEFERRED`  
2. **Parent gitlink** — owner-only ≥ `2d92762` / post-correction tip after smoke  
3. **Owner confirm** real-model accuracy target on 30+ pack  

## Explicit non-goals

- Fabricated review/execution/benchmark evidence  
- Mandatory Astryx / Design System / SVG-Analyzer  
- Automatic parent gitlink updates  
- Empty `.github` workflow stubs  
- shared-libraries peer edits (pin `efa81f0`)  
