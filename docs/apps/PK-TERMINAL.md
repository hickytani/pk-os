# PK Terminal

PK Terminal is the `pk-terminal` desktop application backed by Debian's
Wayland-native `foot`. The wrapper replaces itself with Foot, starts in the
user's home directory unless an explicit working directory is provided, and
forwards arguments as an argv vector without a shell. Foot supplies the real
interactive shell, input/output, scrollback, selection and clipboard
integration. Independent `pk-terminal` launches create independent terminal
windows; Sway manages focus and close behavior.

The packaged Foot configuration sets DejaVu Sans Mono, the PK dark palette,
terminal title, padding and xterm-256color. Users can override standard Foot
options and their shell environment. Tabs, an in-terminal search UI, runtime
font-size controls and a graphical font/theme preferences page are not
implemented. No AI or remote service executes terminal commands.

Text documents opened from PK Files are routed through `pk-text-editor`. Its
typed wrapper starts nano in Foot and passes selected file paths as separate
arguments; it does not interpret file contents as commands.

`shell/tests/test_terminal.py` verifies home-directory defaulting, explicit
directory forwarding, missing-foot errors and process replacement behavior.
Guest lifecycle acceptance is listed in the Prompt 3 report.
