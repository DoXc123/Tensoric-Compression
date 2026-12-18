#!/bin/sh
# One fixed continuation. Never clear a STOP, overwrite an existing run, or launch on status.
set -eu
umask 077
cd "$(dirname "$0")/.."
old="$PWD/runs/load-20261217.JM9vNyCl"
new="$PWD/runs/widths-20261217"
unit=tensoric-widths-20261217
export PATH="$HOME/.local/bin:$PATH"

compare_archives() {
    ./competition/compare_widths.sh --workers "${WIDTH_WORKERS:-4}" --capped 128000 --wide 3200000 \
        --sizes 300000 1000000 2000000 3000000 4800000 8000000 \
        --layouts plain tensoric --reuse-scale "$old/scale" "$@"
}

case "${1:-status}" in
    plan) compare_archives ;;
    status)
        if [ ! -e "$new/plan.json" ]; then
            echo "Paired archive continuation has no plan on disk yet."
            exit 0
        fi
        python3.12 -B - "$new" <<'PY'
import sys,json
from pathlib import Path
from competition.overnight import inspect,load
root = Path(sys.argv[1])
audit = inspect(root,True)
audit["saved_arms"] = len(list((root/"arms").glob("*.json")))
if (root/"status.json").exists():
    audit["workers"] = load(root/"status.json").get("workers",{})
print(json.dumps(audit,indent=2))
sys.exit(bool(audit["issues"]))
PY
        ;;
    start)
        [ "${2:-}" = --live ] || { echo "start requires --live"; exit 2; }
        [ ! -e "$new" ] || { echo "Existing continuation. Inspect status and checkpoint."; exit 1; }
        ./competition/overnight.sh verify | python3.12 -B -c '
import sys,json
r=json.load(sys.stdin)
if (r["controller"] or r["stopped"] or any(
        s["active"] or s["issues"] or s["pending"] or s["stopped"]
        or not s["status"].startswith("complete") for s in r["stages"])):
    sys.exit("Wait for verified completion of the original queue, or investigate the stop.")'
        [ -f "$old/summary.json" ] || { echo "Original summary missing"; exit 1; }
        systemd-run --user --collect --unit="$unit" --property=UMask=0077 --setenv="WIDTH_WORKERS=${WIDTH_WORKERS:-4}" \
            --property="WorkingDirectory=$PWD" "$PWD/competition/continue_widths.sh" run --live
        ;;
    run)
        [ "${2:-}" = --live ] && [ -n "${INVOCATION_ID:-}" ] || exit 2
        compare_archives --live "$new" >/dev/null
        ;;
    stop)
        [ -d "$new" ] || exit 1
        touch "$new/STOP"
        ;;
    replay)
        [ -f "$new/comparison.json" ] || { echo "No finished comparison."; exit 1; }
        compare_archives --replay "$new" > "$new/replay.tmp"
        python3.12 -B - "$new" <<'PY'
import sys
from pathlib import Path
from competition.overnight import load, digest
root=Path(sys.argv[1])
replay, actual, check = [load(root/name) for name in ("replay.tmp","comparison.json","checkpoint.json")]
if check.get("comparison_sha256") != digest(actual) or check["audit"]["issues"]:
    sys.exit("Invalid or unsettled checkpoint")
for key in ("plan","system_sha256","comparisons","summary"):
    if actual[key] != replay[key]:
        sys.exit("Offline replay differs in " + key)
(root/"replay.tmp").replace(root/"replay.json")
print("Verified paired replay", replay["summary"])
PY
        ;;
    raw)
        ./competition/compare_widths.sh --replay "$old/scale" \
            --sizes 300000 1000000 2000000 3000000 4800000 8000000
        ;;
    *) echo "Use status, plan, start --live, stop, replay, or raw"; exit 2 ;;
esac
