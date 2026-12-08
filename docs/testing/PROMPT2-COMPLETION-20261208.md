# Prompt 2 Desktop Completion Attempt — 2026-12-08

## Internal command-line guest continuation (2026-12-08)

**Status remains PARTIAL.** To avoid interrupting the user's host desktop, this
continuation used the existing QEMU OVMF snapshot guest with local RFB/QMP
input and HMP screenshots. No Chrome/noVNC browser interaction was used in
this continuation. These direct guest checks are not counted as browser
acceptance.

- Exact image tested: `build/output/verification-20261208-prompt2-final2/pk-os-sway.raw`
- SHA-256 verified before boot:
  `f749c3ca25aa4d3e6815abd1127af232e5df82e5fe6641b45d5659c53b3e65c1`
- Direct-input evidence: `build/output/verification-20261208-prompt2-internal/`
- Input sequence log: `ui-input-evidence.json`; guest serial log:
  `qemu-boot.log`; HMP screenshots: `desktop-initial.ppm`,
  `controls-open-2.ppm`, `volume-changed.ppm`, `microphone-toggled.ppm`,
  `controls-reopened-2.ppm`.
- Controls opened visibly after a panel click (`panel event name='quick'`,
  launched PID 903, then mapped `PK Quick Settings` at 487x610). No traceback or
  Quick Settings exception was found in this guest log.
- Clicking the volume scale changed the surface readout from 1.00 to 0.38;
  the panel then showed `Audio · 0.38 [MUTED]` after the microphone was toggled.
  The surface changed from `Microphone · live` to `Microphone · muted`.
- NetworkManager, backlight, Bluetooth adapter and color-temperature service
  were unavailable in this VM; the respective controls were visibly disabled.
  The surface reported no battery. Those unavailable actions were not counted
  as supported controls.
- The close button dismissed the surface. Subsequent direct clicks did not
  produce a second `quick` panel event or a visible reopened surface. Reopen
  and persistence remain **unverified**. The guest log also has no `closed
  mode='quick'` line after dismissal, so process cleanup is unverified.
- Source was not changed and no image was rebuilt during this continuation.
  Dock, multi-window, workspace, notification/DND, smaller resolution and the
  20-state visual suite remain outstanding. Prompt 2 is not complete.
- Regression rerun: `python3 -m pytest shell/tests scripts/tests
  intelligence/tests -q -rs` — **273 passed, 1 skipped** in 11.04 seconds.
  The skip is `TestSwaySessionPackaging.test_sway_native_config_validation`,
  because the Sway parser is not installed on the WSL test host. `git diff
  --check` passed. The guest boot demonstrates the image's packaged Sway
  configuration loaded, but does not substitute for the skipped native parser
  validation.
- Guest shutdown was requested over QMP ACPI and the QEMU runner exited with
  status 0.
- Documentation commit: `faba58a3a11789a083c850753f3d33c6c9702916`
  (`Document internal Prompt 2 guest verification`). The push to `origin/main`
  could not authenticate: Git reported `could not read Username for
  'https://github.com': terminal prompts disabled`. The remote commit is
  therefore **not verified**; local `main` is ahead by this documentation
  commit. The prior remote commit remains the verified base
  `7755bc1da4131ba6b4a69261d11fa234b341521b`.

## Final continuation verification (2026-12-08)

**Status: PARTIAL.** The immediate Quick Settings crash was fixed and the
rebuilt image was tested in Chrome noVNC. The panel click opened a visible
Quick Settings surface and the guest log records the panel event and GTK
window mapping with no exception. The full Prompt 2 acceptance is not complete.

### Image and guest evidence

- Image: `build/output/verification-20261208-prompt2-final2/pk-os-sway.raw`
- Size: 2,726,297,600 bytes; SHA-256
  `f749c3ca25aa4d3e6815abd1127af232e5df82e5fe6641b45d5659c53b3e65c1`
- QEMU: OVMF, KVM, 768 MiB, 2 CPUs, 1280x800, snapshot mode. The guest
  renders through virtio VGA with Pixman software rendering; GPU acceleration
  and performance benchmarks are not claimed.
