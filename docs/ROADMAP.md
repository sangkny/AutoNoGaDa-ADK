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
| Credit-aware multi-provider | PR #4 merge `2cfb122` | consumer v1 + CREDIT_FIRST |
| Auth expiry + model status layers | PR #5 merge `e536e1e` | SVG-PCT XPN-001; **operational freeze** |

## In progress (Owner-requested)

| Item | Status |
|------|--------|
| YAML/Markdown review VERDICT + context split | Feature branch `feat/yaml-md-verdict-reliability` — PR pending Owner merge |

## Operational freeze (active for unrelated features)

Owner unfroze this YAML/Markdown reliability fix only. CI remains `CI_DEFERRED`. Optional backlog (not in progress):

1. Persist `last_success_model` so `inference_verified` can leave UNKNOWN without new probes  
2. **CI workflow** — non-empty Actions only with secrets policy  
3. **Parent gitlink** — owner-only  


## Explicit non-goals

- Fabricated review/execution/benchmark evidence  
- Mandatory Astryx / Design System / SVG-Analyzer  
- Automatic parent gitlink updates  
- Empty `.github` workflow stubs  
- shared-libraries peer edits (pin `efa81f0`)  
