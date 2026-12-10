# Prompt 3.1 — Native Applications Completion & Guest Acceptance

**Decision: PARTIAL.** The discoverability fix and several guest operations pass
on the exact final image. Visual responsiveness is improved, but crowded tiled
layouts still clip content, and many required application workflows were not
verified. Prompt 3 and Prompt 2 remain independently PARTIAL.

## Final image and evidence

- Final image: `build/output/verification-20261209-prompt31/final10/pk-os-sway.raw`
- SHA-256: `07f1ce76cbc3494677081431e9df65b443b53d0b02c736832a08e7294ab8f74b`
- The same hash was calculated on the ext4 build artifact and the preserved
  workspace copy. The image booted through OVMF/QEMU in snapshot mode with
  1536 MiB guest memory and KVM CPU acceleration. The display used virtio-vga
  and the Pixman software renderer; no GPU acceleration or hardware performance
  is claimed.
- Exact-image evidence: `build/output/verification-20261209-prompt31/final10/guest/`
  - `qemu-boot.log`: serial startup, Sway service and output detection; no
    native-app traceback was found. Nonfatal RTKit and AT-SPI warnings remain.
  - `ui-input-evidence.json` and the per-flow `*.json` files record guest input.
  - `*.ppm` screenshots and reviewed `*.png` captures include the desktop,
    all five app launcher launches at 1280×800, app views at 1024×768 and
    800×600, the Files More actions menu, Files folder creation and terminal
    readback. `visual-review-contact.png` is the reviewed app/resolution sheet.
  - Exact-image Quick Settings evidence from the additional final10 boot:
    `final10c-controls-open2.png` shows the surface and truthful unavailable
    device/service states; `final10c-controls-volume-changed.png` shows the
    volume slider at 0.70; `final10c-wpctl-status.png` shows the PipeWire
    Dummy Output at 0.55 after subsequent guest UI keyboard input; and
    `final10c-panel-dismissed.png` shows dismissal. The panel header and guest
    `wpctl status` agreed at 0.55. A clean close/reopen refresh check was not
    completed, so persistence/reopen remains unverified.
  - Final guest shutdown was requested using QMP ACPI `system_powerdown`; the
    QEMU runner exited cleanly.
- Interaction used the repository's local RFB/QMP tools. No Chrome or browser
  session was opened.

## Changes implemented

- Set `XDG_DATA_HOME` and `XDG_DATA_DIRS` explicitly in both graphical session
  units. The guest investigation found `XDG_DATA_DIRS` empty while desktop files
  and executables existed.
- Made the six PK launcher desktop entries use explicit `/usr/bin` `Exec` and
  `TryExec` paths, plus generic names and search keywords. Enabled Wofi app
  icons with `--allow-images`.
- Reduced the GTK app minimum window size and reworked Files, Settings, Monitor
  and Store with wrapping controls, ellipsized table cells, scroll containers
  and narrower sidebars. Files keeps four primary actions and places the
  remaining operations in a “More actions” menu. The dock reserves a 96 px
  layer-shell work area. Settings uses normal Sway tiling so it receives the
  remaining workspace area.
- Added regression tests for launcher environment/metadata, Wofi icon support,
  responsive app layout and dock work-area reservation.

## Acceptance results

| Area | Result | Evidence and remaining work |
|---|---|---|
| Launcher discovery | **PASS** | All five apps were searched and launched from Wofi at 1280×800 and 800×600. The final10 1024×768 run also launched each entry, but accumulated tiled windows make that a poor standalone layout acceptance. Icons and names appeared in the launcher. |
| PK Files | **PARTIAL** | “More actions” opened and displayed Cut, Paste, Duplicate, Move to Trash, Restore, Properties, Grid/List and Trash. GUI-created `/home/pkos/PK31-Acceptance` was confirmed from the guest Terminal. Rename/copy/move/trash/restore/open/search/sort/hidden/properties/error/traversal operations remain untested. Narrow tiles still constrain the file listing and some right-side controls. |
| PK Settings | **PARTIAL** | On the exact final10 image, Quick Settings opened. The volume slider moved from 1.00 to 0.70; subsequent guest UI keyboard input changed it again, and `wpctl status` showed the PipeWire Dummy Output at 0.55, matching the panel header. Network, brightness, Bluetooth and night light were truthfully reported unavailable; AC power reported no battery. The close button dismissed the panel. Clean close/reopen refresh, mic toggle, DND, display settings, and backend persistence remain unverified. |
| PK System Monitor | **PARTIAL** | Overview rendered CPU, memory, swap, uptime, load and root filesystem values; tabs for Processes, Filesystems, Network and Hardware were visible. No source-value comparison, refresh behavior, safe SIGTERM, permission denial or detail-page acceptance was done here. |
| PK Store | **PARTIAL** | Installed catalog reported 381 records. Package-name/description search, empty/reset results, APT previews, offline/missing repo errors, invalid packages and privileged-action explanations remain untested. In narrow tiled layouts some columns are truncated. No package changes were attempted. |
| PK Text Editor | **PARTIAL** | PK Text Editor was discoverable and launched Nano from Wofi at the tested sizes. A save/readback was demonstrated on the prior Prompt 3 image, not repeated on final10. MIME association and safe/missing path behavior remain untested on final10. |
| Multi-window integration | **PARTIAL** | Terminal and Files were visible side by side at 800×600 and focus remained usable. Three-window captures show substantial clipping in Files/Store. Dock pinning, persistence, independent focus/close/reopen lifecycle and duplicate prevention remain unverified. |
| Responsive visual review | **PARTIAL** | Captures were made at 1280×800, 1024×768 and 800×600. The screenshots were reviewed via `visual-review-contact.png`; full-width screens fit more content, but small tiled arrangements clip Files/Store and compress Settings navigation. A clean, isolated five-app layout acceptance at each resolution remains outstanding. |
| Exact-image boot and shutdown | **PASS** | Final10 checksum above; OVMF guest reached desktop and was shut down with QMP ACPI powerdown. Guest Sway reported its output config. |

