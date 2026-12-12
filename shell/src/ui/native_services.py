"""Typed, unprivileged service layer for the native PK applications.

This module deliberately keeps filesystem, procfs and fixed backend commands
out of GTK callbacks. It never invokes a shell and it never runs as root.
"""

from __future__ import annotations

import configparser
import ctypes
import errno
import json
import os
import platform
import pwd
import re
import shutil
import signal
import subprocess
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


class ServiceError(RuntimeError):
    """A safe, user-facing operation could not be completed."""


def _command(argv: list[str], timeout: float = 4.0) -> subprocess.CompletedProcess[str]:
    """Run an explicit backend command without a shell or inherited stdin."""
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                              check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(argv, 127, "", str(exc))


@dataclass(frozen=True)
class FileEntry:
    path: Path
    name: str
    kind: str
    size: int
    modified: float
    readable: bool
    writable: bool


class FilesService:
    """Unprivileged file operations; existing paths are never overwritten."""

    PLACES = ("Desktop", "Documents", "Downloads", "Pictures", "Music", "Videos")

    def __init__(self, home: Path | None = None, data_home: Path | None = None) -> None:
        self.home = (home or Path.home()).resolve()
        self.data_home = data_home or Path(os.environ.get("XDG_DATA_HOME", self.home / ".local/share"))

    @staticmethod
    def canonical(value: str | Path, *, must_exist: bool = False) -> Path:
        try:
            # Normalize `.`/`..` but preserve the final symlink entry so delete
            # and copy operations act on the link itself rather than its target.
            path = Path(os.path.abspath(os.fspath(Path(value).expanduser())))
        except (OSError, RuntimeError, ValueError) as exc:
            raise ServiceError(f"Cannot resolve path: {exc}") from exc
        if must_exist and not path.exists() and not path.is_symlink():
            raise ServiceError("The selected path does not exist")
        return path

    @staticmethod
    def _existing(path: str | Path) -> Path:
        item = FilesService.canonical(path, must_exist=True)
        if not item.exists() and not item.is_symlink():
            raise ServiceError("The item no longer exists")
        return item

    @staticmethod
    def _name(name: str) -> str:
        if not name or name in (".", "..") or "/" in name or "\\" in name or "\0" in name:
            raise ServiceError("Enter a single valid file name")
        return name

    def places(self) -> list[tuple[str, Path]]:
        return [("Home", self.home), *((name, self.home / name) for name in self.PLACES
                                       if (self.home / name).is_dir())]

    def list_directory(self, directory: str | Path, *, show_hidden: bool = False,
                       sort_by: str = "name", reverse: bool = False) -> list[FileEntry]:
        parent = self._existing(directory)
        if not parent.is_dir():
            raise ServiceError("The selected path is not a folder")
        try:
            result = []
            for path in parent.iterdir():
                if not show_hidden and path.name.startswith("."):
                    continue
                try:
                    info = path.lstat()
                    kind = "Folder" if path.is_dir() and not path.is_symlink() else (
                        "Link" if path.is_symlink() else "File")
                    result.append(FileEntry(path, path.name, kind, info.st_size, info.st_mtime,
                                             os.access(path, os.R_OK), os.access(path, os.W_OK)))
                except OSError:
                    continue
            key = {
                "name": lambda e: e.name.casefold(),
                "type": lambda e: (e.kind.casefold(), e.name.casefold()),
                "size": lambda e: (e.size, e.name.casefold()),
                "modified": lambda e: (e.modified, e.name.casefold()),
            }.get(sort_by)
            if key is None:
                raise ServiceError("Unsupported sorting field")
            return sorted(result, key=key, reverse=reverse)
        except PermissionError as exc:
            raise ServiceError("Permission denied while reading this folder") from exc
        except OSError as exc:
            raise ServiceError(f"Could not read this folder: {exc.strerror or exc}") from exc

    def search(self, directory: str | Path, query: str, *, show_hidden: bool = False,
               limit: int = 500) -> list[Path]:
        base = self._existing(directory)
        if not base.is_dir():
            raise ServiceError("Search starts from a folder")
        needle = query.casefold().strip()
        if not needle:
            return []
        results: list[Path] = []
        for parent, dirs, files in os.walk(base, followlinks=False, onerror=lambda _e: None):
            dirs[:] = [d for d in dirs if (show_hidden or not d.startswith("."))]
            for name in dirs + files:
                if (show_hidden or not name.startswith(".")) and needle in name.casefold():
                    results.append(Path(parent) / name)
                    if len(results) >= limit:
                        return results
        return results

    def create_folder(self, parent: str | Path, name: str) -> Path:
        return self._create(parent, name, folder=True)

    def create_file(self, parent: str | Path, name: str) -> Path:
        return self._create(parent, name, folder=False)

    def _create(self, parent: str | Path, name: str, *, folder: bool) -> Path:
        parent_path = self._existing(parent)
        if not parent_path.is_dir():
            raise ServiceError("The selected location is not a folder")
        target = parent_path / self._name(name)
        try:
            if folder:
                target.mkdir()
            else:
                with target.open("x", encoding="utf-8"):
                    pass
            return target
        except FileExistsError as exc:
            raise ServiceError("An item with that name already exists") from exc
        except OSError as exc:
            raise ServiceError(f"Could not create the item: {exc.strerror or exc}") from exc

    def rename(self, source: str | Path, new_name: str) -> Path:
        item = self._existing(source)
        clean_name = self._name(new_name)
        if clean_name == item.name:
            return item
        target = item.with_name(clean_name)
        return self._move_no_overwrite(item, target)

    def copy(self, source: str | Path, destination: str | Path) -> Path:
        item, parent = self._existing(source), self._existing(destination)
        if not parent.is_dir():
            raise ServiceError("Copy destination must be a folder")
        return self._copy_to(item, parent / item.name)

    @staticmethod
    def _copy_to(item: Path, target: Path) -> Path:
        if target.exists() or target.is_symlink():
            raise ServiceError("An item with that name already exists; nothing was overwritten")
        temporary = target.with_name(f".pkos-copy-{uuid.uuid4().hex}")
        try:
            if item.is_dir() and not item.is_symlink():
                shutil.copytree(item, temporary, symlinks=True)
            else:
                shutil.copy2(item, temporary, follow_symlinks=False)
            FilesService._rename_noreplace(temporary, target)
        except OSError as exc:
            if temporary.is_dir() and not temporary.is_symlink():
                shutil.rmtree(temporary, ignore_errors=True)
            else:
                temporary.unlink(missing_ok=True)
            if exc.errno == errno.EEXIST:
                raise ServiceError("An item with that name already exists; nothing was overwritten") from exc
            raise ServiceError(f"Could not copy the item: {exc.strerror or exc}") from exc
        return target

    def move(self, source: str | Path, destination: str | Path) -> Path:
        item, parent = self._existing(source), self._existing(destination)
        if not parent.is_dir():
            raise ServiceError("Move destination must be a folder")
        if item.parent == parent:
            return item
        return self._move_no_overwrite(item, parent / item.name)

    def duplicate(self, source: str | Path) -> Path:
        item = self._existing(source)
        suffix = item.suffix if item.is_file() else ""
        stem = item.name[:-len(suffix)] if suffix else item.name
        candidate = item.with_name(f"{stem} (copy){suffix}")
        serial = 2
        while candidate.exists() or candidate.is_symlink():
            candidate = item.with_name(f"{stem} (copy {serial}){suffix}")
            serial += 1
        return self._copy_to(item, candidate)

    def _move_no_overwrite(self, source: Path, target: Path) -> Path:
        if source == target or source in target.parents:
            raise ServiceError("A folder cannot be moved inside itself")
        try:
            self._rename_noreplace(source, target)
            return target
        except OSError as exc:
            if exc.errno == errno.EEXIST:
                raise ServiceError("An item with that name already exists; nothing was overwritten") from exc
            if exc.errno == errno.EXDEV:
                temporary = target.with_name(f".pkos-move-{uuid.uuid4().hex}")
                try:
                    if source.is_dir() and not source.is_symlink():
                        shutil.copytree(source, temporary, symlinks=True)
                    else:
                        shutil.copy2(source, temporary, follow_symlinks=False)
                    self._rename_noreplace(temporary, target)
                    if source.is_dir() and not source.is_symlink():
                        shutil.rmtree(source)
                    else:
                        source.unlink()
                    return target
                except OSError as move_exc:
                    if temporary.is_dir() and not temporary.is_symlink():
                        shutil.rmtree(temporary, ignore_errors=True)
                    else:
                        temporary.unlink(missing_ok=True)
                    if move_exc.errno == errno.EEXIST:
                        raise ServiceError("An item with that name already exists; nothing was overwritten") from move_exc
                    raise ServiceError(f"Cross-device move did not complete: {move_exc.strerror or move_exc}") from move_exc
            raise ServiceError(f"Could not move the item: {exc.strerror or exc}") from exc

    @staticmethod
    def _rename_noreplace(source: Path, target: Path) -> None:
        """Use Linux renameat2(RENAME_NOREPLACE) to prevent TOCTOU clobbering."""
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is None:
            raise OSError(errno.ENOTSUP, "atomic no-overwrite rename is unavailable")
        renameat2.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
        renameat2.restype = ctypes.c_int
        result = renameat2(-100, os.fsencode(source), -100, os.fsencode(target), 1)  # AT_FDCWD, RENAME_NOREPLACE
        if result != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(target))

    def delete(self, path: str | Path) -> None:
        item = self._existing(path)
        if item.parent == item or item in (Path("/home"), Path("/mnt"), Path("/media")):
            raise ServiceError("This system location cannot be deleted")
        try:
            if item.is_symlink() or not item.is_dir():
                item.unlink()
            else:
                shutil.rmtree(item)
        except OSError as exc:
            raise ServiceError(f"Could not delete the item: {exc.strerror or exc}") from exc

    def trash(self, path: str | Path) -> Path:
        """Move an item into XDG Trash on the same filesystem, without clobbering."""
        item = self._existing(path)
        trash_root = self.data_home / "Trash"
        files = trash_root / "files"
        info = trash_root / "info"
        files.mkdir(parents=True, exist_ok=True)
        info.mkdir(parents=True, exist_ok=True)
        target = files / item.name
        suffix = 1
        while target.exists() or target.is_symlink():
            target = files / f"{item.name}.{suffix}"
            suffix += 1
        try:
            if item.lstat().st_dev != files.stat().st_dev:
                raise ServiceError("Trash on another filesystem is not supported yet")
            self._rename_noreplace(item, target)
            encoded = urllib.parse.quote(str(item), safe="/")
            trash_info = info / f"{target.name}.trashinfo"
            trash_info.write_text(f"[Trash Info]\nPath={encoded}\nDeletionDate={time.strftime('%Y-%m-%dT%H:%M:%S')}\n",
                                  encoding="utf-8")
            return target
        except OSError as exc:
            if target.exists() and not item.exists():
                try:
                    self._rename_noreplace(target, item)
                except OSError:
                    pass
            raise ServiceError(f"Could not move the item to Trash: {exc.strerror or exc}") from exc

    def restore_from_trash(self, trashed_name: str) -> Path:
        """Restore one item from this user's XDG Trash without overwriting."""
        name = self._name(trashed_name)
        root = self.data_home / "Trash"
        source = root / "files" / name
        metadata = root / "info" / f"{name}.trashinfo"
        if not source.exists() and not source.is_symlink():
            raise ServiceError("The trashed item no longer exists")
        try:
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(metadata, encoding="utf-8")
            original = urllib.parse.unquote(parser.get("Trash Info", "Path"))
        except (OSError, configparser.Error) as exc:
            raise ServiceError("Trash metadata is missing or invalid") from exc
        target = Path(original)
        if not target.is_absolute() or target.exists() or target.is_symlink():
            raise ServiceError("The original location is unavailable or already contains an item")
        self._move_no_overwrite(source, target)
        metadata.unlink(missing_ok=True)
        return target

    @staticmethod
    def mounted_volumes(mount_file: Path = Path("/proc/mounts")) -> list[tuple[str, str]]:
        mounts: list[tuple[str, str]] = []
        pseudo = {"proc", "sysfs", "devtmpfs", "tmpfs", "cgroup", "cgroup2", "securityfs",
                  "pstore", "debugfs", "tracefs", "configfs", "fusectl", "mqueue", "autofs",
                  "rpc_pipefs", "devpts", "bpf", "nsfs", "overlay"}
        try:
            for line in mount_file.read_text().splitlines():
                fields = line.split()
                if len(fields) < 3:
                    continue
                path = urllib.parse.unquote(fields[1].replace("\\040", " "))
                if fields[2] not in pseudo and path.startswith("/"):
                    mounts.append((path, fields[2]))
        except OSError:
            pass
        return sorted(set(mounts))

    def properties(self, path: str | Path) -> dict[str, str]:
        item = self._existing(path)
        try:
            info = item.lstat()
            owner = pwd.getpwuid(info.st_uid).pw_name
        except (KeyError, OSError):
            owner = str(info.st_uid)
        return {"Name": item.name or str(item), "Location": str(item.parent),
                "Type": "Symbolic link" if item.is_symlink() else "Folder" if item.is_dir() else "File",
                "Size": str(info.st_size), "Owner": owner,
                "Permissions": oct(info.st_mode & 0o777),
                "Modified": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(info.st_mtime))}


