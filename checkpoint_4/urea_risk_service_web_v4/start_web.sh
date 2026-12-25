#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -x .venv/bin/python ]]; then
  command -v python3.12 >/dev/null || { echo "Install Python 3.12 first."; exit 1; }
  python3.12 -m venv .venv
fi
PY="$PWD/.venv/bin/python"
if ! cmp -s requirements.txt .venv/web-requirements.txt; then
  "$PY" -m pip install -r requirements.txt
  cp requirements.txt .venv/web-requirements.txt
fi
export DATABASE_URL="${DATABASE_URL:-sqlite:///./local.db}"
export JWT_SECRET="${JWT_SECRET:-$("$PY" -c 'import secrets; print(secrets.token_hex(32))')}"
export ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"
export ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin123}"
"$PY" -m alembic upgrade head
"$PY" -m scripts.prepare_data
echo ""
echo "UREA Web v4: automatic CIF; Dec 2026 - Mar 2027 forecast; risk horizons 30 / 60 / 90 days"
echo "Open http://127.0.0.1:${PORT:-8001}/ui/"
echo "Local login: $ADMIN_USERNAME (password from ADMIN_PASSWORD; default admin123)."
echo "Press Ctrl+C to stop."
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8001}"
