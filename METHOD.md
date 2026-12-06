# Method

These rules decide what we do on the phone, how a fact gets into the docs and what may be
published. When a rule gets in the way, change the rule here first, with the reason, then act.

## 1. The phone must always reach BB10

BB10 is our recovery. Every step keeps it bootable.

- **Read before writing.** Every phase starts with read-only work. A tool that only reads
  checks each request before sending it to the hardware (see `tools/emmcprobe/`).
- **Backup before anything can write.** The phase 0 backup of every eMMC region outside user0
  must exist, with checksums, before any code that can write the eMMC runs. nvram0 and
  cal_work0 hold per-phone data that no autoloader restores.
- **RAM first.** A new kernel boots with the eMMC driver off until phase 2.
- **Fence the eMMC.** The Linux eMMC driver refuses every write outside the sectors of the
  Android image files. The fence is tested with writes disabled before it is trusted.
- **Never write to:** boot0, boot1, the RIM partition table (LBA 40), nvram0, cal_work0, the
  unnamed region at LBA 81920-196607, dmi0, os0, os1, radio0. Most are not protected in
  hardware; the fence is the only thing between a kernel bug and a dead phone.
- **No eMMC register writes.** No CMD28/CMD29 (write protection), no EXT_CSD writes, no RPMB.
- **Keep the way out.** Autostart (phase 6) comes last, and only with a key that keeps BB10.

## 2. Evidence

- A fact goes into `docs/hardware/` only with its source: tool, exact command, phone model,
  OS version and date, and the raw output under `results/`.
- Every statement carries one of three labels: **verified** (measured on the phone),
  **inferred** (deduced from code, disassembly or another phone), **unknown**.
- Work of the day goes into `docs/journal/YYYY-MM-DD-topic.md`: what was tried, what came
  out, what is next. Failed attempts too, so nobody repeats them.
- When something was measured on one phone or one OS version only, say so.

## 3. Phases and exit tests

Work moves one phase at a time. A phase is done when its exit test in
[docs/roadmap.md](docs/roadmap.md) passes on a real phone and the result is written down.
Phases 4 and 5 can start in parallel once phase 1 gives a shell.

## 4. What never goes into git

- eMMC dumps and backups, `/proc/boot` copies, logs taken from a phone.
- Serial numbers and identifiers: eMMC PSN, IMEI, PIN, MAC addresses, BSN.
- Passwords, SSH keys, debug tokens. The device password lives in a local env file only.
- Proprietary files from BlackBerry or Qualcomm (BB10 images, drivers, configs, modem and GPU
  firmware, Android blobs). We publish what we learned from them (GPIO numbers, regulator
  voltages, addresses) and scripts that extract the files from the user's own phone.

`.gitignore` blocks the usual file types, but the rule is ours to keep: look at `git diff
--cached` before every commit.

## 5. Tools

- Read-only tools say so in their first line and refuse any request that is not a read.
- A tool that writes has `write` in its name, does a dry run by default, prints what it will
  touch and logs what it did.
- Tools run from the PC through `tools/q20-ssh.sh` and `tools/q20-root.sh`, so every command
  sent to the phone is in a script that can be reviewed.

## 6. Git and repositories

- Commit messages in English, one topic per commit.
- This repository holds the method, docs, tools and later the loader. The kernel
  (`android_kernel_blackberry_msm8960`) and the LineageOS device tree
  (`android_device_blackberry_classic`) get their own repositories when phase 1 and phase 4
  start. Proprietary blobs are never pushed.

## 7. Credits and licenses

- When we reuse code, configs, measurements or ideas from someone, they go into
  [CREDITS.md](CREDITS.md) with name, link and what we took.
- Our code is GPL-3.0. Kernel work is GPL-2.0. Anyone who publishes a kernel binary from this
  project publishes its source too.
