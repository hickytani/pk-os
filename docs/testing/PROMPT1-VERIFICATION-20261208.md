# Prompt 1 Verification - 2026-12-08

## Scope

This record covers the working-tree implementation milestone for Prompt 1. It supersedes no earlier guest evidence; those records remain valid as historical acceptance evidence.

## Implemented

- Added `ApplicationLifecycle` desktop-entry discovery and process supervision for allowlisted applications. Compositor dispatch is recorded as `STARTING`; it does not fabricate a running window from an accepted IPC request.
- Integrated lifecycle launch/failed state and window records with the headless and GTK shell surfaces.
- Added a 250 ms duplicate-window launch guard to application button/key paths while retaining later intentional launches.
- Added RFB held-key tracking so duplicate key-down or duplicate key-release packets are not sent twice.
- Preserved `Sway --no-repeat` for compositor shortcuts; it remains a compositor-level repeat guard, not a global key-repeat disable.

## Focused validation

- The existing working-tree record reports `68` Windows Python tests with `2` platform-native skips before the final lifecycle-state correction and its three regression tests.
- Those tests could not be rerun in this session: Python is not installed on Windows and Ubuntu WSL returns `E_ACCESSDENIED`.
- `git diff --check` passes. The new lifecycle regression tests remain unexecuted here.

## Fresh image and guest evidence

- Rootfs build and fresh Sway disk assembly completed successfully. Build logs, manifests, and checksum file are preserved in `build/output/verification-20261208-prompt1/`.
- Disk: `pk-os-sway.raw`, 2,726,297,600 bytes, SHA-256 `5cd7ad6d183ceeb1d0f544d1849e669094a97adbc3579ea951be52651f1b972b`.
- The image hash was independently recomputed on Windows and matches `SHA256SUMS`.
- `build/output/qemu-boot.log` records UEFI boot, Linux 6.1.0-50, systemd userspace, `pk-sway-session.service`, Sway 1.7/wlroots 0.15.1, and a later `foot` Wayland toplevel. Sway explicitly selected the Pixman renderer; virtio GPU presence is not evidence of acceleration.
- The image predates the final source correction that keeps compositor-accepted launches in `STARTING` and removes synthetic window records; rebuild before treating this source commit as image-verified.
- The available serial log does not establish pointer behavior, terminal command/output, a second intentional terminal launch, or a clean guest shutdown. No screenshot or complete shutdown artifact was captured for this run.

## Not claimed

- noVNC/browser WebSocket input from this stage
- pointer and clean guest shutdown on the fresh image
- GPU/virgl acceleration (renderer logged as Pixman)
- neural training or inference
- installer, signed updates, recovery, or full native application suite
