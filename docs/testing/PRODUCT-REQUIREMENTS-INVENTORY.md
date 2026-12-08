# PK-OS Product Requirements Inventory

Status vocabulary: implemented, partial, source-only, not-started, and blocked. This inventory is evidence-driven and is carried across future prompts.

| # | Requirement | Existing implementation | Remaining work | Dependencies | Verification method | Acceptance condition | Status |
|---|---|---|---|---|---|---|---|
| 1 | Bootloader, kernel and lifecycle | mmdebstrap rootfs, systemd-boot, kernel manifest, QEMU/UEFI scripts | Independent-device testing and recovery lifecycle | OVMF, Debian kernel, verified ESP | Fresh disk build and serial boot | Boot, login, shutdown and reboot pass on test hardware/VM | Partial |
| 2 | Wayland multi-window | Sway 1.7, Swaybar, compositor-driven workspace and window switch menus | Multi-client focus/move/resize/floating, minimize/restore and crash recovery remain unaccepted | Sway IPC, foot, GTK | Native config and final-image interaction | Independent clients, focus, move/resize, close and workspace switch | Partial |
| 3 | PK Desktop and design system | PK wallpaper, top status panel, bottom GTK layer-shell dock, theme tokens and dedicated surface source | Panel and application surface activation defects; full responsive/theme/visual acceptance remains | GTK, Sway, app lifecycle | Unit tests, QEMU image and noVNC | Responsive, accessible, truthful desktop surfaces | Partial |
| 4 | Panel, dock, launcher, switcher | Live workspace panel, installed-app Wofi launcher, persisted dock pins, Sway IPC window/workspace menus | Guest launch behavior, pin/unpin and multi-window selector acceptance remain | Sway IPC, desktop entries | Unit tests and final-image browser interaction | Real running/focused app state | Partial |
| 5 | Notifications, quick settings, workspaces | Mako integration, DND/notification surfaces, live workspace overview and validated workspace-name creation | No guest notification/quick-settings/workspace interaction acceptance; Mako history is limited | Mako, GTK, Sway IPC | Unit tests and actual guest notifications/interactions | Durable state and visible focus behavior | Partial |
| 6 | PK Files | Allowlist entry stub | Native file manager | Desktop entry, storage APIs | Launch and file-operation tests | Browse, open, create, rename and delete | Not-started |
| 7 | PK Terminal | `pk-terminal` wraps foot; desktop entry; lifecycle integration | PID/window reconciliation and broader lifecycle coverage | foot, Sway IPC | Final-image RFB/QMP and screenshot tests | Visible focused shell; `/home/pkos`; command output/status; second instance, focus switch and close verified | Partial |
| 8 | PK Settings | Diagnostic/settings shell surfaces | Real settings backends | Accounts, audio, display, power APIs | Hardware/backend tests | Persistent and permission-gated settings | Partial |
| 9 | PK System Monitor | Basic guest load, memory and uptime | CPU/process/network/storage/GPU truthful metrics | procfs, system APIs | Source-value comparison | Live accurate metrics and unavailable states | Partial |
| 10 | PK Store | Roadmap only | Package catalog and install lifecycle | APT/repo signing | Integration tests | Search, install, remove and rollback | Not-started |
| 11 | Networking | Debian network base | PK UI and verified Wi-Fi/Ethernet setup | NetworkManager or mature backend | VM/network tests | DHCP, DNS and reconnection | Not-started |
| 12 | Audio and microphone | Backend detection placeholders | Device control and microphone policy | PipeWire/Pulse, permissions | Device and loopback tests | Playback, capture and mute | Partial |
| 13 | Display and power | Display/power status placeholders | Real scaling, brightness and suspend behavior | DRM, logind, hardware | Hardware/VM tests | Persisted settings and clean suspend | Partial |
| 14 | Storage and peripherals | Linux storage base | Mount manager and peripherals UI | udisks, device policies | Storage/peripheral tests | Safe mounts and permission handling | Source-only |
| 15 | Accounts and authentication | Debian account model | PK account manager and login policy | PAM, systemd | VM account tests | Login, lock and privilege separation | Partial |
| 16 | Security and permissions | Intent/tool policy and service isolation work | Sandboxes, audit enforcement and full policy | Polkit, systemd, app sandbox | Policy/adversarial tests | Unauthorized actions blocked | Partial |
| 17 | Hey PK wake word | Dataset/intent work only | Wake-word model and service | Acoustic runtime | Benchmarks and live audio test | Wake, reject and false-positive thresholds | Not-started |
| 18 | Offline STT/TTS | Architecture only | STT/TTS runtimes and voices | Licensed models | Offline audio tests | Real transcription/synthesis | Not-started |
| 19 | Local model inference | Deterministic fallback only | Licensed local runtime | 4 GiB RAM gate, model license | Resource and held-out tests | Local answer quality with offline operation | Blocked |
| 20 | Local model training | Training scripts and preflight | Actual run and checkpoint | Dependencies, legal model/data | Reproducible training/evaluation | Measured held-out metrics | Not-started |
| 21 | Dataset provenance/licensing | v2 manifest and GPL declaration | Independent data review | Dataset governance | Validator, checksum and provenance review | Complete source/license record | Partial |
| 22 | Typed tools and safety | Tool registry and permission model | End-to-end authorization and audit UI | IPC, Polkit | Unit/adversarial tests | Typed deny-by-default tools | Partial |
| 23 | Installer and first boot | Disk assembler prototype | Interactive installer and first-run setup | Boot/system lifecycle | VM install test | Clean install and initial account | Partial |
| 24 | Signed updates and rollback | Roadmap only | Signing, update payload and rollback | Key infrastructure, A/B storage | Signed update tests | Revoke, verify and recover | Not-started |
| 25 | Recovery and diagnostics | Serial/QEMU logs | Recovery environment and report tool | Boot/update services | VM fault tests | Preserve data and restore boot | Not-started |
| 26 | Reproducible distribution | Rootfs/disk scripts and checksums | Independent clean builds and publish pipeline | Locking, signing, CI | Repeated build diff | Reproducible image and manifest | Partial |
| 27 | Documentation and release | Architecture, testing and release docs | Release playbook and public acceptance | CI and build evidence | Doc/link/build checks | Accurate current evidence | Partial |
