#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"

echo "=== 1/5 Running automated pytest suite ==="
"$PYTHON_BIN" -m pytest -v

echo "=== 2/5 Generating >=12,500 synthetic zero-PII recruitment + QA events ==="
"$PYTHON_BIN" scripts/generate_synthetic_events.py --target-events 12500 --seed 20261226

echo "=== 3/5 Verifying 7 core cockpit metrics match raw SQL across 6 slices ==="
"$PYTHON_BIN" scripts/verify_metrics_sql.py

echo "=== 4/5 Exporting OpenAPI 3.1 schema ==="
"$PYTHON_BIN" scripts/export_openapi.py

echo "=== 5/5 Auditing dependency licenses (0 GPL/AGPL) & OSV CVEs ==="
"$PYTHON_BIN" scripts/audit_dependencies.py

echo "[ALL CHECKS PASSED]"
