#!/usr/bin/env bash
# Run the shell commands given on stdin as root on the phone.
#
# Uses the setuid helper /base/bin/__root that rooted BB10 builds mount on /base/bin
# (package sys.data.getroot). The helper reads its commands from stdin; "-c" gives no output.
#
#   echo 'ls -l /dev/emmc' | tools/q20-root.sh
set -euo pipefail

exec "$(dirname "$0")/q20-ssh.sh" /base/bin/__root