@dataclass(frozen=True)
class ProcessInfo:
    pid: int
    name: str
    user: str
    state: str
    memory_kib: int
    command: str
    cpu_percent: float


class SystemService:
    """Read live process and system information from Linux procfs/sysfs."""

    def __init__(self, proc: Path = Path("/proc"), sysfs: Path = Path("/sys")) -> None:
        self.proc = proc
        self.sysfs = sysfs
        self._cpu_previous = self._cpu_counters()
        self._process_previous: dict[int, tuple[int, float]] = {}
        self._network_previous = self.network_counters(proc)
        self._network_time = time.monotonic()

    def _cpu_counters(self) -> tuple[int, int]:
        try:
            parts = (self.proc / "stat").read_text().splitlines()[0].split()[1:]
            # Fields after steal (guest and guest_nice) are already included in
            # user and nice. Excluding them prevents double-counting CPU time.
            values = [int(x) for x in parts[:8]]
            return sum(values), values[3] + (values[4] if len(values) > 4 else 0)
        except (OSError, ValueError, IndexError):
            return 0, 0

    def cpu_percent(self) -> float | None:
        current = self._cpu_counters()
        old, self._cpu_previous = self._cpu_previous, current
        total, idle = current[0] - old[0], current[1] - old[1]
        return round(max(0.0, min(100.0, (total - idle) * 100.0 / total)), 1) if total > 0 else None

    def memory(self) -> dict[str, int | None]:
        values: dict[str, int] = {}
        try:
            for line in (self.proc / "meminfo").read_text().splitlines():
                key, _, rest = line.partition(":")
                parts = rest.split()
                if parts and key in ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree"):
                    values[key] = int(parts[0])
        except (OSError, ValueError):
            pass
        total, free = values.get("MemTotal"), values.get("MemAvailable")
        swap, swap_free = values.get("SwapTotal"), values.get("SwapFree")
        return {"total_kib": total, "used_kib": total - free if total is not None and free is not None else None,
                "swap_total_kib": swap, "swap_used_kib": swap - swap_free if swap is not None and swap_free is not None else None}

    def overview(self) -> dict[str, str]:
        cpu = self.cpu_percent()
        try:
            uptime = float((self.proc / "uptime").read_text().split()[0])
            uptime_text = f"{int(uptime // 86400)}d {int(uptime % 86400 // 3600)}h {int(uptime % 3600 // 60)}m"
        except (OSError, ValueError, IndexError):
            uptime_text = "Unavailable"
        try:
            loads = " ".join((self.proc / "loadavg").read_text().split()[:3])
        except OSError:
            loads = "Unavailable"
        mem = self.memory()
        try:
            disks = shutil.disk_usage("/")
            disk_text = f"{disks.used // (1024**3)} / {disks.total // (1024**3)} GiB ({disks.used * 100 // max(1, disks.total)}%)"
        except OSError:
            disk_text = "Unavailable"
        return {"CPU": f"{cpu}%" if cpu is not None else "Measuring first sample…",
                "Memory": self._memory_label(mem.get("used_kib"), mem.get("total_kib")),
                "Swap": self._memory_label(mem.get("swap_used_kib"), mem.get("swap_total_kib")),
                "Uptime": uptime_text, "Load average": loads, "Root filesystem": disk_text}

    @staticmethod
    def _memory_label(used: int | None, total: int | None) -> str:
        if used is None or total is None:
            return "Unavailable"
        return f"{used // 1024} / {total // 1024} MiB ({used * 100 // max(1, total)}%)"

    def processes(self) -> list[ProcessInfo]:
        records = []
        for item in self.proc.iterdir():
            if not item.name.isdecimal():
                continue
            try:
                stat = (item / "stat").read_text()
                right = stat.rfind(")")
                name = stat[stat.find("(") + 1:right]
                fields = stat[right + 2:].split()
                status = (item / "status").read_text().splitlines()
                uid_line = next((line for line in status if line.startswith("Uid:")), "Uid:\t0")
                uid = int(uid_line.split()[1])
                try:
                    user = pwd.getpwuid(uid).pw_name
                except KeyError:
                    user = str(uid)
                rss = int(fields[21]) if len(fields) > 21 else 0
                ticks = int(fields[11]) + int(fields[12]) if len(fields) > 12 else 0
                now = time.monotonic()
                previous = self._process_previous.get(int(item.name))
                cpu = 0.0
                if previous and now > previous[1]:
                    cpu = max(0.0, min(100.0, (ticks - previous[0]) / os.sysconf("SC_CLK_TCK") / (now - previous[1]) * 100))
                self._process_previous[int(item.name)] = (ticks, now)
                cmd = (item / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
                records.append(ProcessInfo(int(item.name), name, user, fields[0], rss * (os.sysconf("SC_PAGE_SIZE") // 1024), cmd or name, round(cpu, 1)))
            except (OSError, ValueError, IndexError):
                continue
        active = {process.pid for process in records}
        self._process_previous = {pid: sample for pid, sample in self._process_previous.items() if pid in active}
        return records

    @staticmethod
    def network_counters(proc: Path = Path("/proc")) -> dict[str, tuple[int, int]]:
        counters: dict[str, tuple[int, int]] = {}
        try:
            for line in (proc / "net/dev").read_text().splitlines()[2:]:
                name, _, values = line.partition(":")
                fields = values.split()
                if len(fields) >= 9 and name.strip() != "lo":
                    counters[name.strip()] = (int(fields[0]), int(fields[8]))
        except (OSError, ValueError):
            pass
        return counters

    def network_rates(self) -> dict[str, tuple[float, float]]:
        current = self.network_counters(self.proc)
        now = time.monotonic()
        elapsed = max(0.001, now - self._network_time)
        rates = {name: (max(0, rx - self._network_previous.get(name, (rx, tx))[0]) / elapsed,
                        max(0, tx - self._network_previous.get(name, (rx, tx))[1]) / elapsed)
                 for name, (rx, tx) in current.items()}
        self._network_previous, self._network_time = current, now
        return rates

    def hardware(self) -> dict[str, str]:
        values: dict[str, str] = {}
        try:
            lines = (self.proc / "cpuinfo").read_text().splitlines()
            model = next((line.partition(":")[2].strip() for line in lines
                          if line.lower().startswith(("model name", "hardware"))), "CPU model unavailable")
            values["Processor"] = model
            logical = sum(1 for line in lines if line.lower().startswith("processor"))
            values["Logical CPUs"] = str(logical or os.cpu_count() or "Unavailable")
        except OSError:
            values["Processor"] = "CPU details unavailable"
            values["Logical CPUs"] = str(os.cpu_count() or "Unavailable")
        values["Architecture"] = platform.machine()
        renderer = os.environ.get("WLR_RENDERER")
        values["Renderer"] = (f"Compositor renderer configured: {renderer} (not independently queried)"
                              if renderer else "Compositor renderer not reported")
        try:
            cards = []
            for device in (self.sysfs / "class/drm").glob("card[0-9]*"):
                vendor, model = device / "device/vendor", device / "device/device"
                if vendor.is_file() and model.is_file():
                    driver = device / "device/driver"
                    driver_name = driver.resolve().name if driver.exists() else "driver unavailable"
                    cards.append(f"{device.name}: vendor {vendor.read_text().strip()}, device "
                                 f"{model.read_text().strip()}, driver {driver_name}")
            values["Graphics devices"] = "\n".join(cards) if cards else "No GPU telemetry interface detected"
        except OSError:
            values["Graphics devices"] = "GPU information unavailable"
        try:
            result = _command(["lsblk", "--json", "--bytes", "--output",
                               "NAME,TYPE,SIZE,MODEL,TRAN,FSTYPE,LABEL,UUID,MOUNTPOINTS"], timeout=3.0)
            if result.returncode == 0:
                payload = json.loads(result.stdout)
                rows = []
                def walk(items):
                    for item in items:
                        rows.append(" / ".join(str(item.get(key) or "-") for key in
                                               ("name", "type", "size", "model", "tran", "fstype", "label", "uuid", "mountpoints")))
                        walk(item.get("children") or [])
                walk(payload.get("blockdevices") or [])
                values["Storage devices"] = "\n".join(rows) if rows else "No block devices reported"
            else:
                values["Storage devices"] = "lsblk could not enumerate block devices"
        except (OSError, ValueError, TypeError):
            values["Storage devices"] = "Block device inventory unavailable"
        try:
            batteries = []
            for device in (self.sysfs / "class/power_supply").iterdir():
                kind = (device / "type").read_text().strip()
                if kind == "Battery":
                    capacity = (device / "capacity").read_text().strip()
                    status = (device / "status").read_text().strip()
                    batteries.append(f"{device.name}: {capacity}% ({status})")
            values["Battery"] = "\n".join(batteries) if batteries else "No battery device detected"
        except OSError:
            values["Battery"] = "Battery information unavailable"
        for name, argv in (("PCI devices", ["lspci", "-nnk"]), ("USB devices", ["lsusb"])):
            if not shutil.which(argv[0]):
                values[name] = f"{argv[0]} inventory tool is not installed"
                continue
            result = _command(argv, timeout=3.0)
            values[name] = result.stdout.strip() if result.returncode == 0 else f"{name} inventory unavailable"
        return values

    def terminate_user_process(self, pid: int) -> None:
        if pid <= 1 or pid == os.getpid():
            raise ServiceError("This critical process cannot be terminated from System Monitor")
        pidfd_open = getattr(os, "pidfd_open", None)
        pidfd_send_signal = getattr(signal, "pidfd_send_signal", None)
        if pidfd_open is None or pidfd_send_signal is None:
            raise ServiceError("Safe process termination is unavailable on this system")
        proc = self.proc / str(pid)
        pidfd = None
        try:
            # Pin the process identity before reading procfs so a PID reused
            # between validation and SIGTERM can never target a new process.
            pidfd = pidfd_open(pid, 0)
            uid_line = next(line for line in (proc / "status").read_text().splitlines() if line.startswith("Uid:"))
            uid = int(uid_line.split()[1])
            if uid != os.getuid():
                raise ServiceError("Only processes owned by the current user can be terminated")
            stat = (proc / "stat").read_text()
            comm = stat[stat.find("(") + 1:stat.rfind(")")]
            protected = {"systemd", "sway", "pk-session", "pk-panel-status", "pk-desktop-surface",
                         "dbus-daemon", "pipewire", "wireplumber", "mako"}
            if comm in protected or pid == os.getppid():
                raise ServiceError("This session or system process is protected")
            pidfd_send_signal(pidfd, signal.SIGTERM)
        except ServiceError:
            raise
        except ProcessLookupError as exc:
            raise ServiceError("The selected process has already exited") from exc
        except (OSError, StopIteration, ValueError) as exc:
            raise ServiceError(f"Could not request process exit: {exc}") from exc
        finally:
            if pidfd is not None:
                os.close(pidfd)


class SettingsService:
    """Explicit controls for available per-user settings backends."""

    @staticmethod
    def audio_state() -> dict[str, Any]:
        if not shutil.which("wpctl"):
            return {"available": False, "message": "PipeWire audio service unavailable"}
        status = _command(["wpctl", "status", "-n"], timeout=1.5)
        outputs, inputs = SettingsService.parse_audio_nodes(status.stdout if status.returncode == 0 else "")
        volume = _command(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], timeout=1.5)
        source = _command(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"], timeout=1.5)
        if volume.returncode:
            return {"available": False, "message": "No default audio output device"}
        return {"available": True, "volume": volume.stdout.strip(),
                "microphone_muted": "MUTED" in source.stdout,
                "microphone_available": source.returncode == 0,
                "devices": status.stdout.strip() if status.returncode == 0 else "Audio device list unavailable",
                "outputs": outputs, "inputs": inputs}

    @staticmethod
    def parse_audio_nodes(status: str) -> tuple[list[dict[str, str | int | bool]], list[dict[str, str | int | bool]]]:
        outputs: list[dict[str, str | int | bool]] = []
        inputs: list[dict[str, str | int | bool]] = []
        current: list[dict[str, str | int | bool]] | None = None
        for line in status.splitlines():
            stripped = line.strip()
            if stripped.endswith("Sinks:"):
                current = outputs
                continue
            if stripped.endswith("Sources:"):
                current = inputs
                continue
            if stripped.endswith(":") and ("Sinks" not in stripped and "Sources" not in stripped):
                current = None
            if current is None:
                continue
            match = re.match(r"^\s*[│| ]*([*]?)\s*(\d+)\.\s+(.+?)\s*$", line)
            if match:
                current.append({"id": int(match.group(2)), "name": match.group(3),
                                "default": match.group(1) == "*"})
        return outputs, inputs

    @staticmethod
    def select_audio_device(direction: str, node_id: int) -> None:
        if direction not in {"output", "input"} or type(node_id) is not int or node_id < 1:
            raise ServiceError("Audio device selection is invalid")
        state = SettingsService.audio_state()
        choices = state.get("outputs" if direction == "output" else "inputs", [])
        if not any(item.get("id") == node_id for item in choices if isinstance(item, dict)):
            raise ServiceError("That device is not a current PipeWire output or input")
        result = _command(["wpctl", "set-default", str(node_id)], timeout=3.0)
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Default audio device could not be changed")

    @staticmethod
    def set_volume(value: float) -> str:
        if not 0 <= value <= 1.5:
            raise ServiceError("Volume must be between 0 and 150 percent")
        changed = _command(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{value:.2f}"])
        state = _command(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"]) if not changed.returncode else changed
        if state.returncode:
            raise ServiceError(state.stderr.strip() or "Audio volume could not be changed")
        return state.stdout.strip()

    @staticmethod
    def toggle_microphone() -> bool:
        changed = _command(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"])
        if changed.returncode:
            raise ServiceError(changed.stderr.strip() or "Microphone mute could not be changed")
        state = _command(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
        if state.returncode:
            raise ServiceError(state.stderr.strip() or "Microphone state is unavailable")
        return "MUTED" in state.stdout

    @staticmethod
    def network_state() -> dict[str, str | bool | None]:
        if not shutil.which("nmcli"):
            return {"available": False, "wifi_enabled": None, "message": "NetworkManager is unavailable"}
        state = _command(["nmcli", "-t", "-f", "DEVICE,TYPE,STATE,CONNECTION", "device"], timeout=2.0)
        if state.returncode:
            return {"available": False, "wifi_enabled": None,
                    "message": state.stderr.strip() or "NetworkManager query failed"}
        wifi_available = any(
            len(fields := line.split(":", 3)) > 1 and fields[1].strip().lower() in {"wifi", "wireless"}
            for line in state.stdout.splitlines()
        )
        radio = _command(["nmcli", "radio", "wifi"], timeout=2.0) if wifi_available else None
        wifi_enabled = (radio.stdout.strip().lower() == "enabled"
                        if radio is not None and radio.returncode == 0 else None)
        return {"available": True, "wifi_available": wifi_available, "wifi_enabled": wifi_enabled,
                "devices": state.stdout.strip() or "No network devices"}

    @staticmethod
    def set_wifi(enabled: bool) -> None:
        if not shutil.which("nmcli"):
            raise ServiceError("NetworkManager is unavailable")
        state = SettingsService.network_state()
        if not state.get("wifi_available"):
            raise ServiceError("Wi-Fi is unavailable because no wireless adapter is present")
        result = _command(["nmcli", "radio", "wifi", "on" if enabled else "off"])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Wi-Fi state could not be changed")

    @staticmethod
    def dnd_state() -> bool | None:
        if not shutil.which("makoctl"):
            return None
        state = _command(["makoctl", "mode"])
        return "dnd" in state.stdout.split() if not state.returncode else None

    @staticmethod
    def set_dnd(enabled: bool) -> None:
        if not shutil.which("makoctl"):
            raise ServiceError("Notification service is unavailable")
        if enabled:
            if SettingsService.dnd_state() is True:
                return
            # Register the style mode, then select it as the active mode.
            # Mako distinguishes adding a mode from selecting its criteria.
            added = _command(["makoctl", "mode", "-a", "dnd"])
            if added.returncode:
                raise ServiceError(added.stderr.strip() or "Notification mode could not be added")
            result = _command(["makoctl", "mode", "-s", "dnd"])
        else:
            result = _command(["makoctl", "mode", "-r", "dnd"])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Notification mode could not be changed")
        actual = SettingsService.dnd_state()
        if actual is None or actual is not enabled:
            raise ServiceError("Notification service did not confirm the requested DND state")

    @staticmethod
    def bluetooth_state() -> dict[str, str | bool]:
        if not shutil.which("bluetoothctl"):
            return {"available": False, "message": "BlueZ tools are not installed"}
        result = _command(["bluetoothctl", "show"])
        if result.returncode or "Powered:" not in result.stdout:
            return {"available": False, "message": "No Bluetooth controller detected"}
        return {"available": True, "powered": "Powered: yes" in result.stdout,
                "message": result.stdout.strip()}

    @staticmethod
    def set_bluetooth(enabled: bool) -> None:
        state = SettingsService.bluetooth_state()
        if not state.get("available"):
            raise ServiceError(str(state.get("message")))
        result = _command(["bluetoothctl", "power", "on" if enabled else "off"])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Bluetooth power could not be changed")

    @staticmethod
    def display_outputs() -> tuple[bool, str]:
        if not shutil.which("wlr-randr"):
            return False, "wlr-randr is unavailable; output modes cannot be changed safely"
        result = _command(["wlr-randr"])
        return (result.returncode == 0, result.stdout.strip() or result.stderr.strip() or "No outputs reported")

    @staticmethod
    def _display_output_block(output: str, report: str) -> str | None:
        """Return one connector's wlr-randr section, excluding other monitors."""
        lines = report.splitlines()
        start = next((index for index, line in enumerate(lines)
                      if line.split() and line.split()[0] == output and not line[:1].isspace()), None)
        if start is None:
            return None
        end = next((index for index in range(start + 1, len(lines))
                    if lines[index].strip() and not lines[index][:1].isspace()), len(lines))
        return "\n".join(lines[start:end])

    @staticmethod
    def set_display_mode(output: str, mode: str) -> None:
        if not output or len(output) > 80 or not all(c.isalnum() or c in "_.-" for c in output):
            raise ServiceError("Display output name is invalid")
        if not mode or len(mode) > 40 or not all(c.isalnum() or c in "x@.-" for c in mode):
            raise ServiceError("Display mode is invalid")
        available, report = SettingsService.display_outputs()
        block = SettingsService._display_output_block(output, report)
        if not available or block is None or not re.search(rf"(?<![\w]){re.escape(mode)}(?:\s|$)", block):
            raise ServiceError("That output or mode was not reported by the display backend")
        result = _command(["wlr-randr", "--output", output, "--mode", mode])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Display mode could not be changed")
        available, report = SettingsService.display_outputs()
        block = SettingsService._display_output_block(output, report) if available else None
        if block is None or not re.search(rf"(?m)^\s*{re.escape(mode)}\s+.*\(current\)", block):
            raise ServiceError("Display backend did not confirm the requested current mode")

    @staticmethod
    def set_display_scale(output: str, scale: float) -> float:
        if not output or len(output) > 80 or not all(c.isalnum() or c in "_.-" for c in output):
            raise ServiceError("Display output name is invalid")
        if scale not in (0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0):
            raise ServiceError("Choose a supported scale value")
        available, report = SettingsService.display_outputs()
        block = SettingsService._display_output_block(output, report)
        if not available or block is None:
            raise ServiceError("That output was not reported by the display backend")
        result = _command(["wlr-randr", "--output", output, "--scale", f"{scale:g}"])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Display scale could not be changed")
        available, report = SettingsService.display_outputs()
        block = SettingsService._display_output_block(output, report) if available else None
        scale_match = re.search(r"(?m)^\s*Scale:\s*([0-9]+(?:\.[0-9]+)?)\s*$", block or "")
        if block is None or scale_match is None or float(scale_match.group(1)) != scale:
            raise ServiceError("Display backend did not confirm the requested scale")
        return scale

    @staticmethod
    def brightness_state() -> dict[str, int | bool | str]:
        if not shutil.which("brightnessctl"):
            return {"available": False, "message": "Brightness control is unavailable (no backlight device)"}
        maximum, current = _command(["brightnessctl", "max"]), _command(["brightnessctl", "get"])
        try:
            max_value, value = int(maximum.stdout.strip()), int(current.stdout.strip())
            if max_value <= 0:
                raise ValueError()
            return {"available": True, "maximum": max_value, "value": value,
                    "percent": round(value * 100 / max_value)}
        except (ValueError, OSError):
            return {"available": False, "message": "No usable backlight device was reported"}

    @staticmethod
    def set_brightness(percent: int) -> int:
        if not 0 <= percent <= 100:
            raise ServiceError("Brightness must be between 0 and 100 percent")
        state = SettingsService.brightness_state()
        if not state.get("available"):
            raise ServiceError(str(state.get("message")))
        result = _command(["brightnessctl", "set", f"{percent}%"])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Brightness could not be changed")
        return percent

    @staticmethod
    def storage_state() -> list[dict[str, str | int]]:
        rows = []
        pseudo = {"proc", "sysfs", "devtmpfs", "tmpfs", "cgroup", "cgroup2", "securityfs",
                  "pstore", "debugfs", "tracefs", "configfs", "fusectl", "mqueue", "autofs",
                  "rpc_pipefs", "devpts", "bpf", "nsfs", "overlay"}
        try:
            mounts = Path("/proc/mounts").read_text().splitlines()
        except OSError:
            return rows
        seen = set()
        for line in mounts:
            fields = line.split()
            if len(fields) < 3:
                continue
            mount = Path(fields[1].replace("\\040", " "))
            if str(mount) in seen or fields[2] in pseudo:
                continue
            seen.add(str(mount))
            try:
                usage = shutil.disk_usage(mount)
            except OSError:
                continue
            rows.append({"device": fields[0], "mount": str(mount), "type": fields[2],
                         "used": usage.used, "total": usage.total})
        return rows

    @staticmethod
    def about_state() -> dict[str, str]:
        result = {"Kernel": platform.release(), "Architecture": platform.machine(),
                  "Session": os.environ.get("XDG_CURRENT_DESKTOP", "Unknown")}
        try:
            for line in Path("/etc/os-release").read_text().splitlines():
                key, _, value = line.partition("=")
                if key in ("PRETTY_NAME", "VERSION_ID"):
                    result["Operating system" if key == "PRETTY_NAME" else "Version"] = value.strip('"')
        except OSError:
            result["Operating system"] = "Unavailable"
        return result

    @staticmethod
    def input_devices() -> str:
        if not shutil.which("swaymsg"):
            return "Sway input settings are unavailable in this session"
        result = _command(["swaymsg", "-r", "-t", "get_inputs"])
        return result.stdout.strip() if not result.returncode else (result.stderr.strip() or "Input state unavailable")

    @staticmethod
    def power_state() -> str:
        root = Path("/sys/class/power_supply")
        try:
            devices = []
            for item in root.iterdir():
                kind = (item / "type").read_text().strip()
                if kind == "Battery":
                    capacity = (item / "capacity").read_text().strip()
                    status = (item / "status").read_text().strip()
                    devices.append(f"{item.name}: {capacity}% ({status})")
            return "\n".join(devices) if devices else "No battery detected; external power state unavailable"
        except OSError:
            return "Power supply information unavailable"


@dataclass(frozen=True)
class PackageInfo:
    name: str
    version: str
    installed: bool
    description: str
    source: str


class PackageService:
    """Unprivileged package discovery and truthful APT transaction previews."""

    @staticmethod
    def repository_indexes_available(lists_dir: Path = Path("/var/lib/apt/lists")) -> bool:
        try:
            return any(path.is_file() and path.stat().st_size > 0
                       for path in lists_dir.glob("*_Packages*"))
        except OSError:
            return False

    @staticmethod
    def _validate_name(name: str) -> str:
        if not name or len(name) > 100 or not all(c.isalnum() or c in "+.-_" for c in name):
            raise ServiceError("Package name is invalid")
        return name

    def installed(self, query: str = "", limit: int = 500) -> list[PackageInfo]:
        result = _command(["dpkg-query", "-W", "-f=${binary:Package}\t${Version}\t${db:Status-Status}\t${binary:Summary}\n"])
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "Installed package list is unavailable")
        needle = query.casefold()
        entries = []
        for line in result.stdout.splitlines():
            fields = line.split("\t", 3)
            if len(fields) < 3 or fields[2] != "installed":
                continue
            if needle and needle not in (fields[0] + " " + (fields[3] if len(fields) > 3 else "")).casefold():
                continue
            entries.append(PackageInfo(fields[0], fields[1], True, fields[3] if len(fields) > 3 else "", "installed"))
            if len(entries) >= limit:
                break
        return entries

    def search(self, query: str, limit: int = 100) -> list[PackageInfo]:
        needle = query.strip()
        if not needle or len(needle) > 100 or any(c in needle for c in "\0\n\r"):
            raise ServiceError("Enter a short package name or search term")
        if not self.repository_indexes_available():
            raise ServiceError("Local APT package indexes are missing. Refresh configured repositories before searching available packages.")
        result = _command(["apt-cache", "search", "--", needle], timeout=12)
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "APT package metadata is unavailable")
        rows: list[PackageInfo] = []
        for line in result.stdout.splitlines()[:limit]:
            name, sep, desc = line.partition(" - ")
            if not sep:
                continue
            version = _command(["apt-cache", "policy", name], timeout=5)
            candidate = next((x.split(":", 1)[1].strip() for x in version.stdout.splitlines()
                              if x.strip().startswith("Candidate:")), "(unavailable)")
            installed_query = _command(["dpkg-query", "-W", "-f=${db:Status-Status}", name])
            installed = installed_query.returncode == 0 and installed_query.stdout.strip() == "installed"
            rows.append(PackageInfo(name, candidate, installed, desc, "configured APT repositories"))
        return rows

    def preview(self, name: str, *, install: bool | None = None,
                action: str | None = None) -> str:
        self._validate_name(name)
        if not shutil.which("apt-get"):
            raise ServiceError("APT is unavailable")
        if action is None:
            if install is None:
                raise ServiceError("Choose an install, remove, or upgrade preview")
            action = "install" if install else "remove"
        if action not in ("install", "remove", "upgrade"):
            raise ServiceError("Unsupported package preview action")
        argv = (["apt-get", "-s", "install", "--only-upgrade", "--", name]
                if action == "upgrade" else ["apt-get", "-s", action, "--", name])
        result = _command(argv, timeout=20)
        if result.returncode:
            raise ServiceError(result.stderr.strip() or "APT could not produce a transaction preview")
        return result.stdout.strip() or "APT returned an empty transaction preview"

    def details(self, name: str) -> dict[str, str]:
        """Return package metadata from dpkg and configured APT indexes."""
        self._validate_name(name)
        policy = _command(["apt-cache", "policy", name], timeout=8)
        if policy.returncode:
            raise ServiceError(policy.stderr.strip() or "APT package policy is unavailable")
        show = _command(["apt-cache", "show", name], timeout=8)
        if show.returncode:
            raise ServiceError(show.stderr.strip() or "APT package details are unavailable")
        installed = _command(["dpkg-query", "-W", "-f=${db:Status-Status}\t${Version}", name])
        depends = _command(["apt-cache", "depends", name], timeout=8)
        fields: dict[str, str] = {}
        for line in show.stdout.splitlines():
            key, separator, value = line.partition(":")
            if separator and key in ("Version", "Description", "Depends", "Recommends", "Section", "Maintainer", "APT-Sources"):
                fields.setdefault(key, value.strip())
        candidate = next((line.split(":", 1)[1].strip() for line in policy.stdout.splitlines()
                          if line.strip().startswith("Candidate:")), "(unavailable)")
        sources = [line.strip() for line in policy.stdout.splitlines()
                   if re.match(r"\s*\d+\s+\S+", line)]
        installed_version = "Not installed"
        if installed.returncode == 0:
            status, _, version = installed.stdout.partition("\t")
            if status.strip() == "installed":
                installed_version = version.strip() or "Installed version unknown"
        dep_text = depends.stdout.strip() if depends.returncode == 0 else "Dependency metadata unavailable"
        return {
            "Package": name,
            "Installed version": installed_version,
            "Available version": candidate,
            "Repository source": fields.get("APT-Sources") or "\n".join(sources) or "No configured source reported",
            "Section": fields.get("Section", "Unavailable"),
            "Maintainer": fields.get("Maintainer", "Unavailable"),
            "Dependencies": (fields.get("Depends") or dep_text or "None reported")[:2400],
            "Recommended packages": fields.get("Recommends", "None reported")[:1200],
            "Description": fields.get("Description", "Unavailable")[:2400],
        }
