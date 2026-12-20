#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=== AccessRoute Phase-2 One-Command Setup (Linux / macOS) ==="

if [[ ! -f ".env" && -f ".env.example" ]]; then
  cp .env.example .env
  echo "Created .env from .env.example"
fi

PYTHON_BIN="${PYTHON_BIN:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 || { echo "python3 is required"; exit 1; }

echo "Checking Python dependencies..."
"$PYTHON_BIN" -m pip install --quiet -r requirements.txt

echo "Running R2/NFR A* Performance Benchmark..."
"$PYTHON_BIN" perf_benchmark.py

echo "Starting AccessRoute Server on http://0.0.0.0:8080/user.html ..."
exec "$PYTHON_BIN" server.py
