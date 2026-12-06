#!/usr/bin/env bash
# Run fbprobe.py on the phone while the screen is on (see screen-on-run.sh). Read-only.
exec "$(dirname "$0")/screen-on-run.sh" "$(dirname "$0")/fbprobe.py"
