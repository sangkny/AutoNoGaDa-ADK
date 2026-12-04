# Parent platform reference (AutoNoGaDa-ADK)

Canonical portfolio SSOT lives in parent repo `sangkny/projects` — **do not duplicate**.

| Field | Value |
|-------|-------|
| Architecture revision | `PORTFOLIO-ARCH-2026-12-03.2` (completes `…03.1`) |
| Published parent SHA | `2570cce5aafe860b4ec399323185b29a21d3ceb3` |
| Narrative | `docs/PORTFOLIO-ARCHITECTURE.md` |
| Registry | `docs/PROJECT-RELATIONSHIPS.yaml` |
| Parent runtime | `docs/PLATFORM-ARCHITECTURE.md` |
| Integration | `docs/CROSS-PROJECT-INTEGRATION.md` |
| Ports | `PORT-ALLOCATION.md` (host collision only; ≠ app deps) |

## Local verification vs registry

| Relationship | Registry | Implementation | Runtime |
|--------------|----------|----------------|---------|
| COMPOSITION | CONFIRMED | Independent remote under parent tree | Parent gitlink may lag tip (owner-only update) |
| RUNTIME shared-libraries | CONFIRMED | compose `PYTHONPATH` mount | Verified import smoke |
| Gateway `/api/code` | CONFIRMED | nginx rewrite | `/api/code/health` when stack up |
| Design System / Astryx | n/a | Not installed | NOT_APPLICABLE |
| SVG-Analyzer | none | No dependency | Confirmed absent |

Published checkpoint floor remains **`2d92762`**. Tips advance independently.

## Interface contracts (ADK-owned)

| Interface | Doc |
|-----------|-----|
| Ontology stats | `API-CONTRACT-ONTOLOGY-STATS.md` |
| Ontology evidence | `API-CONTRACT-ONTOLOGY-EVIDENCE.md` |
| Evidence automation | `API-CONTRACT-EVIDENCE-AUTOMATION.md` |

## Discrepancies

See `reports/PARENT-OWNER-DISCREPANCY-2026-12-03.md` (gitlink lag). XPN-001 notify only — no auto gitlink.
