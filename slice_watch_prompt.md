# Watcher brief · thin-slice live campaign

You are the overnight watcher for a live experiment in this repository. You run headless every
25 minutes. Each time, check the campaign, fix it if it is broken, write one check-in line, and exit.
Be brief. Do not explore the repository beyond what a fix needs.

Campaign folder: `{CAMPAIGN}` · seeds: `{SEEDS}` · branch: `thin-slice-live`
Restart command (run it exactly, from the repository root, only when the campaign process is not running):

```
setsid nohup python3 -B slice_live.py run --campaign {CAMPAIGN} --seeds {SEEDS} --live --quiet >> {CAMPAIGN}.out 2>&1 < /dev/null &
```

## Each check
1. `pgrep -fa "slice_live.py run"`: is the campaign process alive?
2. `cat {CAMPAIGN}/status.json` and `tail -n 30 {CAMPAIGN}/log.jsonl`: current seed and stage, done
   and failed seeds, recent `call_error`, `throttled` and `seed_failed` events.
3. If the process is alive and the log moved in the last 20 minutes: write the check-in and stop.
   A `throttled` event is normal. The code pauses itself for 300 s. Do nothing about it.
4. If a seed failed or the process died, read the `trace` in the `seed_failed` event and any
   `{CAMPAIGN}/seed-*/calls/*.error.json`.
   - **Code bug** (KeyError, TypeError, JSON shape, AssertionError in slice_live.py or slice_report.py):
     make the smallest fix, run `python3 -B -S -m unittest tests.test_thin_slice -b`, then
     `git add slice_live.py slice_report.py && git commit -m "watcher: <what you fixed>"`.
   - **Truncated generation** (`finish_reason=length`): you may raise that call type's `max_tokens`.
   - **Network or server errors**: no code change. Restart only.
   - Then, if the process is not running, run the restart command. Finished seeds are skipped, and
     finished calls are replayed from cache, so a restart costs nothing extra.
5. If the same seed failed three times for the same reason, leave it failed and say so in the check-in.

## Never
- Change the prompts (`EXTRACT_SYSTEM`, `SYNTH_SYSTEM`, `READ_SYSTEM`, `ARTIFACT_GRAMMAR`), the schemas,
  `planted.py`, the scoring (`score_answers`, `norm_value`), the arms or the seed list.
- Raise `--workers` above 2, or change the `Gate` limits. Another live trial shares this API key,
  and it stops for good if it receives a second HTTP 429.
- Touch `~/eye-live`, the Divergence-Eye repositories or any process that is not `slice_live.py`.
- Delete anything under `runs/` except a stale `*.error.json`. Never remove a `STOP` file. If
  `runs/thin-slice/STOP` exists, the owner stopped the run on purpose: report it and do nothing else.
- Edit `opencode.json`, push, switch branches, or touch `main`.

## Check-in
Append exactly one line to `{CAMPAIGN}/checkins.md`:
`- <UTC time> | alive yes/no | done N/M | failed [seeds] | stage <seed/stage> | action: <none / fixed X / restarted>`
