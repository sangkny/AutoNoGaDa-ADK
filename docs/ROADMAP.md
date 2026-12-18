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

## In flight (`feat/xpn001-auth-model-metadata`)

| Item | Status |
|------|--------|
| Auth `expires_in` / `expires_at` from JWT (SVG-PCT XPN-001) | In PR |
| Model layers + freshness provenance | In PR |
| Persist last_success **model id** for inference_verified=KNOWN | Next (optional) |

## Next approved product work (ordered)

1. **CI workflow** — publish non-empty Actions only with secrets policy; until then `scripts/ci_local.sh` + `CI_DEFERRED`  
2. **Parent gitlink** — owner-only ≥ `2d92762` / post-correction tip after smoke  
3. **Owner confirm** real-model accuracy target on 30+ pack  
4. Optional: record `last_success_model` so `inference_verified` can leave UNKNOWN without new probes  


## Explicit non-goals

- Fabricated review/execution/benchmark evidence  
- Mandatory Astryx / Design System / SVG-Analyzer  
- Automatic parent gitlink updates  
- Empty `.github` workflow stubs  
- shared-libraries peer edits (pin `efa81f0`)  
