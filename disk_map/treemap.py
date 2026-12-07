from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from disk_map.scanner import Node

OTHER_PREFIX = "Diğer ("


@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float
    node: Node
    color: str


# Boyuta göre ısı: küçük → soğuk, büyük → sıcak
_HEAT = (
    "#1B4F72",
    "#1A6B7A",
    "#1D7A6C",
    "#2A9D8F",
    "#52B788",
    "#95D5B2",
    "#E9C46A",
    "#F4A261",
    "#E76F51",
    "#D62828",
)

_EXT_COLORS = {
    ".mp4": "#7B2D8E",
    ".mkv": "#7B2D8E",
    ".avi": "#7B2D8E",
    ".mov": "#7B2D8E",
    ".mp3": "#9B2226",
    ".wav": "#9B2226",
    ".flac": "#9B2226",
    ".jpg": "#BB3E03",
    ".jpeg": "#BB3E03",
    ".png": "#BB3E03",
    ".gif": "#BB3E03",
    ".webp": "#BB3E03",
    ".psd": "#BB3E03",
    ".zip": "#CA6702",
    ".rar": "#CA6702",
    ".7z": "#CA6702",
    ".gz": "#CA6702",
    ".pdf": "#AE2012",
    ".doc": "#0A9396",
    ".docx": "#0A9396",
    ".xls": "#0A9396",
    ".xlsx": "#0A9396",
    ".ppt": "#0A9396",
    ".pptx": "#0A9396",
    ".exe": "#6A040F",
    ".msi": "#6A040F",
    ".dll": "#6A040F",
    ".py": "#2A9D8F",
    ".js": "#2A9D8F",
    ".ts": "#2A9D8F",
    ".json": "#2A9D8F",
    ".iso": "#3D405B",
}


def _lerp_color(a: str, b: str, t: float) -> str:
    t = max(0.0, min(1.0, t))

    def parts(hex_color: str) -> tuple[int, int, int]:
        h = hex_color.lstrip("#")
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)

    ar, ag, ab = parts(a)
    br, bg, bb = parts(b)
    r = int(ar + (br - ar) * t)
    g = int(ag + (bg - ag) * t)
    b_ = int(ab + (bb - ab) * t)
    return f"#{r:02X}{g:02X}{b_:02X}"


def color_for_node(node: Node, parent_total: int) -> str:
    if node.name.startswith(OTHER_PREFIX):
        return "#4A5560"

    if not node.is_dir:
        ext = Path(node.name).suffix.lower()
        if ext in _EXT_COLORS:
            return _EXT_COLORS[ext]

    ratio = 0.0 if parent_total <= 0 else node.size / parent_total
    # Log-benzeri yayılım: orta-büyük öğeleri daha iyi ayır
    t = min(1.0, (ratio ** 0.45) * 1.15)
    idx = t * (len(_HEAT) - 1)
    lo = int(idx)
    hi = min(lo + 1, len(_HEAT) - 1)
    return _lerp_color(_HEAT[lo], _HEAT[hi], idx - lo)


def _worst(row: list[float], w: float) -> float:
    if not row or w <= 0:
        return float("inf")
    s = sum(row)
    if s <= 0:
        return float("inf")
    max_r = max(row)
    min_r = min(row)
    return max((w * w * max_r) / (s * s), (s * s) / (w * w * min_r))


def _layout_row(
    sizes: list[float],
    nodes: list[Node],
    x: float,
    y: float,
    w: float,
    h: float,
    horizontal: bool,
) -> list[tuple[float, float, float, float, Node]]:
    total = sum(sizes) or 1.0
    rects: list[tuple[float, float, float, float, Node]] = []
    offset = 0.0

    if horizontal:
        for size, node in zip(sizes, nodes):
            rh = h * (size / total)
            rects.append((x, y + offset, w, rh, node))
            offset += rh
    else:
        for size, node in zip(sizes, nodes):
            rw = w * (size / total)
            rects.append((x + offset, y, rw, h, node))
            offset += rw
    return rects


def squarify(
    nodes: list[Node],
    x: float,
    y: float,
    width: float,
    height: float,
    parent_total: int | None = None,
) -> list[Rect]:
    """Squarified treemap — Bruls / Huizing / van Wijk yaklaşımı."""
    items = [n for n in nodes if n.size > 0]
    if not items or width <= 0 or height <= 0:
        return []

    items = sorted(items, key=lambda n: n.size, reverse=True)
    total = sum(n.size for n in items) or 1
    parent = parent_total if parent_total is not None else total
    sizes = [n.size * width * height / total for n in items]

    result: list[Rect] = []

    def emit(
        row_sizes: list[float],
        row_nodes: list[Node],
        rx: float,
        ry: float,
        rw: float,
        rh: float,
        horizontal: bool,
    ) -> None:
        for rect in _layout_row(row_sizes, row_nodes, rx, ry, rw, rh, horizontal):
            sx, sy, sw, sh, node = rect
            if sw < 1 or sh < 1:
                continue
            result.append(
                Rect(
                    x=sx,
                    y=sy,
                    w=sw,
                    h=sh,
                    node=node,
                    color=color_for_node(node, parent),
                )
            )

    def step(
        remaining_sizes: list[float],
        remaining_nodes: list[Node],
        rx: float,
        ry: float,
        rw: float,
        rh: float,
    ) -> None:
        if not remaining_sizes:
            return
        if len(remaining_sizes) == 1:
            emit(remaining_sizes, remaining_nodes, rx, ry, rw, rh, rh >= rw)
            return

        horizontal = rw >= rh
        side = rh if horizontal else rw
        if side <= 0:
            return

        row_sizes: list[float] = []
        row_nodes: list[Node] = []
        i = 0

        while i < len(remaining_sizes):
            candidate = remaining_sizes[i]
            if not row_sizes:
                row_sizes.append(candidate)
                row_nodes.append(remaining_nodes[i])
                i += 1
                continue

            if _worst(row_sizes + [candidate], side) <= _worst(row_sizes, side):
                row_sizes.append(candidate)
                row_nodes.append(remaining_nodes[i])
                i += 1
            else:
                break

        row_area = sum(row_sizes)

        if horizontal:
            row_w = row_area / (rh or 1.0)
            emit(row_sizes, row_nodes, rx, ry, row_w, rh, True)
            step(remaining_sizes[i:], remaining_nodes[i:], rx + row_w, ry, rw - row_w, rh)
        else:
            row_h = row_area / (rw or 1.0)
            emit(row_sizes, row_nodes, rx, ry, rw, row_h, False)
            step(remaining_sizes[i:], remaining_nodes[i:], rx, ry + row_h, rw, rh - row_h)

    step(sizes, items, x, y, width, height)
    return result


def children_for_map(node: Node, max_tiles: int = 40) -> list[Node]:
    """Treemap için çocukları hazırlar; küçükleri 'Diğer' altında toplar."""
    kids = [c for c in node.children if c.size > 0]
    kids.sort(key=lambda n: n.size, reverse=True)

    if len(kids) <= max_tiles:
        return kids

    head = kids[: max_tiles - 1]
    tail = kids[max_tiles - 1 :]
    other_size = sum(c.size for c in tail)
    other = Node(
        name=f"{OTHER_PREFIX}{len(tail)} öğe)",
        path=node.path,
        size=other_size,
        is_dir=False,
        children=[],
    )
    return head + [other]


def is_other_bucket(node: Node) -> bool:
    return node.name.startswith(OTHER_PREFIX)