- Evidence directory:
  `build/output/verification-20261208-prompt2-final2/browser-run/`
- Screenshots: `desktop-after-settings-noVNC.jpg` and `quick-settings-backend-changed.jpg`.
- Serial/boot and shutdown log: `qemu-boot.log` (copied from
  `build/output/qemu-boot.log`). The log records `panel event name='quick'`,
  the launched surface, `mapped mode='quick' title='PK Quick Settings'`,
  and a clean guest shutdown. No Quick Settings traceback was logged.

### Quick Settings acceptance

| Check | Result | Evidence / limitation |
|---|---|---|
| Click Controls and open the surface | Pass once | Browser pointer interaction visibly opened the panel; guest log records event and mapping. |
| Volume action | Pass | Slider moved to 77; the Quick Settings label immediately re-read and displayed `Volume: 0.77`; Swaybar updated to 0.77. |
| Microphone mute action | Pass | Surface changed from “Microphone · live” to “Microphone · muted”; Swaybar changed to “Microphone muted” on its next refresh. |
| Dismissal | Pass via close button | The visible close button removed the panel. Outside-click dismissal was inconsistent across runs. |
| Close and reopen; confirm state is re-read | Unverified | The later Controls click did not produce a second logged panel event, so persistence across a reopen is not claimed. |
| Unsupported devices | Pass for rendered availability | Network service, backlight, Bluetooth adapter, and color-temperature service were reported unavailable/disabled; no battery was reported. |

The final2 image was booted in snapshot mode and shut down through the QEMU HMP
`system_powerdown` command. The runner exited with status 0. The previous guest
log exposed the crash (`CompletedProcess` used as text); the final2 guest log
shows the corrected surface mapping and updated backend readouts without a
Quick Settings exception.

### Remaining Prompt 2 acceptance

| Area | Current result |
|---|---|
| Launcher search and application launch | Browser keyboard search for `xterm` and visible XTerm launch passed in the preceding fresh image containing the same launcher changes. It was not repeated in final2. Duplicate UXTerm/Foot helper entries were hidden by desktop ID. |
| Dock launch, pin/unpin, persistence, live/focused state | Unit-tested in part; guest acceptance outstanding. |
| Two independent app windows and focus switching | Unverified on this final image. |
| Workspace creation/switch/move | Unverified in the guest. |
| Tiled/floating, resize, maximize/restore, close | Unverified in the guest. |
| Real notification, dismissal, Mako history, DND | Unit coverage exists; guest acceptance outstanding. |
| 1280x800 | Idle desktop and Quick Settings reviewed. |
| Smaller resolution and 20-state visual suite | Not run; no claim of responsive/visual acceptance. |
| Browser pointer/keyboard | Controls pointer actions passed. Launcher text entry/application launch passed in the preceding image; broad input acceptance is incomplete. |
| Performance | Not measured. The final2 guest logged 19.723 seconds to systemd “Startup finished”; this is boot timing, not desktop-ready or app latency. CPU/RAM idle, launch, switch and animation metrics were not captured. |

The guest reached Sway and displayed the configured desktop in this image,
which demonstrates that the packaged Sway config was parsed for session
startup. The test-host-native parser test remains skipped because `sway` is not
installed in WSL; see the test command below. Renderer and hardware limits
above apply to all visual evidence.

Required final regression for this continuation: `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs` — **273 passed, 1 skipped**. The one skip is
`TestSwaySessionPackaging.test_sway_native_config_validation`, gated on a host
`sway` executable. `git diff --check` passed after the documentation update.

The launcher/Controls correction and tests are included in the Prompt 2
implementation commit. Prompt 2 remains PARTIAL and must not be treated as
accepted complete.

### Git publication

- Prompt 2 implementation commit: `9ab522c7f0293b6cbe071345aae45f904e57f7ba`
  (`Fix desktop launcher and quick settings feedback`).
- Push result: `origin/main` accepted the commit; at verification the local
  `HEAD` and `origin/main` both resolved to that commit. The documentation
  update in this report is committed as a descendant of the implementation.

## Earlier candidate record (historical; superseded by final continuation above)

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
