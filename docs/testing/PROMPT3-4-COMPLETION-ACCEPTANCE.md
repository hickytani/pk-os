# Prompt 3.4 — Native Application Acceptance and Reliability

**Decision: PARTIAL.** The host-side QEMU lifecycle is now bounded and was verified with clean ACPI shutdown on four supervised runs. Monitor and Store were exercised on the unchanged Prompt 3.2 final2 guest. The required independent metric comparisons, full application matrix, Settings persistence/backend checks, safe process actions, remaining Files/Editor workflows and responsive/window-management matrix were not completed. Prompt 3.4 and Prompt 3 overall therefore remain PARTIAL. Prompt 2 remains independently PARTIAL.

## Baseline and final state

- Starting branch `main`, starting HEAD `4416bbfa65dcbbb502a1828a3fc8eee4d6ebc585`, tracking `origin/main`.
- The baseline tree had no tracked modifications. The unrelated untracked PowerShell cache at `Microsoft/Windows/PowerShell/ModuleAnalysisCache` was preserved and excluded from all commands that stage files.
- Guest image: `build/output/verification-20261209-prompt32/final2/pk-os-sway.raw`.
- SHA-256 verified before and after guest runs: `f4680edcfae6b2cc088494860e9e1bc2945e1561f5ac445cb606fd2aff75a5`.
- No in-guest application sources changed, so the exact preserved image was used; the new lifecycle supervisor is host acceptance tooling and does not alter the guest image.
- Host execution used WSL2, QEMU 8.2.2, KVM acceleration, OVMF, snapshot mode, 1536 MiB RAM and 2 vCPUs. Guest Sway ran at 1280×800 with virtio-vga/Pixman software rendering. This is not a GPU performance benchmark.

## QEMU timeout diagnosis and lifecycle correction

Inspection of `scripts/run-qemu.sh` shows that `--timeout` bounds only the `--test` boot-check branch. The interactive graphical branch starts QEMU and waits for its child without applying that timeout. The Prompt 3.3 run was using the interactive branch; its configured timeout therefore did not end the session. The guest remained responsive during recorded UI interactions, and the logs do not establish an application/service hang, input stall, QMP/RFB failure, resource exhaustion or guest shutdown failure. The observed problem was that the runner had no bounded interactive-session owner/shutdown protocol.

Added `scripts/acceptance/guest_lifecycle.py`. It owns a new isolated runner process group, waits with a deadline for QMP plus Sway-output and dock readiness markers, bounds action runtime, captures QEMU diagnostics on errors, requests ACPI shutdown through QMP, records the runner's actual exit code, and has a final fallback scoped to its own process group. The process-group fallback has a unit test; it was not triggered during successful guest runs.

Four supervised image runs (desktop readiness, Monitor overview, Store install preview and Store removal preview) each recorded `shutdown_requested: true`, `runner_exit_status: 0`, `clean_shutdown: true`; durations were about 60–68 seconds. The serial log includes sync, ACPI S5 and `reboot: Power down`. Artifacts are under `build/output/verification-20261210-prompt34/final1/guest/`.

## Acceptance results

