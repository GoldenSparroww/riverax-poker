#!/usr/bin/env bash
set -euo pipefail

PYTHON_VERSION="3.10"
VENV_DIR=".venv"
VERSION_CHECK="import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"

cd "$(dirname "$0")"

# Add uv to PATH (important for ZCU AFS)
export PATH="$HOME/.local/bin:$PATH"

# Check uv
if ! command -v uv >/dev/null 2>&1; then
   echo "Installing uv..."
   curl -LsSf https://astral.sh/uv/install.sh | sh
   export PATH="$HOME/.local/bin:$PATH"
fi

# Remove a broken or too old virtual environment
if [ -d "$VENV_DIR" ] && ! "$VENV_DIR/bin/python" -c "$VERSION_CHECK" 2>/dev/null; then
   echo "Removing $VENV_DIR (broken or older than $PYTHON_VERSION)..."
   rm -rf "$VENV_DIR"
fi

# Install Python if missing
if ! uv python find "$PYTHON_VERSION" >/dev/null 2>&1; then
   echo "Installing Python $PYTHON_VERSION..."
   uv python install "$PYTHON_VERSION"
fi

# Create virtual environment if missing
if [ ! -x "$VENV_DIR/bin/python" ]; then
   echo "Creating virtual environment..."
   uv venv "$VENV_DIR" --python "$PYTHON_VERSION"
fi

echo "Client is ready, run: $VENV_DIR/bin/python main.py"
