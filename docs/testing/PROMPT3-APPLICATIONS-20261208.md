# Prompt 3 Native Applications — Acceptance Record

**Status: PARTIAL.** The five application entry points and backend services are
implemented and covered by regression tests. Final-image guest interaction
confirmed important flows in each application, but visual defects and
unverified workflows remain. This record does not claim Prompt 3 complete.

## Implementation delivered

- **PK Files:** GTK file browser with navigation, list/grid, search, sorting,
  hidden-file control, common file actions, trash/restore, properties and
  Gio-based open behavior. Service tests cover traversal rejection, symlinks,
  staged copy, no-overwrite moves, trash and restore.
- **PK Settings:** appearance, display, network, sound, microphone, Bluetooth,
  power, notifications, input, account/security, storage and About pages.
  Device and service controls use system backends and report unavailable
  hardware truthfully. The package does not claim privileged account or package
  management.
- **PK System Monitor:** procfs CPU/memory/swap/uptime/load/process data,
  filesystem and network counters, hardware details and safe same-user SIGTERM.
- **PK Store:** installed dpkg catalog, repository metadata search and APT
  simulation preview. Package install/remove remains disabled without a
  dedicated privileged helper.
- **PK Text Editor:** terminal-backed Nano integration and text MIME defaults.
- Desktop wrappers, application entries, package dependencies, image packaging,
  Sway/panel entry points, architecture and per-app docs, and regression tests
  were added.

## Regression and image

- Full regression command: `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs`
- Result after the final source fix: **291 passed, 1 skipped**.
- The skipped test is the host-side Sway parser check in
  `scripts/tests/test_sway_session.py`: the WSL test host has no `sway` parser
  installed. The final guest did start Sway and its serial log records config
  parsing and output detection, but this does not substitute for the missing
  host parser test.
- `git diff --check`: passed after implementation changes (re-run before
  commit).
- Rootfs archive:
  `build/output/verification-20261208-prompt3-apps1/rootfs-output/pk-os-rootfs-20261208_173259.tar.zst`
  SHA-256 `088279dde5401bae7704ed1a761823bdf9d6ad028ca86b62ecf0483ef03f528a`.
- Final rebuilt image:
  `build/output/verification-20261208-prompt3-apps1/pk-os-sway-final3.raw`
  SHA-256 `63f6326c859cdc2ea9f291ae6ca81d942d0558e29165c39be32f3d35d4e9ef26`.
  It was assembled after the final source cleanup and booted as an OVMF QEMU
  snapshot with 1536 MiB RAM at 1280x800. The exact final3 image was verified
  to reach the desktop and captured in `guest-run-final3/final3-desktop.png`.
  The richer app interactions below were captured on the immediately previous
  build from identical functional source; the only subsequent source edit
  removed trailing blank lines. QEMU reported KVM acceleration. This is a VM
  result, not a host hardware, GPU, or performance benchmark.

## Final-image guest evidence

All interactions used the in-repository local RFB/QMP helper. No browser or
Chrome session was opened. Both test VMs were shut down through QMP ACPI
powerdown; each runner's tracked cleanup completed.

- Evidence directory:
  `build/output/verification-20261208-prompt3-apps1/guest-run-final/`
- Serial log: `qemu-boot.log`; per-input record: `ui-input-evidence.json`;
  screenshot captures are retained as `.ppm` and reviewed `.png` files.
- `final-desktop-after-boot.png`: desktop, panel and dock visible.
- Exact final3 image boot screenshot: `guest-run-final3/final3-desktop.png`;
  final3 serial log: `guest-run-final3/qemu-boot.log`.
- `files-runtime.png`, `files-new-folder-dialog.png`,
  `files-folder-created.png`: PK Files opened beside PK Terminal; a real
  `Prompt3Acceptance` folder was created under `/home/pkos` and appeared in the
  listing.
- `settings-status.png`, `settings-sound.png`,
  `settings-volume-changed.png`: PK Settings opened. The sound control changed
  PipeWire volume from 1.00 to 0.64 and displayed 0.64 afterward. This is a
  real backend value change. Reopen persistence was not checked.
