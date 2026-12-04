#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if ! command -v uv >/dev/null 2>&1; then
  echo "Install uv first using UV_Local_Setup_Guide.txt, then reopen the terminal."
  exit 1
fi
if [ ! -x .venv/bin/python ]; then
  uv venv --python 3.13 .venv
fi
source .venv/bin/activate
uv pip install --python .venv/bin/python -r requirements.txt --link-mode=copy
if [ ! -f .env ]; then cp .env.example .env; fi
exec .venv/bin/python -m streamlit run app.py --server.address 127.0.0.1
