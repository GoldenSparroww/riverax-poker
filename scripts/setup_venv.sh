#!/bin/sh

set -eu

MIN_MAJOR=3
MIN_MINOR=10
cd "$(dirname "$0")/.."

CHECK="import sys; sys.exit(0 if sys.version_info >= ($MIN_MAJOR, $MIN_MINOR) else 1)"

if [ -d .venv ] && ! .venv/bin/python -c "$CHECK" 2>/dev/null; then
    echo "setup_venv: .venv is broken or older than $MIN_MAJOR.$MIN_MINOR, recreating" >&2
    rm -rf .venv
fi

if [ ! -d .venv ]; then
    PY=""
    for cand in python3.14 python3.13 python3.12 python3.11 python3.10 python3 python; do
        if command -v "$cand" >/dev/null 2>&1 && "$cand" -c "$CHECK" 2>/dev/null; then
            PY=$cand
            break
        fi
    done
    if [ -z "$PY" ]; then
        echo "setup_venv: Python >= $MIN_MAJOR.$MIN_MINOR not found" >&2
        exit 1
    fi
    "$PY" -m venv .venv
fi

.venv/bin/python -m pip install -q -r tests/requirements.txt -r app/client/requirements.txt
touch .venv/.ready