- `system-monitor-runtime.png`, `monitor-processes.png`: live CPU, memory,
  uptime and filesystem values plus the guest process table were visible.
- `store-runtime.png`: 381 installed package records were displayed.
- `text-editor-runtime.png`, `text-editor-file-verified.png`: Nano opened in a
  separate PK Text Editor window, saved `/tmp/pk-prompt3-editor.txt`, and the
  terminal read back `PK OS native editor acceptance`.
- The serial log contains non-fatal AT-SPI service warnings and a GTK Adwaita
  symbolic pixbuf warning in PK Store. It contains no recurrence of the fixed
  `Gtk.Label.set_border_width` crash.

## Failures and remaining acceptance

- The first guest image exposed `Gtk.Label.set_border_width`, which is absent
  on the GTK version in the image. The label now uses widget margins. The
  initial failed image remains preserved as
  `pk-os-sway.raw` with SHA-256
  `26136f99139932ece565b76efd25fc4ae2f7da346470d8168d021d1cfac137ea`;
  the corrected source was rebuilt and the exact final image above was tested.
- PK Files and PK Store displayed horizontal clipping in tiled windows at
  1280x800; PK Settings' lower navigation also needs a responsive/scroll review.
  These visible layout defects block visual acceptance.
- Wofi `drun` search for “PK Files” displayed no matching entry in the guest.
  Direct terminal launches worked, so desktop-entry discoverability is not
  accepted.
- Guest verification did not cover rename/copy/move/trash/restore/open/search
  in Files; Settings display/network/microphone/DND/persistence; process
  termination or all Monitor pages; Store search/simulation; alternate
  resolution; or app state after logout/reboot. No destructive package action
  was attempted.
- QEMU performance was not benchmarked. The guest used the QEMU virtual display
  and software pixman compositor; no GPU acceleration or physical device
  capability is claimed. The run had 1536 MiB guest RAM and KVM CPU
  acceleration.
- Prompt 2 remains independently **PARTIAL** per
  `docs/testing/PROMPT2-COMPLETION-20261208.md`; Prompt 3 does not close its
  multi-window, notification, workspace, or broader visual acceptance.

## Publication

Prompt 3 implementation commit: `5441515530131dcd16504fa3b4efcb6088fd3110`
(`Build native PK desktop application suite`). After the push,
`git ls-remote origin refs/heads/main` returned that same commit. The preceding
local Prompt 2 documentation commits are preserved; no history reset or rewrite
was used.

## Prompt 3.1 continuation — 2026-12-09

**Status remains PARTIAL.** This continuation fixed Wofi discovery and responsive
layout defects and tested the final rebuilt image. It does not satisfy all
Prompt 3.1 acceptance requirements. The historical findings above describe the
earlier Prompt 3 image; final10 below is the newer exact image.

- Session units now set `XDG_DATA_HOME` and `XDG_DATA_DIRS`; five app desktop
  entries use explicit `/usr/bin` Exec/TryExec paths and launcher metadata.
  Wofi uses `--allow-images`. The root cause was an empty session
  `XDG_DATA_DIRS`, confirmed in the guest. All five entries were searched and
  launched through Wofi on final10 at 1280×800. At 800×600 each app also
  appeared in the launcher matrix; the 1024×768 matrix used final10 but had
  multiple accumulated tiled windows, so it is not evidence of clean individual
  app layouts at that size.
- Files toolbar is two columns with four primary actions and a “More actions”
  menu containing Cut, Paste, Duplicate, Move to Trash, Restore, Properties,
  Grid/List and Trash. The menu opened in the two-window 800×600 guest.
  A folder was created through the Files GUI and verified from a guest Terminal.
  Other Files operations remain unverified. Its file list is compressed in
  narrow multi-window tiling.
- Native app windows now request a 360×280 minimum instead of 680×480. Files,
  Settings, Monitor and Store use narrower layouts, wrapping controls,
  ellipsized table cells and scroll containers. The dock reserves a 96 px
  layer-shell zone. Settings is tiled so Sway uses the usable work area.
  Screenshots were reviewed at 1280×800, 1024×768 and 800×600; narrower tiled
  arrangements still clip Files/Store content and are a visual blocker.
