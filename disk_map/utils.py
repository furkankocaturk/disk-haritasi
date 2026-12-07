from __future__ import annotations

import shutil
from pathlib import Path

from disk_map.scanner import Node


def format_bytes(num: int | float) -> str:
    """İnsan okunabilir dosya boyutu."""
    value = float(max(0, num))
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} {unit}"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{value:.1f} PB"


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def count_tree(node: Node) -> tuple[int, int]:
    """(klasör, dosya) sayısı — kök klasör dahil değil, çocuklardan."""
    dirs = 0
    files = 0
    for child in node.children:
        if child.is_dir:
            dirs += 1
            d, f = count_tree(child)
            dirs += d
            files += f
        else:
            files += 1
    return dirs, files


def short_path(path: str, max_len: int = 72) -> str:
    if len(path) <= max_len:
        return path
    return "…" + path[-(max_len - 1) :]


def drive_usage(path: str | Path) -> tuple[int, int, int] | None:
    """(total, used, free) byte — bilgi yoksa None."""
    try:
        usage = shutil.disk_usage(path)
        return usage.total, usage.used, usage.free
    except OSError:
        return None


def format_drive_line(path: str | Path) -> str:
    info = drive_usage(path)
    if info is None:
        return ""
    total, used, free = info
    pct = 100.0 * used / total if total else 0
    return f"Disk: {format_bytes(used)} / {format_bytes(total)} ({pct:.0f}%) · Boş {format_bytes(free)}"
