# hook

Test material for the BB10 boot hook (see `docs/bb10-boot.md`).

- `nvutil-test.sh`: stand-in for `/base/bin/nvutil`, which BB10's `startup.sh` runs at boot
  if present. It appends one line to `/accounts/devuser/hooktest.log` and exits 1.
- `test.spec`: rcfs spec for an image holding only that file.

```bash
tools/rcfs/rcfs.py build hooktest.rcfs tools/hook/test.spec
tools/rcfs/rcfs.py ls hooktest.rcfs
```

Mounting by hand on the phone (`/base/bin/mount -r -t rcfs IMAGE DIR`) works but pathtrust
will not let root run the file; at boot it has to come through a system data package.

## Boot hook proxy

- `proxygen.py REAL OUT.c FUNC...`: C source of a forwarding proxy (ARM trampolines to the
  real library, resolved by a constructor) whose `hook()` only logs to `/tmp/hookproxy.log`.
- `build-slog2-proxy.sh REAL_LIBSLOG2 OUTDIR`: list `libslog2.so.1`'s functions and build
  the proxy with the Native SDK.

Install on the phone, as root:

```sh
L=/apps/sys.fuse.gYABgOQWagv3fU6DN3PbYTsScIM/native/lib
cp libslog2.so.1 $L/ && chown apps:10040 $L/libslog2.so.1 && chmod 555 $L/libslog2.so.1
```

Remove with `rm $L/libslog2.so.1` and a reboot.
