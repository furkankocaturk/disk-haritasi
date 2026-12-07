from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path

from disk_map.scanner import Node, flatten_dirs
from disk_map.utils import format_bytes


def export_tree_csv(root: Node, dest: Path, limit: int = 500) -> Path:
    """En büyük klasör/dosyaları CSV olarak yazar."""
    rows: list[tuple[str, str, int, str]] = []

    def visit(n: Node, depth: int = 0) -> None:
        kind = "klasör" if n.is_dir else "dosya"
        rows.append((n.path, kind, n.size, format_bytes(n.size)))
        if n.is_dir:
            for child in sorted(n.children, key=lambda c: c.size, reverse=True):
                visit(child, depth + 1)

    # Düz: önce kök çocukları + tüm klasörler, boyuta göre kes
    items: list[Node] = list(root.children)
    items.extend(flatten_dirs(root))
    # dosyaları da ekle (büyük olanlar)
    files: list[Node] = []

    def collect_files(n: Node) -> None:
        for c in n.children:
            if c.is_dir:
                collect_files(c)
            else:
                files.append(c)

    collect_files(root)
    items.extend(files)

    # path unique, size desc
    seen: set[str] = set()
    unique: list[Node] = []
    for item in sorted(items, key=lambda n: n.size, reverse=True):
        if item.path in seen:
            continue
        seen.add(item.path)
        unique.append(item)
        if len(unique) >= limit:
            break

    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh, delimiter=";")
        writer.writerow(["yol", "tur", "byte", "boyut", "kok", "zaman"])
        stamp = datetime.now().isoformat(timespec="seconds")
        for item in unique:
            writer.writerow(
                [
                    item.path,
                    "klasör" if item.is_dir else "dosya",
                    item.size,
                    format_bytes(item.size),
                    root.path,
                    stamp,
                ]
            )
    return dest
