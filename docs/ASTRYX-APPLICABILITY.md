# Astryx / shared design-system applicability

**Status:** `NOT_APPLICABLE` (2026-12-03)  
**Product surface:** FastAPI JSON/WebSocket API — no first-party React/web UI package in this repository.

## Evaluation

| Criterion | Finding |
|-----------|---------|
| Compatible web application? | **No** — OpenAPI + monitor JSON only; no SPA/static UI tree |
| `@astryxdesign/*` adoption | Deferred until an approved greenfield UI exists |
| `@mediiot/design-system` | Optional package for sibling products; **not** installed here |
| Light/dark, keyboard nav, responsive | N/A (no browser UI owned by this repo) |
| Build version / SHA / timestamp | Provided on `GET /health` (`version`, `commit_sha`, `build_timestamp`) |

## Decision

Continue the independent API roadmap without forced UI migration. Preserve product-specific
pipeline/billing/ontology semantics. If a future ops console is authorized, adopt Astryx only
where it improves usability, using a replaceable local theme bridge and optional installable
`@mediiot/design-system` — never as a mandatory cross-product dependency.
