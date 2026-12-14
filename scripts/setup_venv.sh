#!/usr/bin/env bash
# Prepares a virtual environment with Python 3.10 using uv.
# Usage: setup_venv.sh <venv directory> [requirements file]
set -euo pipefail

PYTHON_VERSION="3.10"
VERSION_CHECK="import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
VENV_DIR="${1:?usage: setup_venv.sh <venv directory> [requirements file]}"
REQUIREMENTS="${2:-}"
VENV_PY="$VENV_DIR/bin/python"

# Add uv to PATH (important for ZCU AFS)
export PATH="$HOME/.local/bin:$PATH"

# Check uv
if ! command -v uv >/dev/null 2>&1; then
   echo "Installing uv..."
   curl -LsSf https://astral.sh/uv/install.sh | sh
   export PATH="$HOME/.local/bin:$PATH"
fi

# Remove a broken or too old virtual environment
if [ -d "$VENV_DIR" ] && ! "$VENV_PY" -c "$VERSION_CHECK" 2>/dev/null; then
   echo "Removing $VENV_DIR (broken or older than $PYTHON_VERSION)..."
   rm -rf "$VENV_DIR"
fi

# Install Python if missing
if ! uv python find "$PYTHON_VERSION" >/dev/null 2>&1; then
   echo "Installing Python $PYTHON_VERSION..."
   uv python install "$PYTHON_VERSION"
fi

# Create virtual environment if missing
if [ ! -x "$VENV_PY" ]; then
   echo "Creating virtual environment..."
   uv venv "$VENV_DIR" --python "$PYTHON_VERSION"
fi

# Install dependencies
if [ -n "$REQUIREMENTS" ]; then
   echo "Installing dependencies..."
   uv pip install --python "$VENV_PY" -r "$REQUIREMENTS"
fi

echo "Virtual environment ready: $VENV_PY"
