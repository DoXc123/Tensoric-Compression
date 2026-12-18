#!/bin/sh
# Overnight watcher: every 25 minutes run headless OpenCode on Savant with slice_watch_prompt.md.
# Usage: setsid nohup sh slice_watch.sh runs/thin-slice/NAME 101-140 > runs/thin-slice/NAME.watch.out 2>&1 &
# Needs ./opencode.json (git-excluded, holds the Savant provider and key). Stops when the
# campaign has finished with no failed seeds, or when runs/thin-slice/STOP exists.
set -u
CAMPAIGN="$1"
SEEDS="$2"
INTERVAL="${WATCH_INTERVAL:-1500}"
cd "$(dirname "$0")" || exit 1
while :; do
  if [ -e runs/thin-slice/STOP ]; then echo "$(date -u +%FT%TZ) STOP present, watcher exits"; exit 0; fi
  if [ -f "$CAMPAIGN/status.json" ] && python3 - "$CAMPAIGN/status.json" <<'EOF'
import json, sys
s = json.load(open(sys.argv[1]))
sys.exit(0 if s.get("finished") and not s.get("failed") else 1)
EOF
  then echo "$(date -u +%FT%TZ) campaign finished cleanly, watcher exits"; exit 0; fi
  PROMPT=$(sed -e "s#{CAMPAIGN}#$CAMPAIGN#g" -e "s#{SEEDS}#$SEEDS#g" slice_watch_prompt.md)
  echo "$(date -u +%FT%TZ) watcher check starts"
  OPENCODE_DISABLE_MODELS_FETCH=true timeout 1200 "$HOME/.opencode/bin/opencode" run \
    --format json --model savant/subq-savant-1.4 "$PROMPT" > "$CAMPAIGN.watch.last.jsonl" 2>&1
  echo "$(date -u +%FT%TZ) watcher check ends with exit $?"
  tail -n 1 "$CAMPAIGN/checkins.md" 2>/dev/null
  sleep "$INTERVAL"
done
