# PR #4 — GitHub Actions audit

**Generated:** 2026-12-16T07:32:37.717578Z

## Optimization / policy

- Cloud CI is **CI_DEFERRED** (AGENTS.md): do not publish empty `.github/` stubs.
- Local untracked stubs `ci.yml` / `ontology-check.yml` are **empty** and were **not** committed on PR #4.
- Acceptance gate = focused **Docker pytest** (`autonogada-api-dev`), not Actions minutes.

## Registered workflows (remote)

_No workflows registered on the remote repository._

## Runs (latest page; total_count=0)

_No workflow runs found for this repository._

**PR #4 branch runs:** none → runner minutes **0**; billable minutes **not accessible** (billing API 410/404).

## Billable minutes

- Org billing API: HTTP 404 (not an org / endpoint unavailable)
- User billing API: HTTP 410 (endpoint moved — billable minutes not accessible via this API)
- Cache usage: `{"full_name": "sangkny/AutoNoGaDa-ADK", "active_caches_size_in_bytes": 0, "active_caches_count": 0}`

**Conclusion:** Billable Actions minutes for PR #4 are **0 or inaccessible**; optimization = keep CI deferred and continue Docker-local gates.

