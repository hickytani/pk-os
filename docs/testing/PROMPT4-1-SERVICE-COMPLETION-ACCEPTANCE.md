# Prompt 4.1 — Service Completion and Security Acceptance

**Decision: PARTIAL. Prompt 4 remains PARTIAL.**  
**Verification date:** 2026-12-12  
**Exact guest image:** `build/output/verification-20261212-prompt41/final2/pk-os-sway.raw`  
**SHA-256:** `2718e9cf20bfcfde1842f539c077121bc31c31c8a11bca01f46cd1f7b5337d5e`

Prompt 4.1 extends the existing unprivileged broker and native settings integration. The final candidate was booted with the bounded QEMU snapshot runner and interacted with through the local QMP/RFB harness. No browser or host desktop automation was used. The guest reached Sway and dock readiness, ran the recorded actions successfully, requested shutdown, and exited with status 0. The evidence is in `build/output/verification-20261212-prompt41/final2/guest-run1/`.

## Results by acceptance area

| Area | Implementation and tests | Guest/backend evidence | Decision and remaining gap |
|---|---|---|---|
| Account discovery | Broker now enumerates eligible passwd/group records without reading shadow data; current account and supplementary groups are exposed. Session listing uses `loginctl` and filters to the current UID. Tests cover credential-field exclusion and session filtering. | Prior Prompt 4 guest run reported `pkos` UID 1000 and its logind session. | **Partial.** No account creation/change, password authentication, login/lock flow, or successful Polkit authorization was exercised. |
| Authorization and D-Bus | Existing broker remains same-UID, bounded, typed, and allowlisted. Existing tests cover peer identity, malformed requests and operation validation; changes add no unrestricted root execution. | Final guest confirmed service operation; no cross-user guest or deliberate Polkit denial flow was available in this run. | **Partial.** Dedicated unauthorized D-Bus peer and Polkit allow/deny acceptance, privileged account changes, and audit review remain outstanding. |
| Display | Mode selection checks the requested mode belongs to the selected connector, then re-reads `wlr-randr`; scale changes also return independently read backend state. Regression tests cover validation/readback. | Earlier candidate guest run changed scale to 1.25 and restored 1.0 with compositor readback. Final candidate boots at 1280×800 on virtual `Virtual-1`. | **Partial.** No physical monitor/GPU or mode switch was tested on this final image. QEMU reports software Pixman rendering; this is not hardware acceleration. |
| Power and battery | Existing typed power operations remain restricted. Battery reporting is based on the guest backend. | Guest reported no battery. The supervised runner’s QMP ACPI request is test teardown, not proof that the in-guest power control works. | **Partial.** In-guest shutdown/restart authorization, logout, lock, suspend/resume, and power profile changes were not demonstrated. |
| Removable USB | Added guarded `PKOS_DISPOSABLE_USB_IMAGE` runner support for a separate regular image under `build/output/verification-*`, bounded to 1 GiB and rejected if it is the boot image. Broker recognizes removable USB partitions using lsblk/udev and allows UDisks operations only for removable partitions. | Disposable ext4 partition was discovered, mounted at `/media/pkos/PKOS_USB_TEST`, independently read as mounted, then unmounted. A root/system partition mount request was rejected. Earlier complete evidence is under `build/output/verification-20261211-prompt41/final4/guest-run1/`. | **Guest PASS for this disposable virtual disk path.** Physical hotplug, disconnect update, busy-device and permission-denial cases remain unverified. No host disk was accessed. |
| Notifications and DND | Mako integration was corrected to add DND mode and select it separately; typed action reads backend state. Tests assert command arguments and state behavior. | On the exact final image, DND enabled read back `True`; ordinary notification text was hidden. Disabling read back `False` and notification delivery was visible again. Dismiss-all left the Mako active list empty. QMP/RFB action run exited cleanly. | **Partial.** A generic “(1 more)” indicator remained visible while DND was active, so suppression is not visually complete. Lifecycle persistence/restart behavior was not tested. Screens: `dnd-enabled-suppressed.png`, `dnd-disabled-restored.png`, `dnd-dismissed.png` in `guest-run1/`. |
| Audio and Wi-Fi | Existing PipeWire and NetworkManager state services remain integrated. | This QEMU environment provides virtual devices and Ethernet, not physical audio capture/output or Wi-Fi. Earlier Prompt 4 evidence tested virtual volume/mute state and Ethernet DHCP. | **Not physically accepted.** No Windows host drivers, network settings, boot configuration, or disks were inspected or changed. Physical test procedure: boot this image on supported hardware; record `wpctl status`, `wpctl get-volume @DEFAULT_AUDIO_SINK@`, mute/readback and a local playback/capture test; record `nmcli device`, `rfkill list`, `lspci -nnk`, and a connection/reconnect test without saving secrets in logs. |
| Native app integration | Settings, Files, System Monitor, status panel and desktop controls use existing typed broker interfaces for the operations already wired. Settings now shows eligible accounts and active sessions. | The exact image reached the dock-ready marker and completed the service/notification harness. This run did not repeat the full Prompt 3 native-app workflow matrix. | **Partial.** PK Store and PK Terminal are not comprehensive broker clients; app-by-app service health, restart, cancellation and stale-state acceptance remains incomplete. |
| Renderer/performance | Renderer source reports the guest backend; no benchmark claim is made. | QEMU guest uses Pixman/software rendering with virtual display hardware. | **Hardware/performance unverified.** No reliable latency/FPS measurement or physical GPU test was performed. |

