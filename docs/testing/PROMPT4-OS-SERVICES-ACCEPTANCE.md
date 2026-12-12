# Prompt 4 — Real OS Services, Hardware Integration and Security

**Decision: PARTIAL**
**Verification date: 2026-12-11**
**Image:** `build/output/verification-20261211-prompt4/final3/pk-os-sway.raw`
**SHA-256:** `ceb73fbae78d1a33e9b74dba9dd45565e1991324448de8eb8b1212f128605e0d`

Prompt 4 adds an unprivileged, per-session PK service broker and connects the native settings surfaces to real guest services. The exact final3 image booted Sway and the dock in a supervised QEMU snapshot run, returned service diagnostics successfully, and shut down cleanly. Its first attempt did not reach readiness before the startup deadline; the retry reached readiness and completed all actions. This prompt remains partial because VM hardware cannot prove physical device behavior, several hardware services are unavailable in QEMU, and important account, authentication, power, and removable-media acceptance remains open.

## Implementation

- `shell/src/services/client.py`, `daemon.py`, and `session.py` define the versioned local JSON-over-Unix-socket API, client wrappers, and session-owned broker lifecycle.
- The broker uses a private per-user runtime directory and socket, same-UID peer credentials, bounded requests/workers/timeouts, strict parameter validation, and a fixed operation allowlist. It does not accept arbitrary commands, paths, credentials, or executables.
- Operations cover health/diagnostics, current user, system overview/hardware, NetworkManager and kernel network state, PipeWire volume/microphone/default devices, Wayland display state/modes/scale, brightness, Bluetooth, Mako DND, mounted filesystems and block devices, removable USB mount/unmount through UDisks, and allowlisted power requests. A guest diagnostics timeout-signature mismatch found during acceptance was fixed and covered by a regression test.
- PK Settings, System Monitor, PK Files, the status panel, and desktop controls use typed broker calls for supported operations. Wi-Fi is unavailable and disabled when NetworkManager reports no wireless interface; the QEMU guest has Ethernet only.
- The graphical image now includes NetworkManager, WPA supplicant/regulatory data, UDisks2, polkitd, pciutils, and usbutils. QEMU uses its isolated user-mode NAT network, not a host bridge.
- Image creation locks only empty root/pkos passwords, removes the desktop account from the broad sudo group, and installs a narrow power-command sudoers policy. Existing password hashes are preserved.

## Acceptance evidence

The final2 control acceptance and final3 diagnostics/parser acceptance used the local RFB/QMP input harness and screenshots; no browser or host desktop interaction was used. The captured frame size was 1280×800. The final2 controls run and final3 diagnostics retry report clean QMP ACPI shutdown and QEMU exit status 0.

