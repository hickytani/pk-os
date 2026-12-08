# PK-OS

An open-source, Linux-based OS prototype for x86-64 PCs, built on Debian with a GTK desktop and a local-first assistant.

[![License](https://img.shields.io/badge/license-GPL--2.0-blue.svg)](LICENSE) [![CI](https://github.com/hickytani/pk-os/actions/workflows/ci.yml/badge.svg)](https://github.com/hickytani/pk-os/actions/workflows/ci.yml)

## Current status — 2026-11-03

`main` is based on `eec7b95`; this worktree has uncommitted changes. The latest
fresh Sway image
(`build/output/verification-20261103-no-repeat/pk-os-sway.raw`, SHA-256
`b1456a831619561a772d38510ae88592bb1f6c2f56456f6433cb0c64bc3dadca`)
booted into the GTK desktop at 1280×800. A Sway `--no-repeat` guard made one
QMP `Super+Return` launch exactly one `foot` client in the guest trial. The
GTK Terminal button had also launched a real shell and accepted
`echo PKOS_BUTTON_OK` on the preceding exact image. The underlying input repeat
source is unresolved, and tiled multi-window layout still clips the shell.
Guest approval/cancel and clean UI shutdown passed. Browser-driven noVNC input
is untested. See the [latest acceptance record](docs/testing/ACCEPTANCE-MATRIX.md)
and [display report](docs/testing/DISPLAY-RELIABILITY-REPORT.md).

| Area | Verified status |
|---|---|
| Boot and preview | Current working-tree image reached Sway/GTK; QMP/HMP and VNC/noVNC TCP/HTTP checks passed. Browser WebSocket/input remains untested. |
| Desktop interaction | One QMP Sway shortcut launched one terminal with `--no-repeat`; GTK Terminal button and shell command passed on the prior image. The low-level repeat source remains unresolved. |
| Guest shutdown | Explicit GTK guest-only confirmation accepted; systemd reached `poweroff.target`, QEMU exited and ports/processes were cleaned up. |
| Visual quality | Idle desktop fits at 1280×800. Tiled multi-window state clips/narrows shell content. Historical 37.4% token-pixel metric is not a visual quality score. |
| Settings and diagnostics | Backend-unavailable states remain explicit; visible system metrics are guest sourced. Hardware controls and full monitoring are not accepted. |
| Hey PK | Deterministic/rule-based only. No neural inference, training, or model download occurred. |

## Hey PK and data status

- Deterministic intent/policy benchmark: 14/14 intent cases, 14/14 policy decisions, 2/2 adversarial rejections. This is not neural inference or model-quality evaluation.
- Dataset v2: 72 training-source examples and 34 held-out examples; checksums valid, IDs unique, zero train/eval ID overlap, zero normalized prompt duplicates/overlap, declared license GPL-2.0-or-later. This is a small baseline, not yet independently quality-reviewed.
- Training and neural inference were not run. Fresh `--preflight-only` measured 599,875,584 bytes available RAM (~572 MiB), 6,028,265,472 bytes free GPU memory, no local model/weights or model license, and missing `torch`, `transformers`, `datasets`, and `peft`. The conservative 4 GiB system-RAM gate blocks training; GPU memory does not substitute for it. No model was downloaded.

## Product direction

The first multi-window foundation is Sway, packaged as an opt-in session while Cage remains the boot default. The architecture decision and limits are in [ADR-005](docs/adr/ADR-005-native-desktop-foundation.md). A current-source Sway guest boot and separate `foot` shell are verified; the launch binding has a no-repeat guard, but more repeat and workspace testing is open. Files, functional hardware settings, full system monitoring, package management, local neural inference/training, secure updates, recovery, and public installation remain incomplete.

## Build and preview

Build a local image (requires root in Linux/WSL and the documented build inputs):

```bash
sudo python3 scripts/assemble_phase2e_disk.py --output build/output/pk-os-dev.raw
```

Start the isolated QEMU/noVNC preview:

```bash
./scripts/run-qemu.sh --image=build/output/pk-os-dev.raw --graphical --preview --snapshot --memory=768
```

On Windows, see `scripts/windows/preview.ps1`. Use the Settings shutdown control to test guest poweroff; `Ctrl-C` stops QEMU from the host and does not test guest shutdown.

## Checks

- Full Python suite: **242 passed, 1 skipped** — `python3 -m pytest shell/tests intelligence/tests scripts/tests -q`. The skip is native Sway config validation because Sway is not installed on the host. Current `git diff --check` is recorded with the acceptance report.

## Project direction

Boot reliability, a usable multi-window desktop, real allowlisted apps, verified hardware controls, privilege separation, secure updates/recovery, security hardening, reproducible release builds, and open-source distribution remain in scope. Phone/AOSP support is a future target. Screens and APIs alone do not count as completed system features.

## Documentation

- [Prompt 1 verification - 2026-12-08](docs/testing/PROMPT1-VERIFICATION-20261208.md)
- [Complete 27-item product requirements inventory](docs/testing/PRODUCT-REQUIREMENTS-INVENTORY.md)
- [Acceptance matrix](docs/testing/ACCEPTANCE-MATRIX.md)
- [Display reliability report and exact-build evidence](docs/testing/DISPLAY-RELIABILITY-REPORT.md)
- [Interactive preview guide](docs/development/INTERACTIVE-PREVIEW.md)
- [Development roadmap](docs/architecture/ROADMAP.md)
- [PK Intelligence architecture and preflight](docs/architecture/PK-INTELLIGENCE.md)
- [Security policy](SECURITY.md)

Licensed under GPL-2.0-or-later. See [LICENSE](LICENSE).
