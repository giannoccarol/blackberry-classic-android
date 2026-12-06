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