| Area | Result on final2 | Evidence / limitation |
|---|---|---|
| Sway, dock, Quick Settings | **PASS** — guest reached Sway-ready and dock-ready markers; Quick Settings opened and its close button dismissed it | `build/output/verification-20261211-prompt4/final2/guest-run1/desktop-after-broker-warmup.png`, `quick-settings-wifi-truth.png`, `lifecycle-result.json`, `qemu-boot.log` |
| Broker health and permissions | **PASS** — health returned ready, protocol 1, UID 1000; service log recorded broker ready without an exception | `guest-run1/final-service-readback.png`, `guest-run1/final-broker-log.png` |
| Diagnostics broker operation | **PASS on final3** — `diagnostics.snapshot` returned NetworkManager, UDisks and polkit active, PipeWire/display tools installed, logind present, UID 1000 | `build/output/verification-20261211-prompt4/final3/guest-run2/diagnostics-snapshot.png`; this exact-image request verifies the timeout-signature repair |
| Network | **PASS for VM Ethernet** — broker reported NetworkManager connected on `ens2`, DHCP address `10.0.2.15`, default route via `10.0.2.2`; `wifi_available=false` and `wifi_enabled=null`. Wi-Fi control is visibly disabled with “no wireless adapter.” | `guest-run1/final-service-readback.png`, `quick-settings-wifi-truth.png`; no Wi-Fi adapter/SSID credentials were available to test Wi-Fi association or reconnect behavior. |
| Audio controls | **PASS for PipeWire state changes in the VM** — Quick Settings changed volume from 1.00 to 0.61; the status panel and subsequent `audio.state` readback showed 0.61. Microphone mute changed to muted and back to live; the panel reflected the muted state. | `guest-run1/quick-settings-volume-updated.png`, `quick-settings-microphone-muted.png`, `quick-settings-microphone-restored.png`, `final-service-readback.png`. Guest audio devices are virtual/dummy; audible speaker playback and physical microphone capture were not tested. |
| Storage inventory | **PASS for read-only inventory** — broker listed the root filesystem, EFI partition, and virtio disk/partition UUIDs via lsblk | `guest-run1/final-service-readback.png`; no disposable removable USB filesystem was attached, so UDisks mount/unmount was not exercised in the guest. Formatting is not supported by this broker. |
| Brightness, Bluetooth, battery | **Truthful unavailable state** in Quick Settings: no backlight device, no Bluetooth adapter, and no battery detected | `guest-run1/quick-settings-wifi-truth.png`; power/brightness/device controls were not exercised on physical hardware. |
| DND, notification actions | **Source and API implemented; guest action unverified** | Mako was started by the session. No guest notification was generated/dismissed and DND state was not toggled/read back in final2. |
| Display mode/scale | **Source and API implemented; guest change unverified** | Guest runs at 1280×800 using QEMU virtio-vga and wlroots Pixman. No mode or scale change was applied. |
| Power | **Allowlisted broker request implemented; action unverified** | No poweroff/reboot/suspend operation was invoked from the guest. Suspend/resume, lock, and logout are not accepted. |
| Accounts and security | **Partial** | Offline image hardening and current-user query are implemented; no first-user setup, password-change UI, account administration, polkit authentication agent, or comprehensive authorization review was completed. |
| Sway parser | **PASS with renderer limitation** | Host suite skipped its parser test because Sway is absent on the host. `sway -C -c /etc/pk-os/sway/config` returned status 0 on final3. The software-rendered VM emitted a missing-DRM-lease-manager warning. The normal Sway session loaded its configuration and reached the ready marker. | `build/output/verification-20261211-prompt4/final3/guest-run2/sway-parser-status.png` |
| Renderer/performance | **Limited** | The guest uses `WLR_RENDERER=pixman` with virtio-vga; logs show wlroots warning that buffers are not released immediately. No reliable latency/FPS or physical-GPU benchmark was collected. The configured renderer is not proof of hardware acceleration. |

The keyboard/pointer harness uses QMP qcodes and RFB, not a browser. The controls evidence is `final2/guest-run1/ui-input-evidence.json`; final3 diagnostics/parser events are `final3/guest-run2/ui-input-evidence.json`. `final3/guest-run2/lifecycle-result.json` records readiness and clean shutdown. A preceding final1 candidate identified and fixed false Wi-Fi availability; final1 and final2 are preserved separately and are not the release candidate. The first final3 attempt is preserved at `final3/guest-run1/` with its readiness timeout; the successful retry is `final3/guest-run2/`.

## Regression and build

Final regression command after the diagnostics fix:

```text
python3 -m pytest shell/tests scripts/tests intelligence/tests -q -rs
331 passed, 1 skipped
```

The skip is `scripts/tests/test_sway_session.py:176`: this host does not have the Sway parser installed. It is not a product-test success or failure. `git diff --check` completed without whitespace errors. The rootfs build used Debian Bookworm graphical dependencies; the generated archive is preserved under `build/output/verification-20261211-prompt4/rootfs/`. The first packaging attempt exposed a relative-path error in checksum-file writing; the path was corrected, the completed rootfs archive was independently hashed, and the final disk image was then assembled from it.

## Remaining work before Prompt 4 can be complete

1. Verify physical speaker output and capture-capable microphone detection/mute on supported hardware; distinguish virtual/dummy PipeWire nodes from physical capture endpoints in every UI.
2. Test Wi-Fi discovery, secret-safe connection, reconnection, and authorization on a guest with a real wireless device; current implementation covers state/radio only.
3. Exercise display mode/scale changes, brightness, Bluetooth, actual DND and notification dismissal, power requests and suspend/resume on suitable hardware.
4. Attach a disposable USB filesystem to a VM and verify removable-only mount/unmount plus refusal for non-removable/system volumes.
5. Complete first-user setup, credential change, login/lock, polkit authorization, and negative privilege tests. Review that the narrow sudoers allowlist and session service lifecycle meet the intended threat model.
6. Verify renderer/device identification and performance on physical GPU hardware; Pixman QEMU results do not demonstrate acceleration.

Prompt 2 and Prompt 3 retain their independent PARTIAL decisions. Prompt 5 has not started.


## Prompt 4.1 continuation

See [PROMPT4-1-SERVICE-COMPLETION-ACCEPTANCE.md](PROMPT4-1-SERVICE-COMPLETION-ACCEPTANCE.md) for the 2026-12-12 exact-image continuation, DND and disposable USB evidence, expanded account/display source work, regression environment block, and remaining Prompt 4 blockers. Prompt 4 remains PARTIAL; Prompt 5 has not started.
