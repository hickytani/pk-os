# Prompt 2 Desktop Completion Attempt — 2026-12-08

This report records a substantial implementation milestone. **Prompt 2 is not
accepted as complete.** The final image boots the Sway desktop, but guest
interaction checks exposed application and panel actions that did not produce
the expected visible result. The full visual and window-management acceptance
suite also remains incomplete.

## Source and build

- Started at f0e7a79 on main, tracking origin/main.
- Fresh graphical rootfs archive:
  build/output/pk-os-rootfs-20261208_125604.tar.zst
  (SHA-256 0f43ae46cd6afd1356018446334c1ea35e9ebf6b05c1dc060892387d7139891e).
- Fresh Sway disk image:
  build/output/verification-20261208-prompt2-complete/pk-os-sway.raw
  (2,726,297,600 bytes; SHA-256
  7abb7e2591b58535b4aa27e74ea781c4cec9489d76be322ff3b315e22dab1ff7).
- QEMU used OVMF, KVM, 768 MiB, two CPUs, 1280x800, snapshot mode and
  Pixman software rendering. Guest logs identify Sway 1.7 / wlroots 0.15.1.
- Boot log: build/output/verification-20261208-prompt2-complete/browser-run/qemu-boot.log.
- Browser capture of the idle desktop:
  build/output/verification-20261208-prompt2-complete/browser-run/desktop-idle-noVNC.jpg.

The guest reached graphical.target and displayed the wallpaper, Swaybar and
GTK dock in Chrome noVNC. The wallpaper and dock were visually inspected at
1280x800. The top panel exposed live workspace, network, audio, microphone,
power, notification, controls, assistant and calendar indicators. Network was
truthfully shown as unavailable. QEMU reported PipeWire's BlueZ SPA missing,
so Bluetooth is unavailable in this image. No hardware battery was present.

## Changes implemented

- Added generated PK dark and light wallpapers, theme preference persistence,
  shared GTK/wofi tokens, and DejaVu Sans Mono foot configuration.
- Added a GTK layer-shell dock backed by installed desktop metadata and Sway
  window state, persisted pin data, app context-menu pin state, and launcher
  access. The dock replaces the previous duplicate running-window strip.
- Expanded the panel with backend-derived status blocks and surface entry
  points; network and power availability are reported from the guest.
- Added GTK surfaces for settings/display/system information, quick settings,
  notification controls, calendar, desktop menu and Hey PK. Added Mako and
  workspace menu/creation support.
- Added unit coverage for dock metadata and pin state, workspace creation
  validation, panel state, theme persistence and responsive sizing.

## Acceptance results and limits

- python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs:
  **269 passed, 1 skipped**. The skipped test requires the Sway parser on the
  test host; this WSL host does not have sway installed.
- git diff --check passed before documentation updates.
- Sway reached the graphical session and noVNC HTTP rendering worked. A pointer
  click opened the Wofi launcher. Browser Return dismissed it. Text entry
  into the guest search field was not confirmed: the attempted text did not
  appear in the field. This is not a successful browser keyboard acceptance.
- Wofi displayed installed entries, but clicking XTerm closed the launcher
  without a visible terminal. Clicking the Controls panel block did not produce
  a visible quick-settings surface. Those interactions are defects pending
  diagnosis, not acceptance.
- Quick settings toggles, a real guest notification, Mako history restore,
  DND, assistant approvals, dock pin/unpin, two-client window selection,
  workspace move/create, tiled/floating behavior, resize, minimize/restore,
  maximize and close/crash recovery were not accepted in this run. After the
  browser checks, QMP accepted an ACPI power-down request and the QEMU runner
  exited with status 0.
- Only the 1280x800 idle wallpaper/panel/dock and launcher visual state were
  reviewed. The requested 20-state light/dark, scale, resolution, app, window,
  notification and responsive-layout suite has not been completed.
- Browser input here used Chrome noVNC. No direct RFB/QMP interaction is counted
  as browser acceptance. WebSocket readiness/reconnect were not independently
  measured.
- The image uses Pixman software rendering. GPU acceleration, idle CPU/RAM,
  application latency, window-switch latency and animation performance were
  not measured. Systemd logged 24.307 seconds to Startup finished; this is
  boot timing and is not a desktop-ready benchmark.

## Remaining acceptance

The inventory remains Partial for the desktop, panel/dock, notification and
workspace requirements. In particular, launcher application execution and
panel surface activation must be made visibly reliable and retested in the
guest. The current Wofi listing also still shows multiple terminal entries.
Prompt 2 must not be treated as closed by this milestone.
