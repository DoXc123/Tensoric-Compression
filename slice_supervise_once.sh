#!/bin/sh
# Existing quarter-hour cron entry. The prompt travels over stdin so the gate cannot
# mistake the supervisor's command line for a second Savant job.
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"
[ "$#" -gt 0 ] || set -- --cron
exec python3 -B slice_supervise.py "$@"
