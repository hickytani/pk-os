# Prompt 1 Final Verification — 2026-12-08

## Source and test result

The verified source is commit `0a564833fc46a98ac1e0eaac2c4b32fe5dbb7662` on
`main`. The complete Python suite passed: **258 passed, 1 skipped** in 23.20 s.
The skip is `scripts/tests/test_sway_session.py:83`, because the native Sway
parser is not installed on the test host. `git diff --check` was clean before
this documentation update.

Run from the repository root in WSL:

```bash
python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs
```

## Final disk image

The image was freshly assembled from the verified source commit using the
same-day cached Debian graphical rootfs archive. Rootfs bootstrapping itself
was not repeated. The build command was:

```bash
python3 scripts/assemble_phase2e_disk.py \
  --output build/output/verification-20261208-prompt1-final-0a56483/pk-os-sway.raw \
  --rootfs-tar build/output/verification-20261208-prompt1/pk-os-rootfs-20261208_094654.tar.zst \
  --session sway
```

Assembly succeeded. The 2,726,297,600-byte image has SHA-256
`e7f6c121fe50b6b18579d98d47add227d8a9ef4c4e14ef84342fc6a13d324553`; its
`SHA256SUMS` manifest and an independent Windows hash agreed. The GPT contains
a 256 MiB EFI partition and a 2.3 GiB Linux root partition.

## Guest acceptance

Two snapshot runs used OVMF, KVM, 768 MiB, two CPUs, and 1280x800 output. Both
booted Linux 6.1.0-50-amd64 and Sway 1.7/wlroots 0.15.1 to `Session ACTIVE`.
Sway used the Pixman software renderer; GPU acceleration was not verified.

Using direct RFB input, the Terminal button opened a real `foot` surface. QMP
text commands showed the working directory `/home/pkos`, normal command output,
and an exit status of 1 after `false`. `Super+Return` opened a second terminal;
focus switched between the shell and terminal; `Super+Q` closed the focused
terminal while the other remained usable. Holding `Super+Return` for 1.5 seconds
created exactly one additional terminal, with no launch storm.

Both guests shut down through QMP powerdown after the interaction checks. Logs
recorded `poweroff.target` and `reboot: Power down`; each QEMU runner exited 0.

Evidence is under
`build/output/verification-20261208-prompt1-final-0a56483/`:

- `logs/disk-build.log` and `logs/SHA256SUMS` record image assembly and hash.
- `logs/qemu-boot.log` records the first boot, terminal I/O, and shutdown.
- `logs/focus-run/qemu-boot.log` records the focus, second-terminal, close, and
  second shutdown run.
- `logs/interactive/` and `logs/focus-run/interactive/` contain the screenshots,
  including `terminal-io-final.png`, `two-terminals.png`,
  `held-shortcut.png`, `focus-switched.png`, and `one-terminal-remains.png`.

## Limits and remaining work

- noVNC HTTP readiness was checked, but browser WebSocket input was not tested.
- RFB text entry mangled some punctuation, so exact command text was sent via
  QMP. RFB pointer activation worked; a QMP tablet click did not reliably launch
  the application.
- The dashboard clips when tiled beside terminals. `foot` also logged a missing
  Noto Sans Regular monospace font warning.
- PID/window reconciliation, workspaces, resize/move behavior, other hardware
  backends, independent-device testing, and broader product requirements remain
  open in the [product requirements inventory](PRODUCT-REQUIREMENTS-INVENTORY.md).
