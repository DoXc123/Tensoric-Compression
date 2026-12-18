#!/bin/sh
set -eu
umask 077
cd "$(dirname "$0")/.."
if [ -d runs/overnight-libs ]; then
    export PYTHONPATH="$PWD/runs/overnight-libs"
    export TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache"
fi
exec python3.12 -B -m competition.compare_widths "$@"
