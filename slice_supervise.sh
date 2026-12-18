#!/bin/sh
# Overnight supervisor: every 15 minutes run headless Claude Code (Sonnet) with
# slice_supervise_prompt.md. Sonnet uses no Savant slot.
# Usage: setsid nohup sh slice_supervise.sh runs/thin-slice/NAME 101-140 > runs/thin-slice/NAME.sup.out 2>&1 < /dev/null &
# Stops when the campaign has finished with no failed seeds, or when runs/thin-slice/STOP exists.
set -u
CAMPAIGN="$1"
SEEDS="$2"
INTERVAL="${SUPERVISE_INTERVAL:-900}"
cd "$(dirname "$0")" || exit 1
while :; do
  if [ -e runs/thin-slice/STOP ]; then echo "$(date -u +%FT%TZ) STOP present, supervisor exits"; exit 0; fi
  if [ -f "$CAMPAIGN/status.json" ] && python3 - "$CAMPAIGN/status.json" <<'EOF'
import json, sys
s = json.load(open(sys.argv[1]))
sys.exit(0 if s.get("finished") and not s.get("failed") else 1)
EOF
  then
    python3 -B slice_report.py "$CAMPAIGN" > /dev/null
    echo "$(date -u +%FT%TZ) campaign finished cleanly, report written, supervisor exits"; exit 0
  fi
  PROMPT=$(sed -e "s#{CAMPAIGN}#$CAMPAIGN#g" -e "s#{SEEDS}#$SEEDS#g" slice_supervise_prompt.md)
  echo "$(date -u +%FT%TZ) supervisor check starts"
  timeout 900 claude -p "$PROMPT" --model sonnet \
    --allowedTools "Bash" "Read" "Edit" "Write" "Grep" "Glob" \
    > "$CAMPAIGN.sup.last.txt" 2>&1
  echo "$(date -u +%FT%TZ) supervisor check ends with exit $?"
  tail -n 1 "$CAMPAIGN/checkins.md" 2>/dev/null
  sleep "$INTERVAL"
done
