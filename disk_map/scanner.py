from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable


ProgressCallback = Callable[[str, int, int, int], None]  # path, files, dirs, skipped

SKIP_DIR_NAMES = {
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    ".next",
    ".nuxt",
    ".cache",
    ".gradle",
    ".npm",
    ".yarn",
    "bower_components",
    "$RECYCLE.BIN",
    "System Volume Information",
}


@dataclass
class Node:
    name: str
    path: str
    size: int = 0
    is_dir: bool = True
    children: list[Node] = field(default_factory=list)
    skipped: bool = False  # ağır klasör atlandı

    def child_dirs(self) -> list[Node]:
        return [c for c in self.children if c.is_dir]

    def sorted_children(self, limit: int | None = None) -> list[Node]:
        items = sorted(self.children, key=lambda n: n.size, reverse=True)
        if limit is None:
            return items
        return items[:limit]


class ScanCancelled(Exception):
    pass


class DiskScanner:
    """Klasör ağacını tarar; junction/symlink döngülerinden kaçınır."""

    def __init__(self) -> None:
        self._cancel = threading.Event()
        self._seen_dirs: set[str] = set()

    def cancel(self) -> None:
        self._cancel.set()

    def reset(self) -> None:
        self._cancel.clear()
        self._seen_dirs.clear()

    def scan(
        self,
        root: str | Path,
        on_progress: ProgressCallback | None = None,
        skip_heavy: bool = False,
        skip_names: Iterable[str] | None = None,
    ) -> Node:
        if self._cancel.is_set():
            raise ScanCancelled()
        self._seen_dirs.clear()
        root_path = Path(root).expanduser().resolve()
        if not root_path.exists():
            raise FileNotFoundError(f"Yol bulunamadı: {root_path}")
        if not root_path.is_dir():
            raise NotADirectoryError(f"Klasör değil: {root_path}")

        skip_set = {n.lower() for n in (skip_names or SKIP_DIR_NAMES)}
        files_seen = 0
        dirs_seen = 0
        skipped = 0

        def report(current: str) -> None:
            nonlocal files_seen, dirs_seen, skipped
            if on_progress and (files_seen + dirs_seen) % 40 == 0:
                on_progress(current, files_seen, dirs_seen, skipped)

        def walk(path: Path) -> Node:
            nonlocal files_seen, dirs_seen, skipped
            if self._cancel.is_set():
                raise ScanCancelled()

            try:
                real = os.path.realpath(path)
            except OSError:
                real = str(path)

            node = Node(name=path.name or str(path), path=str(path), is_dir=True)

            if real in self._seen_dirs:
                return node
            self._seen_dirs.add(real)

            try:
                with os.scandir(path) as entries:
                    entry_list = list(entries)
            except (PermissionError, FileNotFoundError, OSError):
                return node

            dirs_seen += 1
            report(str(path))
            total = 0

            for entry in entry_list:
                if self._cancel.is_set():
                    raise ScanCancelled()

                try:
                    is_symlink = entry.is_symlink()
                except OSError:
                    continue

                if is_symlink:
                    continue

                try:
                    if entry.is_dir(follow_symlinks=False):
                        if skip_heavy and entry.name.lower() in skip_set:
                            skipped += 1
                            # Hızlı yaklaşık boyut: sadece bu klasörün doğrudan dosyaları
                            approx = _shallow_size(entry.path)
                            child = Node(
                                name=entry.name,
                                path=entry.path,
                                size=approx,
                                is_dir=True,
                                skipped=True,
                            )
                            node.children.append(child)
                            total += approx
                            continue

                        child = walk(Path(entry.path))
                        node.children.append(child)
                        total += child.size
                    elif entry.is_file(follow_symlinks=False):
                        try:
                            size = entry.stat(follow_symlinks=False).st_size
                        except OSError:
                            size = 0
                        files_seen += 1
                        child = Node(
                            name=entry.name,
                            path=entry.path,
                            size=size,
                            is_dir=False,
                        )
                        node.children.append(child)
                        total += size
                except OSError:
                    continue

            node.size = total
            return node

        root_node = walk(root_path)
        root_node.name = str(root_path)
        if on_progress:
            on_progress(str(root_path), files_seen, dirs_seen, skipped)
        return root_node


def _shallow_size(path: str) -> int:
    """Atlanan klasör için kaba alt sınır: yalnızca bir seviye dosya boyutları."""
    total = 0
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_file(follow_symlinks=False):
                        total += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def flatten_dirs(node: Node) -> list[Node]:
    """Kök hariç tüm alt klasörleri düz liste olarak döndürür."""
    result: list[Node] = []

    def visit(n: Node) -> None:
        for child in n.children:
            if child.is_dir:
                result.append(child)
                if not child.skipped:
                    visit(child)

    visit(node)
    return result


def remove_node(root: Node, target_path: str) -> int:
    """Ağaçtan düğümü siler; serbest kalan boyutu döndürür."""
    freed = 0

    def walk(n: Node) -> bool:
        nonlocal freed
        kept: list[Node] = []
        for child in n.children:
            if child.path == target_path:
                freed += child.size
                continue
            if child.is_dir and not child.skipped:
                walk(child)
            kept.append(child)
        n.children = kept
        n.size = sum(c.size for c in n.children)
        return True

    if root.path == target_path:
        return root.size
    walk(root)
    return freed
