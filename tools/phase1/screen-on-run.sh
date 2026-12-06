#!/usr/bin/env bash
# Run a display probe or test on the phone, only while the screen is on (fbprobe.py and
# dsiprobe.py only read; kicktest.py writes). Waits up to WAIT seconds (default 120) for the
# system log to say the screen is on, so it can be started first and the phone woken afterwards.
#
#   tools/phase1/screen-on-run.sh tools/phase1/dsiprobe.py
set -euo pipefail
tools=$(cd "$(dirname "$0")/.." && pwd)
probe=${1:?usage: $0 PROBE.py}
name=$(basename "$probe")
wait_s=${WAIT:-120}
"$tools/q20-ssh.sh" "cat > /accounts/devuser/$name" < "$probe"
"$tools/q20-root.sh" <<SH
i=0
while :; do
  last=\$(slog2info 2>/dev/null | grep -E "LCD is now (on|off)" | tail -1)
  case "\$last" in *"LCD is now on"*) break ;; esac
  i=\$((i + 1))
  if [ \$i -ge $wait_s ]; then echo "screen did not come on in $wait_s s: not touching display registers"; break; fi
  sleep 1
done
echo "last screen state: \$last"
case "\$last" in
  *"LCD is now on"*)
    sleep 2
    on -u 100:132 -A io,allow,nonroot -A mem_phys,allow,nonroot -e PYTHONHOME=/usr \
      /base/usr/bin/python3.2 /accounts/devuser/$name ;;
esac
rm -f /accounts/devuser/$name
SH
