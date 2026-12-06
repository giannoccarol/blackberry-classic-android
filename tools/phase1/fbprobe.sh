#!/usr/bin/env bash
# Run fbprobe.py on the phone, only if the screen is on (see fbprobe.py). Read-only.
set -euo pipefail
tools=$(cd "$(dirname "$0")/.." && pwd)
"$tools/q20-ssh.sh" 'cat > /accounts/devuser/fbprobe.py' < "$(dirname "$0")/fbprobe.py"
"$tools/q20-root.sh" <<'SH'
last=$(slog2info 2>/dev/null | grep -E "LCD is now (on|off)" | tail -1)
echo "last screen state: $last"
case "$last" in
  *"LCD is now on"*)
    on -u 100:132 -A io,allow,nonroot -A mem_phys,allow,nonroot -e PYTHONHOME=/usr \
      /base/usr/bin/python3.2 /accounts/devuser/fbprobe.py ;;
  *) echo "screen is not on: not touching MDP registers" ;;
esac
rm -f /accounts/devuser/fbprobe.py
SH