| Area | Result | Evidence and limits |
|---|---|---|
| Lifecycle / boot | **PASS for bounded startup and clean shutdown** | `supervisor-desktop.png`, `lifecycle-result.json`, `qemu-boot.log`, `runner.log`; QMP and Sway/dock readiness markers observed. Does not verify app process cleanup across every application. |
| System Monitor | **PARTIAL** | Wofi launch and overview rendered at 1280×800. `monitor-run/monitor-overview.png` shows CPU 2.5%, memory 327/1456 MiB (22%), swap 0/0, uptime, load and filesystem values. No independent same-boot `/proc`, `free`, `uptime`, or `df` comparison was captured; process search/sort/details/refresh and controlled SIGTERM/denial/race behavior remain untested. |
| Store catalog/search/details | **PARTIAL** | `store-functional-run` and `store-install-only` evidence shows a 381-record catalog, search for `nano`, package details, installed/available version `7.2-1+deb12u1`, dpkg status source, section, maintainer and dependency/description information. No description-only search, invalid package, missing/offline repository or lock error acceptance. |
| Store install/remove safety | **PARTIAL** | `store-install-only/store-preview-install.png` displays `apt-get -s install nano` and APT's simulation notice; `store-remove-only/store-preview-remove.png` displays `apt-get -s remove nano` and the proposed removal. No package mutation was attempted. Upgrade simulation and failure-path reporting remain untested. |
| Settings | **NOT TESTED in this continuation** | Prompt 3.3 recorded a theme selection without independent persisted-file/reopen proof. Sound, microphone, DND notification effect, display, storage and About cross-checks still need exact-image acceptance. VM-absent devices must continue to report unavailable. |
| Files | **PARTIAL; prior Prompt 3.3 evidence applies** | Prompt 3.3 evidence covers create, rename, copy, duplicate, move, trash/restore, no-overwrite, hidden/search, Properties and permission denial. This continuation did not test grid/list, multiselect, rename/move collision UI, permanent deletion confirmation, symlinks, traversal, unavailable mounts or unreadable nested directories. |
| Text Editor | **PARTIAL; prior Prompt 3.3 evidence applies** | Prompt 3.3 verified Save As/readback and Files association. This continuation did not test dirty-close warning/cancel/discard, read-only/permission/missing-parent saves, reopen, concurrent modification or multiple instances. |
| Terminal and app lifecycle | **PARTIAL** | Prior Prompt 3.3 Terminal readbacks remain valid. Multiple independent terminals, exit status, close isolation, relaunch, dock/task-list removal and orphan checks were not done here. |
| Responsive layouts/window management | **NOT TESTED in this continuation** | The guest was 1280×800. No clean one/two/three-window matrix at 1280×800, 1024×768 or 800×600, floating/resize/maximize/restore, or focus/lifecycle matrix was captured. |

Prior Prompt 3.3 screenshots are explicitly prior-run evidence from the same image hash and are not presented as new Prompt 3.4 observations. The mistaken early Store screenshot in `store-run/` showed only the desktop and is excluded as acceptance evidence. The first Store detail script did not successfully dismiss its dialog for later preview steps; those captures are also excluded. The corrected install and remove runs above each reached their respective preview screens and shut down cleanly.

## Regression and configuration

- Targeted lifecycle tests: `python3 -m pytest scripts/tests/test_guest_lifecycle.py -q` — **3 passed**.
- Required regression: `python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs` — **303 passed, 1 skipped**.
- The skip is `scripts/tests/test_sway_session.py:170`: the Sway parser is not installed on the WSL host. Guest Sway startup does not substitute for that parser test.
- `python3 -m py_compile scripts/acceptance/guest_lifecycle.py` passed.
- `git diff --check` passed (Git emitted line-ending normalization warnings for unrelated existing files; no whitespace errors were reported).
- No reliable performance measurement was made. Pixman software rendering limits any visual/performance conclusion.

## Remaining blockers

To complete Prompt 3.4, run exact-image guest acceptance for Monitor source comparisons and safe process actions; Store description search, upgrade simulation and invalid/offline/lock errors; Settings persistence and supported backend effects; remaining Files and Editor safety/lifecycle cases; multiple independent Terminal/application lifecycle; and the full three-resolution, one/two/three-window and floating/resize/maximize/focus matrix. Capture actual guest evidence and fix any defects found. Prompt 2's separate dock, workspace, notifications, launcher and visual suite is still independently PARTIAL.

## Publication

Lifecycle tooling and the initial acceptance record were committed as `4474f2eb1a2b1d335dd4dd128f55fbfa1167dd40` (`Add bounded QEMU acceptance lifecycle`). The commit was pushed to `origin/main`; `git ls-remote origin refs/heads/main` returned the same hash. This publication note is a documentation-only follow-up; the final remote hash is reported after its push verification.

## Prompt 3.5 continuation — 2026-12-10

Prompt 3 remains **PARTIAL**. The final9 image (`2cc09cdb7faec71990f41b3208761f004351dc0ef1af07fa2944eaabbfe9562c`) received a bounded guest run with clean ACPI shutdown and a reviewed 1024×768 Files/Settings/Terminal layout. Regression is 304 passed, 1 skipped (Sway parser unavailable on the host). Monitor process actions, Store error/upgrade cases, remaining Files/Editor workflows, application lifecycle and the complete three-resolution matrix remain incomplete. See `PROMPT3-5-FINAL-ACCEPTANCE.md`; Prompt 2 stays independently PARTIAL.
