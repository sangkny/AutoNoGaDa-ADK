#!/usr/bin/env bash
# Local-first CI runner — no cloud secrets required.
# Usage (from AutoNoGaDa-ADK or via docker exec):
#   bash scripts/ci_local.sh
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "== alembic current =="
alembic current

echo "== focused pytest =="
pytest \
  tests/test_evidence_automation.py \
  tests/test_golden_review_accuracy.py \
  tests/test_ontology_evidence.py \
  tests/test_ontology_dashboard.py \
  tests/test_execution_reliability.py \
  tests/test_polyglot.py \
  tests/test_stripe_b8.py \
  -q --tb=line

echo "== CI_LOCAL_OK =="
