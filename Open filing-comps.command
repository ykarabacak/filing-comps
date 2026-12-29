#!/bin/bash
# Double-click this file to open the tool. The first time it also prepares the pages, which takes a minute.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! command -v uv >/dev/null; then echo "Please install uv first: https://docs.astral.sh/uv/"; read -r; exit 1; fi
if [ ! -f web/dist/index.html ]; then (cd web && npm install && npm run build) || { read -r; exit 1; }; fi
uv run filing-comps open || read -r
