#!/usr/bin/env bash
# Dev helper: run API in dry-run mode
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
mkdir -p data
export DRY_RUN=true
export DATABASE_URL="${DATABASE_URL:-sqlite+aiosqlite:///./data/billing.db}"
export DATA_DIR="${DATA_DIR:-./data}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin123}"
export SECRET_KEY="${SECRET_KEY:-dev-secret}"
exec "$ROOT/venv/bin/uvicorn" app.main:app --reload --host 0.0.0.0 --port 8000
