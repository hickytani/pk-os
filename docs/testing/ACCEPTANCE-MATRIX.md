# PK-OS Acceptance Matrix

## Prompt 1 implementation milestone - 2026-12-08

Commit `0a56483` is the final verified Prompt 1 source. The final image booted to
Sway; terminal launch, home-directory shell I/O, focus switching, close, held-key
repeat protection, and graceful shutdown passed. Browser noVNC input and tiled
dashboard layout remain open. See the [Prompt 1 verification record](PROMPT1-VERIFICATION-20261208.md)
and the [27-item product inventory](PRODUCT-REQUIREMENTS-INVENTORY.md).

## Prompt 2 desktop shell milestone - 2026-12-08

The Sway session now starts on an uncluttered slate workspace with Swaybar,
installed-app search, a compositor-backed running-window task strip and live
Sway window/workspace selectors. QEMU confirmed keyboard search, real app launch,
menu dismissal and guest shutdown. This is a partial shell
milestone: the GTK Control Center remains the legacy dashboard, and dock pinning,
notifications, quick settings, wallpaper, assistant redesign, broader window
acceptance and the 20-state visual suite remain open. See the
[Prompt 2 verification record](PROMPT2-DESKTOP-REDESIGN-20261208.md).

## Guarded exact-image follow-up — 2026-11-04

Base commit `eec7b95eacf39a9fce676a61b831ff13056b1123`, branch `main`, with
uncommitted changes. Image:
`build/output/verification-20261103-no-repeat/pk-os-sway.raw` (2,726,297,600
bytes; SHA-256 `b1456a831619561a772d38510ae88592bb1f6c2f56456f6433cb0c64bc3dadca`).
Rootfs SHA-256 `ddb5c3d57ca4cb38bd3f6369da622b8eccc07cae6fc313439b790bb134ea6a5f`;
source diff SHA-256 `0073454970f17342533336874dacbef122379dbd6b8a2f29334cc9e8b5c62356`
for `build/`, `intelligence/`, and `shell/`. OVMF/KVM, 768 MiB, two CPUs,
snapshot, 1280×800, QMP keyboard-only. Build metadata and logs are beside the
image; fresh interactions are in its `interactive/` directory.

| Requirement | Latest result | Evidence / remaining work |
|---|---|---|
| Boot | Passed | Sway log recorded `Session ACTIVE`; QMP/HMP and noVNC/VNC TCP/HTTP readiness passed. Browser WebSocket and browser input are still untested. |
| Repeat guard | Passed one exact guest trial | `bindsym --no-repeat $mod+Return exec /usr/bin/pk-terminal` is in the image. One timestamped QMP `Super+Return` produced exactly one Sway exec and one visible foot window. Original repeat source (keyboard release/repeat path) remains unknown; repeat across more devices/runs. |
| Settings | Accurate status shown | Brightness says no verified backend; audio write access unverified; wake-word unavailable. |
| Hey PK | Deterministic fallback seen | `RULE-BASED`, no language model active; capability response states deterministic / no LLM. This is not inference. |
| System approval | Passed gate and cancel | `set brightness to 50` opened explicit “Approve this system change?” modal; Escape cancelled with “Request cancelled; no system change was made.” No setting was applied. |
| Shutdown | Passed | Guest GTK confirmation accepted via keyboard; log reached `poweroff.target` and `reboot: Power down`; QEMU exited 0, ports 5999/6080, processes, and sockets were cleaned; snapshot hash unchanged. |
| Visual layout | Partial / fails tiled state | Idle desktop fits at 1280×800; when foot is tiled beside GTK, the GTK surface is narrowed and content clips. 37.4% token pixel score is not a visual quality metric. |
| Full tests | Passed | `250 passed, 1 skipped` (native Sway validator not installed); `git diff --check` clean. |
| AI data/preflight | Passed integrity; training blocked | 14/14 intent, 14/14 policy, 2/2 adversarial; dataset 72 train / 34 held out, checksum and split checks pass. Preflight: 599,875,584 available RAM (~572 MiB), no weights/license, missing four ML dependencies, 4 GiB gate fails. No download, inference, or training. |

