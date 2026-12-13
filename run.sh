#!/usr/bin/env sh
# GrowthOS launcher (macOS / Linux). Creates a local virtualenv on first run, then starts the app.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --upgrade pip >/dev/null
  .venv/bin/python -m pip install -r requirements.txt
fi
exec .venv/bin/python -m streamlit run app.py --server.port "${PORT:-8501}"
