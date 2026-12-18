#!/bin/sh
# The detached controller and its children use the same Python installation.
set -eu
umask 077
cd "$(dirname "$0")/.."
if [ -d runs/overnight-libs ]; then
    export PYTHONPATH="$PWD/runs/overnight-libs"
    export TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache"
fi
exec python3.12 -B competition/overnight.py "$@"