The prior section records the first fresh image and its five-launch repeat
reproduction; this guarded image is the latest guest acceptance result. See
[the follow-up report](DISPLAY-RELIABILITY-REPORT.md#guarded-exact-image-follow-up--2026-11-04).

## First-image repeat-storm reproduction — 2026-11-03

Current base: `eec7b95eacf39a9fce676a61b831ff13056b1123` on `main`, with
uncommitted changes. Exact image:
`build/output/verification-20261103-sway-runtime-visible/pk-os-sway.raw`
(SHA-256 `fbc23dbe0b6404b44020eed8213b39d777c20044b6122bb8e0c46b315b80f0a2`).
The image was built from a fresh Bookworm graphical rootfs (SHA-256
`afb167aef33ec1bacadcc1193576c31401c761e8fbe977d68676c3cb59b8b20e`), using
OVMF/KVM, QEMU snapshot mode, 768 MiB, two CPUs, and 1280x800 output. QMP
keyboard-only mode isolated the repeat test from the QEMU USB tablet. Evidence
and screenshots are in
[`interactive-no-tablet`](../../build/output/verification-20261103-sway-runtime-visible/interactive-no-tablet/).

| Requirement | Latest result | Evidence / remaining work |
|---|---|---|
| Boot and desktop | Passed to current Sway/GTK desktop | Fresh boot screenshot and guest log; QMP/HMP running state and VNC/noVNC TCP/HTTP health passed. Browser WebSocket and browser input remain untested. |
| GTK Terminal button | Button launch and command passed via keyboard focus | `terminal-button-keyboard-activated.png` shows `foot`; `terminal-button-command.png` shows guest `echo PKOS_BUTTON_OK` output. Guest log has one button dispatch. Pointer activation remains untested. |
| Input repeat | Failed, reproducible | A single recorded QMP `Super+Return` action generated five Sway `exec /usr/bin/pk-terminal` commands and five tiled clients. Root cause is not isolated. Do not claim shortcut/workspace input reliable. |
| Visual layout | Partial / failed at tiled multi-window size | Idle screenshot fits at 1280x800; `two-terminals.png` and `after-close-four.png` show narrow GTK shell and clipped content. 37.4% token-palette score measures sampled pixel proximity only, not visual quality. |
| Shutdown | Passed from guest UI | `shutdown-confirmation.png`; keyboard accepted GTK confirmation; systemd logged `poweroff.target` and `reboot: Power down`. QEMU/noVNC processes, listeners on 5999/6080, and owned sockets were cleaned up; image hash remained unchanged. |
| Settings, diagnostics, Hey PK | Partial, honest statuses | Desktop displays guest load/RAM/uptime and kernel/session/display values; settings keep unavailable backends explicit; assistant is `RULE-BASED`, no model active. Approval-specific settings paths need further interaction acceptance. |
| AI/data | Deterministic/integrity checks only | 14/14 intent, 14/14 policy, 2/2 adversarial; v2 data 72 train/34 held out, checksums and split separation pass. No inference/training. Preflight remains blocked by missing weights/license/dependencies and ~569 MiB available RAM against 4 GiB gate. |
| Tests | Passed | Full suite: 250 passed, 1 skipped (native Sway validation unavailable on this host); `git diff --check` clean. |

These results supersede the earlier `fixed4` table below. Full evidence is in
[the display report](DISPLAY-RELIABILITY-REPORT.md#current-source-input-and-shutdown-follow-up--2026-11-03).

## Historical current-source evidence — 2026-11-03

Base commit: `8e190fd52c05c8da12a74c3690e5f0cac6b877c3` on `main`, with
uncommitted working-tree changes. The fresh graphical image is
`build/output/verification-20261102-sway-8e190fd-fixed4/pk-os-sway.raw`
(SHA-256 `0aac671a7cd1cc9d5e871be2d8a8d130fd3c60bba6bb26023c91752ddb66d7f7`);
rootfs archive SHA-256 is
`ee89d0fe879188234376016e28161fb13b19d61268d120a93356669ea51abfc8`.
QEMU used OVMF/KVM, 768 MiB, two CPUs, `virtio-vga`, and snapshot mode. Fresh
screenshots, UI action records, and the serial log are in its
`interactive/run-01/` directory. The image hash was unchanged after snapshot
testing. The complete report is in
[DISPLAY-RELIABILITY-REPORT.md](DISPLAY-RELIABILITY-REPORT.md#current-source-sway-acceptance--2026-11-03).

| Requirement | Status | Evidence | Remaining work |
|---|---|---|---|
| Current-source build and boot | Booted; product acceptance partial | Fresh `fixed4` image reached Sway 1.13.1 and GTK shell at 1280×800; QMP/HMP reported VM running, VNC TCP and noVNC HTTP endpoints were healthy. Image built from the working tree, not an October image. | Repeat with stable, non-repeating input; full release provenance and Cage comparison remain open. |
| Desktop / visual quality | Visible; layout and input acceptance partial | [Fresh desktop screenshot](../../build/output/verification-20261102-sway-8e190fd-fixed4/interactive/run-01/boot-ready.png). At one tiled split the GTK shell becomes too narrow and clips Hey PK content. The older 37.4% palette score has no valid semantic/layout basis; it is not accepted as a visual pass or failure. | Define viewport/layout, contrast, focus, and clipping thresholds; test them at multiple window sizes. Fix minimum usable shell width and focus/input handling. |
| App launcher button | Failed / unresolved | Click displayed “Application started” and a dispatched PID, but the immediate screenshot showed no `foot` window. Earlier fixed3 direct-launch attempts produced an early-exit `[foot] <defunct>` process. The daemon runs as root; active Sway socket is owned by user 1000. | Make GUI launch dispatch return truthful, bounded status and verify actual window appearance and shell command from the button path. |
| Sway terminal shortcut and workspace controls | Partial; input harness unreliable | `Super+Return` created a `foot` client; `echo $SWAYSOCK` returned `/run/user/1000/sway-ipc.1000.342.sock`. Repeated RFB modifier input generated 16 `exec /usr/bin/pk-terminal` commands and many tiled clients, followed by a guest soft-lockup warning. Do not interpret this as one deliberate launch or a stable keyboard pass. | Fix and regression-test key-up/repeat behavior; then verify one launch, shell command execution, focus, close, workspaces, fullscreen, and Sway process cleanup. |
| Settings and approval | Partial, statuses truthful | Settings visibly reported unavailable display-brightness backend, audio write access unverified, and wake-word preference unavailable. Shutdown was guarded by an explicit confirmation dialog. Earlier source-equivalent run reached guest shutdown. | Recheck settings and per-action system-configuration approval on the stable-input final image; no hardware backend is accepted. |
| Diagnostics | Guest sourced, limited | Desktop showed live load, memory, uptime, kernel, session, and display fields. No GPU/FPS/process metrics are claimed. | Verify each value against a guest source and label unsupported metrics unavailable. |
| Hey PK | Deterministic fallback only | UI badge says `RULE-BASED`; subtitle says no language model active. Intent benchmark results below are not inference. | Integrate and independently evaluate a licensed local model. |
| Guest shutdown | Passed on fixed3; fixed4 not cleanly shut down | Fixed3 Settings confirmation led to systemd stop sequence; fixed4 input storm produced a soft-lockup warning and was stopped from the host. | Repeat clean guest-initiated poweroff on the current fixed4 image after input regression is fixed. |
| Browser/noVNC interaction | Not tested | VNC TCP and noVNC HTTP health passed; browser automation inventory reported browser host unavailable. Input evidence was captured through the repository RFB/QMP harness, not a browser. | Test noVNC WebSocket, browser keyboard/pointer, and guest-visible outcome. |
| Rendering | Pixman/software path; reliability open | Guest logs show Sway 1.13.1 on QEMU 1280×800; no GPU acceleration or frame-pacing measurements. Cage’s prior 477 output-test messages remain unresolved. | Diagnose Cage errors separately; measure frame timing and renderer state. |
| Intent benchmark and data | Passed deterministic/integrity checks | 14/14 intent, 14/14 policy, 2/2 adversarial blocked; dataset v2 72 train-source / 34 held-out; checksums valid, no ID overlap or normalized duplicate prompts; declared GPL-2.0-or-later. | Expand/review data quality and semantic held-out evaluation. This is not model inference. |
| Training / neural inference | Blocked, not run | Fresh preflight: 589,815,808 bytes available RAM (~563 MiB), missing weights/model directory/license and `torch`, `transformers`, `datasets`, `peft`; 4 GiB RAM gate fails. No model or dependencies downloaded. | Safe resource plan, model/license evidence, and dependencies are required before training/inference. |
| Full test suite | Passed | `242 passed, 1 skipped` in 12.46 seconds; Sway config validation is the skip on this host. RFB key-chord event order now has regression coverage. | Repeat after input and UI launch fixes; one-event behavior still needs guest-side acceptance. |
| Security, updates, recovery, distribution, phone/AOSP | Roadmap only | No end-to-end acceptance claimed. | Separate design, implementation, and evidence milestones. |

## Historical baseline — 2026-11-02

Evidence from the parent `017638c` image below predates the current Sway image.
It is retained as historical evidence and is superseded where current-source
results above apply.

| Requirement | Status | Evidence | Remaining work |
|---|---|---|---|
| Last exact image (parent source) | Passed infrastructure acceptance | `verification-20261102-qemu-control-017638c/build/pk-os-control-final.raw`, 2,726,297,600 bytes; SHA-256 `ea3e98e1c4f4911c0263cbcc150a889c021df3a016e3d5a83f2fd9016d5e8c4e`; commit `017638c`; OVMF/KVM, 768 MiB, 2 CPUs. | Build and test a new image after Sway/PK Terminal changes; reproduce from a clean checkout for release provenance. |
| QEMU boot and control readiness | Passed on exact image | Run 04 reached `Session ACTIVE`; QMP capabilities and `query-status: running`, HMP `info status: running`; runner exited 0 after guest shutdown. | Determine the old low-level socket refusal cause if it recurs; repeat reliability runs. |
| Desktop frame/output | Rendered, output failures unresolved | GTK rendered at QEMU-reported 1280×800. New parser counted 477 `Virtual-1` failures between guest seconds 29.8 and 125.4. QEMU reported `-virgl`; service forces Pixman; no renderer/GPU acceleration proof. | Boot the opt-in Sway session with its debug log, compare failure behavior, identify the failing output test, and add real frame/resource metrics. |
| Keyboard navigation | Passed for GTK views | QMP Alt+2/Alt+3/Alt+1 captured Code/Settings/Main. These are Gtk.Stack views, not OS workspaces. | Test focus traversal and compositor-managed workspaces. |
| Guest text input | Partial | Mixed case, spaces, punctuation, sequential and repeated strings appeared in serial logs. One `a` assertion timed out; the next case observed the delayed `a` plus its own string. | Fix submission timing/assertion correlation; repeat early single-character checks and all cases. |
| Application launcher | Source path implemented; guest behavior unverified | Added `/usr/bin/pk-terminal` wrapper around packaged `foot`, desktop entry and early-exit reporting. Launcher remains disabled in Cage. No rebuilt image or guest launch evidence yet. | Boot Sway, launch terminal from the desktop, run a real shell command, and verify focus, close, process reap, and startup error reporting. |
| Settings / approval policy | Partial | Brightness status is unavailable. `set brightness to 50` displayed approval; Cancel reported no system change; approved request then returned backend error. Audio write access remains unverified. | Implement/verify real device backend and test other policy gates. |
| Diagnostics | Partial, guest sourced | Guest metrics view uses guest sources; screenshot captured. This is not a complete system monitor; CPU/GPU/process metrics are not exposed. | Add metric coverage and explicit source/unavailable reporting. |
| Hey PK | Deterministic only | UI labels rule-based/no LLM. Shell command request did not execute and returned offline/IPC error. | Real local inference, voice components, tool transport, and security evaluation remain unimplemented. |
| Guest-initiated shutdown | Passed on run 04 | Accepted GTK shutdown confirmation; serial reached `poweroff.target` and `reboot: Power down`; runner status 0 and owned ports/processes released. | Repeat across fresh boots and test reboot separately. |
| Browser noVNC input | Not tested | Run 05 QMP/HMP readiness passed, but browser automation stopped before navigation; runner cleanup terminated its owned QEMU. No guest shutdown or browser input pass for run 05. | Use a supported browser-control path; verify WebSocket, keyboard, pointer, and guest-visible results. |
| Renderer/GPU | Software-rendered | Guest service explicitly sets `WLR_RENDERER=pixman`; no acceleration claim. | Add backend/renderer/mode diagnostics; test hardware acceleration only with evidence. |
| Frame pacing/FPS/GPU utilization | Not measured | No presentation timestamps or utilization sampling. | Instrument measurable frame timings; label unavailable fields explicitly. |
| Visual palette score | Prior 37.4% result rejected as flawed heuristic | No new quantified palette/contrast run for this exact image. Screenshot pixels alone do not show layout, focus, or behavior. | Define representative surfaces, text contrast, clipping, focus, and interaction acceptance criteria; rerun review. |
| Cage output-test cause | Unresolved | `render_diagnostics.py` reports 477 failures, one `Virtual-1`, guest seconds 29.804–125.418; kernel log shows `virtio_gpu`, one scanout, `-virgl`, `-context_init`; service has `WLR_RENDERER=pixman`. Cage `-d` disables client decorations in Bookworm and is not debug mode. | Compare an opt-in Sway boot using `sway --debug`; capture detailed wlroots failure reasons. Do not suppress errors. |
| Deterministic intent benchmark | Rerun passed: 14/14 intent, 14/14 policy, 2/2 adversarial | Deterministic intent/policy results are separate from inference; 0.03 ms mean for this deterministic run; this is not neural inference. | Rerun and improve held-out/adversarial data evaluation. |
| Dataset and training | Integrity strengthened; training/inference blocked | v2 remains 60 training-source / 24 held-out records. Validator checks checksums, ID separation, and NFC/case/whitespace-normalized prompt uniqueness within and across splits; all three prompt-duplicate/overlap counts are zero. Fresh `--preflight-only` found no model directory/weights or model license, missing `torch`, `transformers`, `datasets`, `peft`, and 599,281,664 bytes available RAM (571 MiB) versus 4,096 MiB. A separate resource sample measured 5,749 MiB free RTX 3050 VRAM; it does not satisfy system RAM. | Expand and independently review licensed data, select a legally reviewed model, and make a measured safe resource plan before installing dependencies or downloading weights. |
| PK desktop architecture | Selected; source integration only | [ADR-005](../adr/ADR-005-native-desktop-foundation.md) selects Sway from Debian Bookworm as the first multi-window foundation. Added an opt-in service/config and kept Cage as default. Structural tests exist; native Sway validation and QEMU boot were not run. | Build/boot the Sway image and verify two independent clients, focus, move/resize, fullscreen, hide/show, close and workspaces before promotion. |
| PK Terminal | Packaged source path; guest interaction unverified | `shell/apps/pk-terminal` execs Debian `foot` without a shell; rootfs and phase2e builders install its desktop entry; launch tool detects a child that exits within 250 ms. | Verify terminal presence, shell command execution, I/O, exit/reap, clipboard, resize, and keyboard behavior in a rebuilt Sway guest. |
| Privilege separation, secure updates, recovery, hardening, release, phone/AOSP | Roadmap only | No end-to-end acceptance evidence. | Implement and test as separate OS milestones; phone/AOSP remains future platform work. |

## Previous-image acceptance evidence

The following rows document the prior `0f81a42` or explicitly named older
images. They do not establish acceptance for the current working-tree image.

| Requirement | Status | Evidence | Remaining work |
|---|---|---|---|
| Reproducible image assembly | Guarded build passed; one earlier transfer artifact failed | [Guarded build log](../../build/output/verification-20261101-cage-instrumented/build/guard-build.log) records final image hash and GPT. An earlier unguarded output had an empty ESP and fell through to PXE. The assembler now validates the FAT32 boot sector before and after transfer; two regression tests cover valid and empty ESPs. | Verify the fallback EFI file itself and repeat independent builds. |
| Prior `0f81a42` x86-64 UEFI boot | Passed to visible GTK desktop | [Ready frame](../../build/output/verification-20261101-cage-instrumented/interactive-ui/00-after-session-active.png), 1280x800. Linux and launcher reached `Session ACTIVE`; workspace captures show visible output. Cage output-test warnings remain. | Diagnose repeated Cage output-test errors and retest reliability over longer runs/resolutions. |
| Prior exact-source image | Built and booted; interactive evidence captured | `verification-20261101-cage-instrumented/build/pk-os-cage-guard.raw`, 2,726,297,600 bytes; SHA-256 `1f36eb385cf3fef91058835d215e59cf512be738146be33ec6721641a0d702a6`; source commit `0f81a427c3e5c4980fc3826d35ac8785e351bd9a` plus guest-tree patch SHA-256 `8478d75ac6b37a4c6f2c62a6f8fbbf4a2ad73070fcb6e2e7c2a946eb9e45ef78`. | Root-cause Cage output warnings and expand acceptance coverage. |
| Prior `0f81a42` GTK/Cage desktop | Visible and interactive; reliability partial | Main/Code/Settings frames are in `verification-20261101-cage-instrumented/interactive-ui/`. `Alt+2`, `Alt+3`, and `Alt+1` changed views; Cage logged 2,602 Virtual-1 output-test failures. | Explain and fix or bound the Cage output-test failure; test additional resolutions and longer sessions. |
| Cage output failure diagnosis | Reproduced; cause unresolved | Serial logs contain 2,602 `Basic output test failed for Virtual-1` messages even though the desktop rendered and responded. The earlier `-D` attempt still records the incompatible Cage 0.1.4-4 option. See [display report](DISPLAY-RELIABILITY-REPORT.md). | Enable wlroots DEBUG logging compatibly and identify the failing test condition. |
| noVNC/VNC | Endpoint health passed; browser input untested | Runner verified loopback VNC TCP and noVNC HTTP. RFB keyboard and QMP pointer were used directly; no browser WebSocket/input test was made. | Test browser input after or alongside the display reliability investigation. |
| Prior `0f81a42` guest input | Workspace keys and some clicks delivered; exact text unreliable | Readiness-gated harness switched Main/Code/Settings, activated Hey PK controls, submitted `launch terminal`, and accepted Settings shutdown. Brightness text dropped/repeated characters. | Current-tree interaction remains open; resolve control sockets and rerun exact assertions. |
| Application launcher / allowlisted app | Launch request reached the tool; app missing | Current image response says `pk-terminal` is not installed; no app launch succeeded. Launcher buttons remain disabled. | Package a real allowlisted app and verify its lifecycle. |
| Navigation and keyboard | Passed for workspace switching | Readiness-gated `Alt+2`, `Alt+3`, `Alt+1` captures show Code, Settings, and Main. | Verify focus order across all controls; browser path remains untested. |
| Settings and approval | Accurate unavailable status verified; current approval incomplete | Current Settings frame says display brightness is unavailable and audio write access is unverified. Current brightness approval text was corrupted by RFB typing; approval/backend failure was verified on the earlier `819cbcd` image only. | Fix text input reliability, then verify confirmation and backend failure on latest image. |
| Guest diagnostics | Current image guest-sourced response verified | `06-live-system-status.png` reports uptime 311 seconds, free RAM 459 MB / total 702 MB, disk available 0.86 GB, and `PK-OS prototype`. | Check values under varied load and unavailable-source conditions. |
| Hey PK behavior | Deterministic fallback verified; inference not integrated | `07-deterministic-capabilities.png` labels `RULE-BASED` and no language model. `10-launch-terminal-response.png` reports the missing `pk-terminal`; system status response labels `pk-deterministic-assistant · deterministic / no LLM`. | Integrate a licensed local runtime and evaluate independently. |
| Guest shutdown | Latest guest UI shutdown verified | `18-shutdown-confirmation.png` shows explicit guest shutdown confirmation. After acceptance, serial reached `poweroff.target`, `reboot: Power down`; runner exited 0, ports 5999/6080 closed, and snapshot hash stayed unchanged. | Verify restart and repeated shutdown. |
| Visual palette and contrast | Earlier screenshot metrics only | 99.0% token match, 96.5% background-token coverage, and five 4.5:1 contrast pairs were measured on the earlier `819cbcd` screenshot, not recomputed on the latest image. The old 37.4% heuristic was not a visual regression score; a GTK text surface defect was fixed there. | Recompute measurable visual criteria on latest screenshots and review layout/focus/legibility. |
| Earlier full Python suite | Passed at earlier source state | WSL Python 3.12: **193 passed** before this continuation's QMP input adapter additions. | Current full suite result is 202 passed in the table above. |
| Repository lint | Passed | `scripts/lint.sh`, `bash -n scripts/run-qemu.sh`, and `git diff --check` passed after the guard, test, and documentation changes. | Run release CI and platform-specific checks. |
| Intent benchmark | Passed; planner/policy only | [Report](../../build/output/verification-20261023-interactive/intelligence-report.json): 14/14 intent, 14/14 policy decisions, 2/2 adversarial rejections (100%), mean 0.14 ms. Not inference or model-quality evidence. | Expand independent intent and adversarial evaluation. |
| Assistant response dataset | Passed integrity checks; limited coverage | v2 now has 60 training-source and 24 held-out records; manifest SHA-256 values pass, IDs are unique, train/test overlap is 0, declared license is GPL-2.0-or-later. | Human-review factual accuracy and broaden independent topic/language coverage; topic overlap remains. |
| Training preflight | Correctly blocked; no training | Rerun confirms 60 records pass the count gate; no local model, weights, or license; `torch`, `transformers`, `datasets`, and `peft` are missing; WSL had about 471 MiB available RAM versus the 4096 MiB minimum. GPU memory is not a substitute for the CPU RAM gate. | Choose a specific licensed low-resource inference/training stack and produce a measured resource plan before installing or downloading anything. |
| Neural inference / training | Not run | No local model artifact was present; training dependencies were absent; no inference or training occurred. | Verify a real local model run and saved artifact before making either claim. |
| System controls, privilege separation, updates, recovery, hardening, distribution, phone/AOSP | Roadmap only | No complete end-to-end acceptance evidence. | Implement narrow privileged services, real device controls, signed updates/rollback, recovery, security hardening, reproducible release packaging, and future phone/AOSP support. |

## Earlier GTK image record (not latest HEAD)

- Branch at build: `feat/premium-gtk-shell`; commit `819cbcd8f8eaacd6dcb3ca4a27b2777ecd35847d` plus captured working-tree patch.
- Image: `build/output/verification-20261101-current/pk-os-current.raw`, 2,726,297,600 bytes; SHA-256 above. Separate from historical artifacts.
- Build: `scripts/assemble_phase2e_disk.py --output .../pk-os-current.raw`; cached Debian rootfs and kernel inputs; GPT/UEFI, 2600 MB image.
- QEMU: KVM, OVMF UEFI, 768 MiB RAM, 2 CPUs, snapshot mode, VNC/noVNC, optional QMP tablet socket. Final guest log and runner cleanup evidence are in the verification directory.
- The October 19 screenshots under `build/output/` remain historical. The first unguarded current-source artifact had an empty ESP; the guarded image listed above booted and rendered GTK, with current interactions recorded in `DISPLAY-RELIABILITY-REPORT.md`.

The latest guarded `main` image and readiness-gated interactions are recorded
in the display report. The first unguarded attempt with an empty ESP is a failed
artifact; subsequent current-source GTK interaction evidence belongs to the
guarded image listed above.

Do not promote a feature because a screen, API, or unit-test double exists. Keep
each feature at its demonstrated level until current-image evidence covers its
real guest effect and failure path.
