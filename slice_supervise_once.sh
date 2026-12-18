#!/bin/sh
# One supervisor pass, started by cron every 15 minutes. Restarts the campaign if its process is
# gone, then runs headless Sonnet once with slice_supervise_prompt.md. Sonnet picks up from
# checkins.md. Honors runs/thin-slice/STOP and exits once the campaign has finished cleanly.
cd /home/user/projects/Tensoric-Compression || exit 1
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
C=runs/thin-slice/night
S=1-60
[ -e runs/thin-slice/STOP ] && exit 0
if pgrep -f "claude -p # Supervisor brief" >/dev/null; then exit 0; fi  # previous pass still running
if python3 -c "import json,sys; s=json.load(open('$C/status.json')); sys.exit(0 if s.get('finished') and not s.get('failed') else 1)" 2>/dev/null; then
  python3 -B slice_report.py $C > /dev/null; exit 0
fi
if ! pgrep -f "slice_live.py run --campaign $C" >/dev/null; then
  echo "$(date -u +%FT%TZ) cron: campaign process missing, restarted" >> $C/checkins.md
  setsid nohup python3 -B slice_live.py run --campaign $C --seeds $S --live --quiet >> $C.out 2>&1 < /dev/null &
fi
PROMPT=$(sed -e "s#{CAMPAIGN}#$C#g" -e "s#{SEEDS}#$S#g" slice_supervise_prompt.md)
timeout 840 claude -p "$PROMPT" --model sonnet --allowedTools "Bash" "Read" "Edit" "Write" "Grep" "Glob" > $C.sup.last.txt 2>&1
