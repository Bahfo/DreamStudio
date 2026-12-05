#!/usr/bin/env bash
# Remove Python bytecode caches from this repository only (never from the caller's folder or the venv).
set -euo pipefail

cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
find . -path ./venv -prune -o -type d -name "__pycache__" -prune -exec rm -rf {} +