## Regression and security

- Command: `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs`
- Result after the final source change: **296 passed, 1 skipped**.
- The single skip is `scripts/tests/test_sway_session.py`'s host Sway parser
  test because `sway` is not installed on the WSL test host. The exact image
  started `pk-sway-session.service` and its serial log recorded Sway detecting
  the configured `Virtual-1` output; this is guest startup evidence, not a
  substitute for the missing host parser test.
- `git diff --check`: passed.
- Existing service tests continue covering traversal rejection, symlink handling,
  no-overwrite copy/move and trash behavior. This continuation did not rerun
  adversarial guest filesystem tests. Store install/remove remained disabled;
  no package changes were performed. Process termination was not exercised.

## Remaining blockers and publication

Prompt 3.1 is **PARTIAL**, not COMPLETE. The key remaining blockers are clean
responsive multi-window layouts, the Files operation matrix, Settings backend
and persistence coverage, Monitor source comparisons and safe process behavior,
Store search/simulation/error coverage, and final-image editor save/readback.
Prompt 2's own desktop, workspace and notification acceptance remains PARTIAL.

- Commit: `d1b139d9c2a39279d21098f33a9f74a8223b2b52`
  (`Improve PK app discovery and responsive layouts`).
- Pushed to `origin/main`; `git ls-remote origin refs/heads/main` returned the
  same full commit hash.
- Working tree was clean after the push.
- Follow-up documentation commit: `e59a04f3d924a1bd81f2fffef59e377d3f20fb0a`
  (`Record Prompt 3.1 remote verification`); it was pushed to `origin/main` and
  the remote ref matched that hash at that verification point. The additional
  final10 Settings evidence below is a later verification run.

## Prompt 3.2 continuation — 2026-12-09

Prompt 3.4 follow-up (2026-12-10) remains PARTIAL; see `PROMPT3-4-COMPLETION-ACCEPTANCE.md` for the bounded QEMU lifecycle fix, exact-image Monitor/Store evidence and remaining suite-wide blockers. The earlier Prompt 3.1 decision and its evidence are unchanged.

**Status remains PARTIAL.** Prompt 3.2 made additional app/service changes and tested a final2 image, but did not finish the requested end-to-end acceptance. See `docs/testing/PROMPT3-2-COMPLETION-ACCEPTANCE.md` for image hash, test totals, evidence locations and per-app blockers. Final2 hash: `f4680edc2faef6b2cc088494860e9e1bc2945e1561f5ac445cb606fd2aff75a5`; regression: 300 passed, 1 skipped. Candidate final1 evidence is clearly separated because it predates the last compact layout fixes.

## Prompt 3.3 continuation — 2026-12-10

**Status remains PARTIAL.** On the unchanged Prompt 3.2 final2 image (`f4680edcfae6b2cc088494860e9e1bc2945e1561f5ac445cb606fd2aff75a5`), guest RFB/QMP testing verified Files create/rename/copy/duplicate/cut-move/trash/restore/no-overwrite, hidden-file toggle/search, Properties and permission-denied feedback; Terminal independently read back test paths. Wofi launched Nano-backed PK Text Editor, which saved a new file and opened/edited a Files-selected file; Terminal read back their exact content. Evidence is under `build/output/verification-20261209-prompt33/final1/guest/` with Trash confirmation captures under `build/output/verification-20261209-prompt33/prompt33/final1/guest/`.

Settings theme selection was observed but persistent-file readback/reopen was incomplete. Monitor, Store, full Settings backend matrix, alternate-resolution/window-management cases and clean shutdown on this run remain outstanding. Full regression: 300 passed, 1 skipped (host Sway parser unavailable). See `PROMPT3-3-COMPLETION-ACCEPTANCE.md` for the per-application evidence matrix and limitations.

## Prompt 3.5 continuation — 2026-12-10

Prompt 3 remains **PARTIAL**. Final9 image `build/output/verification-20261210-prompt35/final9/pk-os-sway.raw` (SHA-256 `2cc09cdb7faec71990f41b3208761f004351dc0ef1af07fa2944eaabbfe9562c`) verified Files in a 1024×768 three-window layout, fixed the GTK Alt modifier runtime error, and shut down cleanly through the bounded QEMU supervisor. Full regression is 304 passed, 1 skipped (host lacks Sway parser). Settings persistence/backend, Monitor process actions, Store error/upgrade paths, Files safety workflows, Editor lifecycle, terminal cleanup, and the complete resolution/window matrix remain open. See `PROMPT3-5-FINAL-ACCEPTANCE.md`; Prompt 2 remains independently PARTIAL.
