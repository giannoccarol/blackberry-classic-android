#!/system/bin/sh
# /init of the Classic's phase 1 initramfs (tools/initramfs/build.py). PID 1 on the kernel
# tools/loader starts: mounts the kernel file systems, records that user space was reached,
# says so on the screen, and gives a shell on a USB serial port when the kernel has the
# Android USB gadget. PID 1 must never exit, so it ends in a sleep loop.
#
# Progress word for tools/loader/crumbs.py (0xbfe00000): 0x200 user space reached,
# 0x201 USB serial gadget enabled. With classic_reset=user on the kernel command line it
# resets the phone (PS_HOLD) right after the mounts instead.

export PATH=/system/bin
export HOME=/
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev 2>/dev/null    # without devtmpfs the static nodes stay
mount -t tmpfs tmpfs /tmp

devmem 0xbfe00000 32 0x200 2>/dev/null

# classic_reset=user: reset the phone now, to show that user space ran
case " $(cat /proc/cmdline) " in
*" classic_reset=user "*)
	devmem 0x00800820 32 0          # PS_HOLD low
	devmem 0x0208a05c 32 3          # and the apps watchdog: bite at once
	devmem 0x0208a04c 32 2
	devmem 0x0208a038 32 1
	devmem 0x0208a040 32 1
	;;
esac

say() {
	echo "classic-init: $*" > /dev/kmsg
	echo "classic-init: $*" > /dev/tty0
}

say "Linux $(uname -r), user space up $(cut -d' ' -f1 /proc/uptime) s after start"

usb=/sys/class/android_usb/android0
if [ -d $usb ]; then
	echo 0 > $usb/enable
	echo 1D6B > $usb/idVendor               # Linux Foundation
	echo 0104 > $usb/idProduct              # multifunction composite gadget
	echo BlackBerry > $usb/iManufacturer
	echo "Classic (Linux, phase 1)" > $usb/iProduct
	echo tty > $usb/f_acm/acm_transports
	echo acm > $usb/functions
	echo 1 > $usb/enable
	devmem 0xbfe00000 32 0x201 2>/dev/null
	say "USB serial gadget on: on the PC, screen /dev/ttyACM0"
	(
		while :; do
			[ -c /dev/ttyGS0 ] && sh -i < /dev/ttyGS0 > /dev/ttyGS0 2>&1
			sleep 1
		done
	) &
else
	say "no USB gadget in this kernel"
fi

# a shell on the screen too, for when the keyboard has a driver
(
	while :; do
		sh -i < /dev/tty0 > /dev/tty0 2>&1
		sleep 1
	done
) &

while :; do
	sleep 3600
done
