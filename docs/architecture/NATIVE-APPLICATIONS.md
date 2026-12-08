# PK Native Applications

## Architecture

PK Files, PK Settings, PK System Monitor and PK Store are GTK 3 applications
that share the PK theme tokens and the PK desktop's Wayland conventions. Each
has a normal application window, its own stable Wayland application ID, a
desktop entry, and an allowlisted launcher script. GTK's `NON_UNIQUE` app
registration permits independent windows from separate process launches.
Sway owns focus, tiling, movement and close behavior; the dock matches the
application ID to the desktop entry's `StartupWMClass`.

The UI lives in `shell/src/ui/native_apps.py`. Typed, unprivileged operations
live in `shell/src/ui/native_services.py`. Service methods take structured
values and construct fixed argument arrays; they never pass user text to a
shell and never elevate privileges. UI errors are shown to the user and logged
to `~/.local/state/pk-os/native-apps.log`.

The current PK GTK design tokens are applied from the persisted theme choice
in `~/.config/pk-os/desktop.json`. Focus outlines are explicit. GTK controls
retain standard tab, arrow, Enter and Space navigation. Each window supports
Ctrl+Q; PK Files also supports Ctrl+R, Ctrl+C/X/V, Alt+Left/Right and Backspace.

## Boundaries

- Filesystem work runs as the logged-in user. Creates use exclusive creation;
  copies stage to a temporary sibling and install with Linux
  `renameat2(RENAME_NOREPLACE)`; moves use the same no-replace operation and
  fall back to staged copy/delete across devices. If atomic no-overwrite moves
  are unavailable, the operation fails closed.
- PK Files uses XDG Trash under the user's data directory. Cross-filesystem
  trash is reported unsupported. Delete and Trash operations require an
  explicit confirmation in the UI.
- System Monitor reads procfs, sysfs and filesystem usage. Process exit sends
  SIGTERM only after confirmation and only for a current-user process. Critical
  session processes are protected; escalation to SIGKILL is not implemented.
- Settings uses explicit per-user backends (PipeWire, NetworkManager,
  `wlr-randr`, BlueZ, Mako and sysfs). Controls are disabled or shown
  unavailable if the backend or device is missing. User and security changes
  remain read-only without a PolicyKit helper.
- Store reads the dpkg database and configured APT indexes. APT simulation is
  read-only. Install/remove commits are disabled until a narrow, authorized
  package helper and transaction confirmation flow exist.

## Packaging and verification

`scripts/build-rootfs.sh` and `scripts/assemble_phase2e_disk.py` install the
same wrappers and desktop entries. The PK Settings desktop entry remains
`pk-control-center.desktop` as a compatibility alias so only one PK Settings
entry appears in the launcher. Unit tests cover file safety, procfs metrics,
process-signal safeguards, package-name validation, desktop metadata and
builder integration. Guest acceptance results are tracked separately in
`docs/testing/PROMPT3-APPLICATIONS-20261208.md`.
