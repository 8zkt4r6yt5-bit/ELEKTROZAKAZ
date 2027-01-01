#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "ElektroZakaz 1.1.0-rc1"
if [[ ! -d .venv ]]; then python3 -m venv .venv; fi
source .venv/bin/activate
pip install -q -r requirements.txt
exec python -m uvicorn app.main:app --host 127.0.0.1 --port 8765
