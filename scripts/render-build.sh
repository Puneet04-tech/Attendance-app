#!/usr/bin/env bash
# Render build step (see render.yaml).
#
# Render checks the repo out, runs this script, then keeps the working tree for
# the running service — so the PWA built into api/app/static is still there when
# Uvicorn starts.
set -euo pipefail

# 1. Bun, to build the React app. The Python image has no Node toolchain.
export BUN_INSTALL="${BUN_INSTALL:-$HOME/.bun}"
if ! command -v bun >/dev/null 2>&1; then
  curl -fsSL https://bun.sh/install | bash
fi
export PATH="$BUN_INSTALL/bin:$PATH"
bun --version

# 2. Build the frontend straight into the folder FastAPI serves.
cd web
bun install --frozen-lockfile
bun run build
cd ..

# 3. Python dependencies for the API.
python -m pip install --upgrade pip
python -m pip install -r api/requirements.txt
