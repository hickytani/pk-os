# PK Settings support matrix

PK Settings is the native `pk-settings` GTK application. The legacy desktop
entry name `pk-control-center.desktop` remains as a single launcher alias.
Pages query backends when opened and after supported changes.

| Page | Backend and current behavior |
|---|---|
| Appearance | Persists the existing PK dark/light preference and writes Sway/Wofi theme files. |
| Display | Reads Wayland outputs with `wlr-randr`; listed resolution and scale choices apply to the current session. Brightness uses `brightnessctl` only when a backlight exists. Display choices are not yet persisted across logins. |
| Network | Reads NetworkManager device state and can toggle the Wi-Fi radio when `nmcli` is installed. Otherwise the page reports the service unavailable. |
| Sound | Reads and sets PipeWire default output volume through `wpctl`; refreshes from the backend. |
| Microphone and privacy | Reads and toggles the PipeWire default input mute state. Per-application permission policy is not available. |
| Bluetooth and peripherals | Uses `bluetoothctl` only when BlueZ reports a controller; missing adapters are disabled and explained. |
| Power | Reads battery state from sysfs. No battery or external-power state is not guessed. Suspend policy controls are unavailable. |
| Notifications | Reads and writes Mako's do-not-disturb mode. Notification history remains managed by Mako. |
| Keyboard and shortcuts | Shows input device state from Sway IPC. Configuration writes are not implemented. |
| Mouse and touchpad | Shows Sway input state. Device configuration writes are not implemented. |
| Users and security | Shows the logged-in account. Account and privilege changes are unavailable without a PolicyKit helper. |
| Storage | Shows mounted filesystem usage from `/proc/mounts` and `statvfs`. |
| About PK-OS | Shows os-release, kernel, architecture, desktop session and memory from system sources. |

Settings never makes a backend look available when its device/service is
missing. Backend failures are shown as errors and the page is refreshed from
the reported state.