- On exact final10, Quick Settings opened and the Sound slider moved from 1.00
  to 0.70; later guest UI keyboard input changed it again. `wpctl status`
  showed the PipeWire Dummy Output at 0.55, matching the panel header at
  readback. The close button dismissed the panel; a clean close/reopen refresh
  check remains unverified. Network, brightness, Bluetooth and night light
  displayed as unavailable, while AC power reported no battery. Microphone
  toggle, persistence, DND, display, network, Bluetooth and power actions
  remain unverified. New screenshots include
  `final10c-controls-open2.png`, `final10c-controls-volume-changed.png`,
  `final10c-wpctl-status.png` and `final10c-panel-dismissed.png` in the guest
  evidence directory.
- Exact final image:
  `build/output/verification-20261209-prompt31/final10/pk-os-sway.raw`,
  SHA-256 `07f1ce76cbc3494677081431e9df65b443b53d0b02c736832a08e7294ab8f74b`.
  It was booted with OVMF/QEMU snapshot mode, 1536 MiB RAM and KVM CPU
  acceleration. The guest used virtio-vga and the Pixman software renderer;
  no GPU acceleration or host hardware performance is claimed.
- Screenshots, QMP/RFB step records and serial log are under
  `build/output/verification-20261209-prompt31/final10/guest/`. The contact
  sheet `visual-review-contact.png` was reviewed. `qemu-boot.log` records Sway
  startup and output detection without app traceback. Nonfatal RTKit and
  AT-SPI service warnings remain. The QEMU VM received QMP `system_powerdown`
  and its runner exited cleanly.
- Full regression after the final source change:
  **296 passed, 1 skipped**. The skipped host test is the Sway parser check
  (`scripts/tests/test_sway_session.py`), because WSL lacks the `sway` parser;
  the guest started Sway and reported its output config. `git diff --check`
  passed. No Chrome/browser interaction was used.
- Prompt 2 remains independently **PARTIAL**. Prompt 3.1 remains **PARTIAL**:
  full Files operations, Settings service matrix and persistence, Monitor
  comparison/process-signal behavior, Store search/simulation/error handling,
  editor save/readback on final10, and clean two-window layouts at all target
  resolutions remain outstanding. See
  `docs/testing/PROMPT3-1-COMPLETION-ACCEPTANCE.md` for the requirement table.

## Prompt 3.2 update — 2026-12-09

Status remains **PARTIAL**. Source improvements include adaptive Files places/actions, Settings page picker/refresh and safer volume redraw behavior, Store search/details/index reporting, Monitor CPU accounting and narrow table scrolling. Candidate final1 guest evidence covered package search/details, Settings volume backend readback/refresh, and Files folder creation. Exact final2 image verified 1280×800 boot/shutdown, launcher search for `files`, and a two-window Files view with Home Places selected. Final2 SHA-256 is `f4680edc2faef6b2cc088494860e9e1bc2945e1561f5ac445cb606fd2aff75a5`.

The full Files operation matrix, final2 Settings backend refresh, Monitor source/action checks, Store APT simulations and failure paths, final-image editor workflows, and clean one/two/three-window screenshots at all requested resolutions remain unverified. Full regression is 300 passed, 1 skipped; the host Sway parser is absent. The exact inventory remains partial for these requirements.

## Prompt 3.3 continuation — 2026-12-10

Status remains **PARTIAL**. The unchanged Prompt 3.2 final2 image received additional 1280×800 guest tests. PK Files GUI created/renamed/copied/duplicated/moved/trash-restored files, rejected a same-name copy without overwriting, surfaced `/root` permission denial, showed properties, and toggled/searched hidden files. Nano-backed PK Text Editor saved a new temporary file and edited a selected Files item; guest Terminal read back contents. Settings theme selection was observed but preference-file readback/reopen was not completed. Monitor, Store, full Settings backend acceptance and the requested responsive/window lifecycle matrix remain incomplete. Regression: 300 passed, 1 skipped because the WSL host lacks `sway`. Full matrix is in `PROMPT3-3-COMPLETION-ACCEPTANCE.md`.
