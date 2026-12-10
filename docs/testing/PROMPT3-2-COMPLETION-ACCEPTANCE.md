# Prompt 3.2 — Functional Native Applications and Acceptance

**Decision: PARTIAL.** Prompt 3.2 improved responsive app behavior and package discovery, corrected CPU accounting, and verified several real GUI/backend flows in snapshot guests. Its full operation matrices and clean layout matrix are not complete. Prompt 2 and Prompt 3.1 remain independently PARTIAL.

## Source changes

- Native app windows now request 240×200 minimum size. Files swaps its sidebar for a Places selector below 690 px and moves every file action into a compact menu below 500 px. Permanent delete has a discoverable action; F2, Delete and Shift+Delete shortcuts are wired to rename, trash and confirmed permanent delete.
- Settings uses a compact page selector and refresh button below 760 px. Sound value changes no longer redraw the page on each slider event. Network state reads Wi-Fi radio state through its service backend and disables the toggle when that state is unavailable.
- Store searches as the user types, shows a clear no-match result, and provides package details including installed/candidate versions, source, dependencies, recommendations and description. Available-package search reports missing local APT indexes. No package install or removal was attempted.
- Monitor CPU sampling excludes guest/guest_nice counters already included in user/nice. Store and Monitor tables request horizontal scrolling so narrow views can reach their columns.
- Regression tests cover these source paths, but assertions against source and mocked package command output are not guest acceptance.

## Images and guest evidence

- Candidate image tested during development: `build/output/verification-20261209-prompt32/final1/pk-os-sway.raw`, SHA-256 `5c600e488f2fdd5e4eeb9832c3677a532058f365622df93b6d6f16eeafe992f1`. It predates the final compact Places default and horizontal table scrolling changes. Its focused settings/store/files workflows are exploratory evidence only.
- Final source image: `build/output/verification-20261209-prompt32/final2/pk-os-sway.raw`, SHA-256 `f4680edc2faef6b2cc088494860e9e1bc2945e1561f5ac445cb606fd2aff75a5`. PowerShell SHA-256 matched the recorded build. It booted under OVMF/QEMU in `-snapshot` mode, with 1536 MiB RAM, 2 vCPUs, KVM and virtio-vga. The guest framebuffer was 1280×800; QEMU used the Pixman software renderer. No GPU acceleration or host performance claim is made.
- Final2 guest evidence is in `build/output/verification-20261209-prompt32/final2/guest/`: `qemu-boot.log`, `final2-desktop.png`, `final2-launcher-files.png`, `final2-files-settings-store.png`, `settings-search-final2.png`, and RFB/QMP step JSON. The launcher screenshot shows PK Files found by searching `files`; the exact search string `PK Files` was not accepted in the earlier candidate, so query behavior is not fully characterized. Final2 screenshot shows the Home Places selector, Files breadcrumbs, search and primary actions in a two-window layout. Settings was found via `settings`. No three-window or alternate-resolution final2 acceptance was completed.
- Final2 was shut down using QMP `system_powerdown`; serial log records filesystem sync and `reboot: Power down`. No final2 QEMU process remained.
- Earlier candidate final1 guest evidence: Store search for `nano` and description term `friendly`, package details, Sound volume change 1.00→0.69, refresh retaining displayed state, and guest `wpctl status` reporting PipeWire Dummy Output at 0.69. Files' compact action menu opened and a GUI-created `/home/pkos/PK32-Guest-Workflow` directory was verified with guest `ls -ld`. These were tested on final1, not repeated on the exact final2 image. See the prior-session evidence retained in `final1/guest/`.

## Acceptance status

| Area | Result | Evidence / remaining work |
|---|---|---|
| Build, boot, shutdown | PASS | Exact final2 checksum above; serial boot reached Sway/dock; clean QMP ACPI shutdown. |
| Launcher and Files responsive view | PARTIAL | Final2 Wofi search `files`, launch, Home selector and two-window view observed. `PK Files` query, three-window layout, all target resolutions, navigation, CRUD matrix, permission/no-overwrite/symlink/traversal GUI cases remain incomplete. Candidate final1 confirmed folder creation and compact action menu only. |
| Settings | PARTIAL | Candidate final1 UI volume 1.00→0.69, refresh and independent `wpctl` readback agreed. Final2 Settings search worked, but setting/backend reopen was not repeated. Theme persistence, microphone, DND, display, storage/About, and unavailable device behavior remain unverified in this prompt. |
| Monitor | PARTIAL | CPU accounting correction has regression coverage. No final2 procfs comparison, network counters, search/sort, refresh, test-process visibility or safe termination acceptance. |
| Store | PARTIAL | Candidate final1 installed catalog, name/description search and metadata details observed. Final2 horizontal scrollbar change was not specifically exercised. APT transaction previews, invalid/offline cases and concurrent package-manager exclusion remain unverified. Package mutations were not attempted. |
| Text Editor and integration | UNVERIFIED | Final-image save/readback, Save As, dirty warning, permissions and Files-to-Editor association were not tested in Prompt 3.2. |
| Multi-window and responsive matrix | PARTIAL | Final2 two-window 1280×800 screenshot reviewed. Clean one/two/three-window layouts at 1280×800, 1024×768 and 800×600 were not completed; no alternate resolution was tested on final2. |

## Regression and configuration

- `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs`: **300 passed, 1 skipped** (rerun on final2 source).
- The skip is `scripts/tests/test_sway_session.py:170`: the Sway parser is not installed on the WSL test host. The final2 guest's Sway session started and detected `Virtual-1`, but that is not the host parser test.
- `git diff --check`: passed after source and documentation edits; staged diff check also passed.
- Performance was not measured. Guest used KVM CPU virtualization but Pixman software rendering and virtio-vga; results do not characterize physical GPU or desktop performance.

## Publication and roadmap

Prompt 3.4 follow-up (2026-12-10) remains PARTIAL; see `PROMPT3-4-COMPLETION-ACCEPTANCE.md`. It verified clean supervisor-managed shutdowns and safe Store install/remove simulations on the same final2 image; the Prompt 3.2 gaps listed below are not closed by those checks.

Prompt 3.2 does not complete Prompt 3. The Files operation matrix, Settings backend matrix, Monitor source/action proof, Store simulations/error paths, final-image editor workflows, and resolution/window-count screenshots remain acceptance blockers. Prompt 2 remains independently PARTIAL for desktop/workspace/notification criteria.

Implementation commit: `84ee11c004b3d842dcb3016e7b0cc121ccd02bf9` (`Improve native app workflows and document Prompt 3.2`). It was pushed to `origin/main`; `git ls-remote origin refs/heads/main` returned the same full hash at verification time. A follow-up documentation-only commit records the publication result and final whitespace cleanup. No history rewrite was used.

## Prompt 3.5 continuation — 2026-12-10

Prompt 3 remains **PARTIAL**. The final9 image and 304 passed/1 skipped regression are recorded in `PROMPT3-5-FINAL-ACCEPTANCE.md`. Guest acceptance fixed Files narrow-pane clipping and an Alt-key GTK enum exception, and demonstrated a clean supervised shutdown at 1024×768. The Prompt 3.2 remaining app workflows and full resolution matrix are not closed by that targeted result. Prompt 2 remains independently PARTIAL.
