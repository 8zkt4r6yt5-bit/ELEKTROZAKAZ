#!/bin/bash
set -e
cd "$(dirname "$0")"
mkdir -p data uploads
python3 -m venv .venv
source .venv/bin/activate
pip install -q -U pip
pip install -q -r requirements.txt
echo "ЭлектроЗаказ 1.0.9 → http://127.0.0.1:8765  (admin / admin123 — смените пароль)"
python -m app.main
