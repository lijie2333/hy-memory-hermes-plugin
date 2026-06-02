#!/usr/bin/env sh
# Set up the HY Memory bridge for Hermes Agent.
#
# Creates a dedicated venv next to this plugin and installs the official
# hy-memory SDK (PyPI, MIT, by alvinfei) into it. The bridge runs the SDK
# server (python -m hy_memory.server) from THIS venv.
#
# Why a script (and not `hermes memory setup`)? `hermes memory setup` installs
# pip deps into the gateway's Python interpreter, but the adapter launches the
# server from <plugin>/.venv/bin/python — a different interpreter. So the SDK
# must be installed into the plugin's own venv, which is what this does.
#
# Usage:    sh setup.sh
# Custom python:  PYTHON=python3.12 sh setup.sh
set -eu

PLUGIN_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV="$PLUGIN_DIR/.venv"
PIN="hy-memory==1.2.16"   # keep in sync with requirements.txt; bump deliberately

PY="${PYTHON:-python3}"
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "ERROR: '$PY' not found. Install Python >=3.8 (3.11 / 3.12 recommended)." >&2
  exit 1
fi

if [ ! -x "$VENV/bin/python" ]; then
  echo "Creating venv at $VENV ..."
  "$PY" -m venv "$VENV"
fi
VPY="$VENV/bin/python"

echo "Installing $PIN (pulls chromadb, kuzu, numpy, openai, ... — may take a few minutes) ..."
"$VPY" -m pip install --upgrade pip >/dev/null
"$VPY" -m pip install "$PIN"

if ! "$VPY" -c "import hy_memory" 2>/dev/null; then
  echo "ERROR: hy_memory installed but failed to import in $VPY." >&2
  echo "If you are on Python 3.13/3.14, try:  PYTHON=python3.12 sh setup.sh" >&2
  exit 1
fi
echo "OK: hy_memory importable from $VPY"

cat <<'EOF'

✓ HY Memory bridge venv ready.

Next steps:
  1. hermes memory setup        # choose 'hy_memory', enter your API keys
  2. hermes gateway restart     # load the provider into the gateway
  3. hermes memory status       # should show Health OK + VDB / Embed / LLM lines

The bridge auto-starts the SDK server (python -m hy_memory.server) on first recall.
EOF
