#!/usr/bin/env python3
"""Generate the PK-OS constellation wallpaper with only the Python stdlib."""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path


def _chunk(kind: bytes, payload: bytes) -> bytes:
    data = kind + payload
    return struct.pack(">I", len(payload)) + data + struct.pack(">I", zlib.crc32(data) & 0xFFFFFFFF)


def render(width: int = 1600, height: int = 900, light: bool = False) -> bytes:
    rows = bytearray()
    cx, cy = width * 0.63, height * 0.43
    for y in range(height):
        rows.append(0)  # PNG filter: None
        for x in range(width):
            u, v = x / width, y / height
            if light:
                base = [int(225 + 15 * (1 - v)), int(236 + 12 * (1 - v)), int(231 + 15 * (1 - v))]
            else:
                base = [int(12 + 8 * (1 - v)), int(19 + 13 * (1 - v)), int(26 + 14 * (1 - v))]
            dx, dy = (x - cx) / (width * 0.55), (y - cy) / (height * 0.68)
            glow = math.exp(-3.4 * (dx * dx + dy * dy))
            if light:
                base[0] -= int(70 * glow)
                base[1] -= int(33 * glow)
                base[2] -= int(24 * glow)
            else:
                base[0] += int(8 * glow)
                base[1] += int(45 * glow)
                base[2] += int(48 * glow)

            # Three quiet orbital arcs form a recognizable PK constellation.
            xx, yy = (x - cx) / 1.1, y - cy
            radius = math.sqrt(xx * xx + yy * yy)
            angle = math.atan2(yy, xx)
            orbit = min(abs(radius - 300), abs(radius - 322), abs(radius - 344))
            arc = (0.0 < (angle + 0.45) % (2 * math.pi) < 4.45) and orbit < 2.0
            if arc:
                strength = max(0.0, 1.0 - orbit / 2.5)
                tint = ((20, 112, 107) if radius < 330 else (128, 87, 28)) if light else ((47, 173, 168) if radius < 330 else (190, 145, 79))
                base = [int(c * (1 - strength * 0.7) + t * strength * 0.7) for c, t in zip(base, tint)]

            # A small diamond/star at each orbit crossing.
            star_strength = 0.0
            for sx, sy in ((cx - 263, cy + 156), (cx + 296, cy - 41), (cx + 101, cy - 286), (cx - 180, cy - 208)):
                distance = abs(x - sx) + abs(y - sy)
                if distance < 13:
                    star_strength = max(star_strength, 0.75 * (1 - distance / 13))
            if star_strength:
                tint = (8, 104, 99) if light else (112, 215, 207)
                base = [int(c * (1 - star_strength) + t * star_strength) for c, t in zip(base, tint)]

            rows.extend(max(0, min(255, channel)) for channel in base)
    header = struct.pack(">2I", width, height) + b"\x08\x02\x00\x00\x00"
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header) + _chunk(b"IDAT", zlib.compress(bytes(rows), 8)) + _chunk(b"IEND", b"")


def main() -> int:
    target = Path(__file__).resolve().parents[1] / "shell" / "assets" / "pk-wallpaper.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(render())
    target.with_name("pk-wallpaper-light.png").write_bytes(render(light=True))
    print(f"Wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
