# Prompt 2 Desktop Shell Milestone — 2026-12-08

This is a verified implementation milestone, **not completion of Prompt 2**.
The remaining scope is listed below and in the
[product requirements inventory](PRODUCT-REQUIREMENTS-INVENTORY.md).

## Source and validation

Started from `ad60c00` on `main`. The final Python suite passed: **260 passed,
1 skipped**. The skip is native Sway config validation because `sway` is not
installed on the WSL test host. `git diff --check` passed.

```bash
python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs
```

The final image was freshly assembled from the updated repository using the
same-day cached Debian graphical rootfs archive; rootfs bootstrap was not
repeated. Image:
`build/output/verification-20261208-prompt2/pk-os-sway.raw` (2,726,297,600
bytes), SHA-256
`fabd6b819fb34971747dc04891671d9e6362ce301bb27bf1c01cb4cfd53bdf46`.

QEMU used OVMF, KVM, 768 MiB, two CPUs, 1280x800 output and snapshot mode. The
guest runs Sway 1.7/wlroots 0.15.1 with Pixman software rendering. No GPU
acceleration, startup benchmark, idle-resource benchmark or animation benchmark
is claimed.

## Implemented and observed

- Sway now owns the idle desktop instead of auto-opening the GTK dashboard.
  The workspace is a plain PK slate surface, with Swaybar at the top.
- Swaybar shows the real Sway workspace buttons, a PK launcher button, a clock,
  and a task strip built from the compositor's actual window tree. Focused tasks
  receive a different color. Its click event handler issues a Sway focus command.
- `Super+D` opens the installed-application launcher. Wofi search accepted the
  text `terminal`; the real installed XTerm entry launched on Enter.
- `Super+Tab` opens a window selector from Sway's live tree; the final-image
  screenshot showed the actual XTerm title and workspace. Its focus command
  targets the selected Sway container ID. `Super+grave` opens the live workspace
  selector. Both are normal floating windows; keyboard search and Escape
  dismissal worked. Selecting between two clients remains to be verified.
- `Super+Return` continues to launch the independent foot-backed PK Terminal.
  A separate snapshot run displayed two independent foot clients and two
  corresponding task entries in the panel.
- `Super+comma` opens the GTK Control Center as a floating window. It retains the
  existing assistant, diagnostics and settings functions.
- The Sway session no longer runs with debug logging in normal operation. The
  task strip refreshes from Sway every five seconds and updates the clock once
  per minute.
- The final guest was powered off through its systemd shell command; QEMU exited
  with status 0.

Screenshots and run records are under
`build/output/verification-20261208-prompt2/finalcheck/interactive/` and
`build/output/verification-20261208-prompt2/final/interactive/`. The latter
includes `desktop-idle.bmp`, `application-launcher.bmp`, `launched-terminal.bmp`,
and `window-switcher.bmp`. The `.ppm` captures and UI action record are kept
beside them.

## Open requirements; Prompt 2 is not complete

- The idle desktop is blank apart from the panel. There is no PK wallpaper, file
  icons, desktop context menu, or background/theme settings.
- The task strip is a running-window list, not a pinned dock; pin/unpin,
  minimized state, application grouping and removal behavior are absent.
- The GTK Control Center still contains the Main/Code/Settings dashboard and
  large Hey PK panel. Moving it off startup reduces ordinary desktop clutter,
  but does not satisfy the requested shell redesign or assistant redesign.
- The panel reports actual workspaces, running windows and time only. Network,
  audio, battery, notifications, power status, notification history, DND and
  connected quick settings are not implemented as integrated shell surfaces.
- The window/workspace menus use Sway IPC, but workspace overview/previews,
  persistent workspace creation/removal, window move/resize acceptance,
  minimize/restore, maximize, crash recovery and keyboard-only accessibility
  have not received the requested acceptance coverage.
- Only the idle desktop, launcher search, launched terminal, live window menu,
  and workspace menu were reviewed. The 20-state light/dark, resolution, scale,
  tiled/floating, notification, quick-settings, Files, Settings and Hey PK visual
  suite remains outstanding. The existing Control Center design is visibly old.
- The terminal still emits a Noto Sans Regular monospace warning. The app
  launcher lists several installed Debian terminal entries in addition to PK
  Terminal; native PK Files, Settings, System Monitor and Store applications are
  not yet available.
- Browser WebSocket keyboard and pointer input was not tested. Direct RFB/QMP
  interaction is the evidence here.

Prompt 3 can establish shared native application-window conventions and deliver
PK Files, Settings, System Monitor and Store. The desktop-specific gaps above
remain Prompt 2 work and must not be treated as closed by that app milestone.
