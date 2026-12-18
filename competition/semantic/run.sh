#!/bin/sh
set -eu
cd "$(dirname "$0")/../.."
if [ -d runs/overnight-libs ]; then
    export PYTHONPATH="$PWD/runs/overnight-libs"
    export TIKTOKEN_CACHE_DIR="$PWD/runs/overnight-token-cache"
fi
case "${1:-}" in
    pilot|screen|prepare|audit) module=$1; shift; exec python3.12 -B -m "competition.semantic.$module" "$@" ;;
    plan|fixture|verify|replay) mode=$1; shift; exec python3.12 -B -m competition.semantic.experiment "$mode" "$@" ;;
    *) echo "Use pilot, screen, prepare, audit, plan, fixture, verify or replay" >&2; exit 2 ;;
esac
