from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from disk_map.filters import TYPE_EXTENSIONS
from disk_map.scanner import Node
from disk_map.utils import drive_usage


@dataclass
class CategoryStat:
    key: str
    label: str
    color: str
    size: int
    count: int = 0


# Telefon depolama ekranına yakın palet
CATEGORY_META: list[tuple[str, str, str]] = [
    ("executable", "Uygulamalar", "#F4C430"),
    ("image", "Görüntüler", "#F4A261"),
    ("audio", "Ses", "#E63946"),
    ("video", "Video", "#9B5DE5"),
    ("archive", "Sıkıştırılmış", "#4CC9F0"),
    ("document", "Belgeler", "#2A9D8F"),
    ("code", "Kod", "#457B9D"),
    ("other", "Diğer dosyalar", "#6C757D"),
]

FREE_COLOR = "#3A4550"
UNSCANNED_COLOR = "#5C6770"
UNSCANNED_KEY = "unscanned"
FREE_KEY = "free"


def _ext_to_category() -> dict[str, str]:
    mapping: dict[str, str] = {}
    for key, exts in TYPE_EXTENSIONS.items():
        for ext in exts:
            mapping[ext] = key
    return mapping


_EXT_MAP = _ext_to_category()


def classify_file(name: str) -> str:
    ext = Path(name).suffix.lower()
    # .tar.gz gibi çift uzantı
    lower = name.lower()
    if lower.endswith(".tar.gz") or lower.endswith(".tar.bz2") or lower.endswith(".tar.xz"):
        return "archive"
    return _EXT_MAP.get(ext, "other")


def collect_category_stats(root: Node) -> tuple[dict[str, int], dict[str, int]]:
    sizes = {key: 0 for key, _, _ in CATEGORY_META}
    counts = {key: 0 for key, _, _ in CATEGORY_META}

    def visit(n: Node) -> None:
        if n.is_dir:
            if getattr(n, "skipped", False):
                sizes["other"] += n.size
                counts["other"] += 1
                return
            for child in n.children:
                visit(child)
        else:
            key = classify_file(n.name)
            sizes[key] = sizes.get(key, 0) + n.size
            counts[key] = counts.get(key, 0) + 1

    visit(root)
    return sizes, counts


def _is_volume_root(path: str) -> bool:
    p = Path(path).resolve()
    try:
        return p == Path(p.anchor)
    except (OSError, ValueError):
        return False


def build_storage_breakdown(root: Node) -> tuple[list[CategoryStat], int, int, int, bool]:
    """
    Döndürür: kategoriler, cylinder_total, used_display, free_display, is_full_disk.
    """
    raw, counts = collect_category_stats(root)
    scanned = sum(raw.values()) or root.size

    usage = drive_usage(root.path)
    full_disk = _is_volume_root(root.path)

    categories: list[CategoryStat] = []
    for key, label, color in CATEGORY_META:
        size = raw.get(key, 0)
        if size > 0:
            categories.append(
                CategoryStat(
                    key=key,
                    label=label,
                    color=color,
                    size=size,
                    count=counts.get(key, 0),
                )
            )

    if usage is not None and full_disk:
        disk_total, disk_used, disk_free = usage
        unscanned = max(0, disk_used - scanned)
        if unscanned > 0:
            categories.append(
                CategoryStat(
                    key=UNSCANNED_KEY,
                    label="Sistem / taranmayan",
                    color=UNSCANNED_COLOR,
                    size=unscanned,
                    count=0,
                )
            )
        categories.sort(key=lambda c: c.size, reverse=True)
        return categories, disk_total, disk_used, disk_free, True

    categories.sort(key=lambda c: c.size, reverse=True)
    if usage is not None:
        return categories, scanned, scanned, 0, False
    return categories, scanned, scanned, 0, False


def largest_files_for_category(root: Node, category_key: str, limit: int = 30) -> list[Node]:
    found: list[Node] = []

    def visit(n: Node) -> None:
        if n.is_dir:
            if getattr(n, "skipped", False):
                return
            for child in n.children:
                visit(child)
        else:
            if classify_file(n.name) == category_key:
                found.append(n)

    if category_key in (UNSCANNED_KEY, FREE_KEY):
        return []

    visit(root)
    found.sort(key=lambda n: n.size, reverse=True)
    return found[:limit]
