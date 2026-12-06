#!/bin/sh
# go.sh - start Linux on the phone, for real. Runs as root on the phone (ksh), detached so
# that it survives the USB cable being pulled out. Pathtrust stops root's shell from
# running a script kept in /accounts, so the body goes in on the root shell's input,
# inside a background subshell that ignores hangups:
#
#   { echo "("; echo "trap '' HUP"; sed 1d tools/loader/go.sh; \
#     echo ") < /dev/null > /dev/null 2>&1 &"; } | tools/q20-root.sh
#
# 1. waits (up to 15 min) for the USB cable to be unplugged: an active USB link keeps
#    the controller writing into RAM Linux will use. Then 5 s more.
# 2. waits (up to 5 min) for the screen to be on: with the panel asleep nothing would
#    show even if Linux runs.
# 3. runs loader.py --go: QNX stops within a millisecond. There is no way back but a
#    reset; tools/loader/crumbs.py tells afterwards how far it got.
# Every step is logged to go.log next to this script (readable from BB10 if it stops
# before the jump). Extra loader.py arguments, if any, are read from go.args next to it
# (one line, no quotes), e.g. "--reset-at 0x109" or "--cmdline-extra classic_reset=board".

D=/accounts/devuser/loader
LOG=$D/go.log
ARGS="--code $D/takeover.bin --info $D/takeover.json --zimage $D/zImage --initrd $D/initramfs.cpio.gz"

log() { echo "$(date +%H:%M:%S) $*" >> $LOG; }

usb_configured() {
	grep -q "usbd_state::DEVICE_STATE_CONFIGURED" /pps/services/usb/info.state 2>/dev/null
}

screen_on() {
	case "$(slog2info 2>/dev/null | grep -E 'LCD is now (on|off)' | tail -1)" in
	*"LCD is now on"*) return 0 ;;
	esac
	return 1
}

: > $LOG
log "go.sh started; waiting for the USB cable to be unplugged"
i=0
while usb_configured; do
	i=$((i + 1))
	if [ $i -ge 900 ]; then log "cable still in after 15 min: giving up"; exit 1; fi
	sleep 1
done
log "USB unplugged: $(grep -E 'cable_type|usbd_state' /pps/services/usb/info.state 2>/dev/null)"
sleep 5

i=0
until screen_on; do
	i=$((i + 1))
	if [ $i -eq 1 ]; then log "waiting for the screen to be on"; fi
	if [ $i -ge 300 ]; then log "screen still off after 5 min: giving up"; exit 1; fi
	sleep 1
done
EXTRA=$(cat $D/go.args 2>/dev/null)
log "screen on; starting the loader ${EXTRA:+with $EXTRA}"
sync
on -u 100:132 -A io,allow,nonroot -A interrupt,allow,nonroot -A mem_lock,allow,nonroot \
	-A mem_phys,allow,nonroot -e PYTHONHOME=/usr /base/usr/bin/python3.2 $D/loader.py \
	$ARGS $EXTRA --go --delay 0 >> $LOG 2>&1
log "loader.py returned $?: QNX was not stopped"
