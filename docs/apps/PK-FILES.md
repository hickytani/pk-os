# PK Files

PK Files is a GTK file manager launched with `pk-files`. It opens in the
current user's home directory and provides Home, common XDG folders, filesystem
root and detected mounted volumes in its sidebar. The editable address field,
breadcrumb segments, Up, Back, Forward and Refresh navigate actual folders.

The list and icon grid share a live model. List columns sort by name, type,
size and modified time. Search walks the current directory without following
symlinked folders, and hidden entries can be shown explicitly. Files open
through GIO's default application association; they are never executed by PK
Files. Text documents use the PK Text Editor entry, which opens them in Foot
with nano. The `nano` package is included in the base image.

Create, rename, copy, cut, paste, duplicate, move, properties and multi-item
selection operate on the real filesystem as the logged-in user. Copy/paste
clipboard state is currently local to the running PK Files window. The Trash
view uses the user's XDG Trash and can restore items when original paths are
available. Permanent delete is available in the service layer, but the normal
UI uses confirmed Trash moves. Existing names are never silently overwritten.
Cross-device Trash is reported unsupported. Multi-device moves use staged
copy and remove the source only after the destination is installed.

Directory permission errors are surfaced in the status and an error dialog.
No privileged file helper is used. The app does not yet implement drag and
drop; other file types depend on an installed GIO application association.