## Security scope

Prompt 4.1 adds tests for safe account enumeration, UID-filtered sessions, removable-device classification, display request validation/readback, DND backend command sequencing, and disposable USB image path/size/separation checks. Existing broker tests continue to cover the typed allowlist, same-UID peer validation, malformed requests and redaction behavior. The full requested security matrix was **not** completed: no distinct unprivileged guest account was available for a D-Bus denial test; no real Polkit prompt/denial flow, credential authentication, authorized account mutation, mount permission denial, or in-guest power denial was exercised. Do not treat unit tests as proof of those guest authorization paths.

No credentials, password hashes, or authentication tokens were added to logs or APIs by this continuation. Account listing reads passwd/group metadata only. No unrestricted root command interface was introduced.

## Regression and artifact verification

The final image checksum was independently read from the workspace and matches the value above. Guest lifecycle evidence is `guest-run1/lifecycle-result.json`: `guest_ready.sway_ready=true`, `guest_ready.dock_ready=true`, action status 0, shutdown requested, runner status 0, and `clean_shutdown=true`. Logs and screenshots are preserved beside that record. Prior candidate images and attempts remain preserved under `build/output/verification-20261211-prompt41/` and `build/output/verification-20261212-prompt41/`.

Regression command for this continuation:

```text
python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs
```

The requested regression command could not run in this session: `wsl.exe -d Ubuntu -u root` returned `Wsl/Service/E_ACCESSDENIED`, and the Windows host has no Python installation (`py -0p` reported no installed Pythons). The test total therefore remains **unverified for this source state**; the historical Prompt 4 count of 331 passed, 1 skipped does not cover these changes. `git diff --check` returned clean. `bash -n scripts/run-qemu.sh` could not run because WSL denied startup. The historical Sway-parser skip is due to Sway being absent on the host; the guest parser was previously invoked successfully on the Prompt 4 image. The new final candidate itself reached a running Sway session, but this continuation does not claim a parser result for that candidate.

## Remaining blockers

Prompt 4 cannot be marked complete until successful and denied Polkit/D-Bus flows, real account/authentication and lock operations, in-guest power and session lifecycle actions, broader USB busy/hotplug/denial cases, removal of the DND placeholder, service lifecycle/reliability checks, and suitable physical audio/Wi-Fi/display/GPU acceptance have evidence. Prompt 5 has not started.
