from __future__ import annotations

import tkinter as tk
from typing import Callable

import customtkinter as ctk

from disk_map.scanner import Node
from disk_map.storage_stats import (
    FREE_COLOR,
    FREE_KEY,
    CategoryStat,
    build_storage_breakdown,
)
from disk_map.utils import format_bytes


def _shade(hex_color: str, factor: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    r = max(0, min(255, int(r * factor)))
    g = max(0, min(255, int(g * factor)))
    b = max(0, min(255, int(b * factor)))
    return f"#{r:02X}{g:02X}{b:02X}"


class CylinderCanvas(tk.Canvas):
    """3D hissi veren yığılmış silindir."""

    def __init__(self, master: tk.Misc, colors: dict[str, str], **kwargs) -> None:
        super().__init__(master, highlightthickness=0, bd=0, **kwargs)
        self._colors = colors
        self._segments: list[CategoryStat] = []
        self._free = 0
        self._total = 1
        self._selected: str | None = None
        self._on_select: Callable[[str | None], None] | None = None
        self._hit_zones: list[tuple[float, float, str]] = []  # y0, y1, key
        self.configure(background=colors["panel"])
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<Button-1>", self._on_click)

    def set_colors(self, colors: dict[str, str]) -> None:
        self._colors = colors
        self.configure(background=colors["panel"])
        self.redraw()

    def set_data(
        self,
        segments: list[CategoryStat],
        free: int,
        total: int,
        selected: str | None = None,
        on_select: Callable[[str | None], None] | None = None,
    ) -> None:
        self._segments = segments
        self._free = max(0, free)
        self._total = max(total, 1)
        self._selected = selected
        self._on_select = on_select
        self.redraw()

    def _on_click(self, event: tk.Event) -> None:
        if not self._on_select:
            return
        for y0, y1, key in self._hit_zones:
            if y0 <= event.y <= y1:
                self._on_select(key if key != self._selected else None)
                return

    def redraw(self) -> None:
        self.delete("all")
        self._hit_zones.clear()
        w = max(self.winfo_width(), 10)
        h = max(self.winfo_height(), 10)
        c = self._colors

        if self._total <= 0:
            self.create_text(w / 2, h / 2, text="Veri yok", fill=c["muted"], font=("Segoe UI", 13))
            return

        # Silindir geometrisi
        cx = w * 0.48
        body_w = min(w * 0.55, 220)
        rx = body_w / 2
        ry = max(18.0, rx * 0.22)
        top = 36.0
        bottom = h - 28.0
        body_h = max(40.0, bottom - top)

        # Gölge
        self.create_oval(
            cx - rx * 1.05,
            bottom - ry * 0.3,
            cx + rx * 1.05,
            bottom + ry * 1.4,
            fill=_shade(c["panel"], 0.7),
            outline="",
        )

        # Segmentler: alttan üste (büyükten küçüğe değil, disk sırası: used bottom, free top)
        # Kullanılan kısım altta — kategorileri boyuta göre alttan yukarı yığ
        used = max(0, self._total - self._free)
        parts: list[tuple[str, str, int]] = []
        # Alttan üste çizim için reverse: önce free (üst), sonra kategoriler (alt)
        # Canvas'ta yukarıdan aşağı çiziyoruz: önce free (üstte), sonra kategoriler büyükten küçüğe
        if self._free > 0:
            parts.append((FREE_KEY, FREE_COLOR, self._free))
        # Kategorileri küçükten büyüğe üstte kalsın diye reverse size order for top-of-used
        # Telefon: büyük sarı altta. Yani used kısmında büyük kategoriler altta.
        ordered = sorted(self._segments, key=lambda s: s.size)  # küçük üstte, büyük altta
        for seg in ordered:
            parts.append((seg.key, seg.color, seg.size))

        # Yukarıdan aşağı: free önce, sonra küçük kategoriler, en altta büyük
        # ordered small-first after free means small near free (top of used), large at bottom. Good.

        y = top
        for key, color, size in parts:
            frac = size / self._total
            seg_h = body_h * frac
            if seg_h < 1.5 and size > 0:
                seg_h = 1.5
            y0, y1 = y, y + seg_h
            self._hit_zones.append((y0, y1, key))
            selected = key == self._selected
            self._draw_segment(cx, rx, ry, y0, y1, color, selected=selected)
            # Yeterince yüksek dilimlerde yüzde
            if seg_h >= 28:
                self.create_text(
                    cx,
                    (y0 + y1) / 2,
                    text=f"%{100.0 * size / self._total:.0f}",
                    fill="#FFFFFF",
                    font=("Segoe UI Semibold", 10),
                )
            y = y1

        # Üst kapak elipsi — en üst segment rengi
        top_color = parts[0][1] if parts else FREE_COLOR
        self.create_oval(
            cx - rx,
            top - ry,
            cx + rx,
            top + ry,
            fill=_shade(top_color, 1.18),
            outline=_shade(c["ink"], 0.35),
            width=1,
        )
        # Parlama
        self.create_arc(
            cx - rx * 0.85,
            top - ry * 0.7,
            cx - rx * 0.1,
            top + ry * 0.5,
            start=40,
            extent=100,
            style="arc",
            outline="#FFFFFF",
            width=2,
        )

        # Alt elips kenarı
        self.create_oval(
            cx - rx,
            bottom - ry,
            cx + rx,
            bottom + ry,
            outline=_shade(c["ink"], 0.25),
            width=1,
        )

        pct = 100.0 * used / self._total if self._total else 0
        self.create_text(
            cx,
            14,
            text=f"%{pct:.0f} dolu",
            fill=c["muted"],
            font=("Segoe UI", 11),
        )

    def _draw_segment(
        self,
        cx: float,
        rx: float,
        ry: float,
        y0: float,
        y1: float,
        color: str,
        selected: bool = False,
    ) -> None:
        dark = _shade(color, 0.72)
        mid = color
        light = _shade(color, 1.12)
        outline = "#FFFFFF" if selected else _shade(color, 0.5)

        # Gövde — sol/orta/sağ gradiyan şeritleri
        bands = 14
        for i in range(bands):
            t0 = i / bands
            t1 = (i + 1) / bands
            # Silindir kenarlarında daha koyu
            edge = abs(0.5 - (t0 + t1) / 2) * 2
            fill = _shade(mid, 1.05 - edge * 0.35)
            x0 = cx - rx + 2 * rx * t0
            x1 = cx - rx + 2 * rx * t1
            self.create_rectangle(x0, y0, x1, y1, fill=fill, outline=fill)

        # Üst elips (segment sınırı)
        self.create_oval(
            cx - rx,
            y0 - ry,
            cx + rx,
            y0 + ry,
            fill=light,
            outline=outline,
            width=2 if selected else 1,
        )
        # Alt elips
        self.create_oval(
            cx - rx,
            y1 - ry,
            cx + rx,
            y1 + ry,
            fill=dark,
            outline=_shade(color, 0.45),
            width=1,
        )
        # Yan kontur
        self.create_line(cx - rx, y0, cx - rx, y1, fill=dark, width=2)
        self.create_line(cx + rx, y0, cx + rx, y1, fill=_shade(color, 0.85), width=2)


class StoragePanel(ctk.CTkFrame):
    """Telefon tarzı depolama görünümü: silindir + kategori listesi."""

    def __init__(
        self,
        master: tk.Misc,
        colors: dict[str, str],
        on_category: Callable[[str | None], None] | None = None,
        on_clean: Callable[[], None] | None = None,
        on_open_map: Callable[[str], None] | None = None,
        **kwargs,
    ) -> None:
        super().__init__(master, fg_color=colors["panel"], corner_radius=12, **kwargs)
        self._colors = colors
        self._on_category = on_category
        self._on_clean = on_clean
        self._on_open_map = on_open_map
        self._scan_root: Node | None = None
        self._selected: str | None = None
        self._categories: list[CategoryStat] = []
        self._row_buttons: list[ctk.CTkButton] = []
        self._cyl_total = 1

        self.title = ctk.CTkLabel(
            self,
            text="Depolama alanı",
            font=ctk.CTkFont(family="Segoe UI Semibold", size=26),
            text_color=colors["ink"],
            anchor="w",
        )
        self.title.pack(fill="x", padx=28, pady=(22, 4))

        self.summary = ctk.CTkLabel(
            self,
            text="Tarama sonrası burada görünür",
            font=ctk.CTkFont(size=14),
            text_color=colors["muted"],
            anchor="w",
        )
        self.summary.pack(fill="x", padx=28, pady=(0, 6))

        self.hint = ctk.CTkLabel(
            self,
            text="Kategoriye çift tıkla → haritada filtrele",
            font=ctk.CTkFont(size=11),
            text_color=colors["muted"],
            anchor="w",
        )
        self.hint.pack(fill="x", padx=28, pady=(0, 6))

        # İnce kullanım çubuğu (kategori renkleri yatay)
        self.bar_host = tk.Frame(self, bg=colors["panel"], height=10, highlightthickness=0)
        self.bar_host.pack(fill="x", padx=28, pady=(0, 10))
        self.bar_host.pack_propagate(False)
        self.bar_canvas = tk.Canvas(
            self.bar_host,
            height=10,
            bg=colors["line"],
            highlightthickness=0,
            bd=0,
        )
        self.bar_canvas.pack(fill="both", expand=True)

        mid = ctk.CTkFrame(self, fg_color="transparent")
        mid.pack(fill="both", expand=True, padx=16, pady=(0, 8))

        # tk.Canvas'ı düz tk.Frame içinde tut — CTkFrame.configure ile çakışmasın
        self.cyl_host = tk.Frame(mid, bg=colors["panel"], highlightthickness=0)
        self.cyl_host.pack(side="left", fill="both", expand=True, padx=(8, 4), pady=4)
        self.cyl = CylinderCanvas(self.cyl_host, colors=colors, width=280)
        self.cyl.pack(fill="both", expand=True)

        right = ctk.CTkFrame(mid, fg_color="transparent", width=320)
        right.pack(side="right", fill="both", expand=True, padx=(4, 8), pady=4)
        right.pack_propagate(False)

        self.list_frame = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self.list_frame.pack(fill="both", expand=True)

        self.clean_btn = ctk.CTkButton(
            self,
            text="Yer aç — önerileri gör",
            height=44,
            corner_radius=22,
            font=ctk.CTkFont(size=15, weight="bold"),
            command=self._clean,
        )
        self.clean_btn.pack(fill="x", padx=40, pady=(4, 22))

    def set_colors(self, colors: dict[str, str]) -> None:
        self._colors = colors
        try:
            self.configure(fg_color=colors["panel"])
        except TypeError:
            pass
        self.cyl_host.configure(bg=colors["panel"])
        self.bar_host.configure(bg=colors["panel"])
        self.bar_canvas.configure(bg=colors["line"])
        self.title.configure(text_color=colors["ink"])
        self.summary.configure(text_color=colors["muted"])
        self.hint.configure(text_color=colors["muted"])
        self.cyl.set_colors(colors)
        self.clean_btn.configure(
            fg_color=colors["accent"],
            hover_color=colors["accent_hover"],
            text_color="#FFFFFF",
        )
        if self._scan_root is not None:
            self.set_root(self._scan_root, selected=self._selected)

    def set_root(self, root: Node | None, selected: str | None = None) -> None:
        self._scan_root = root
        self._selected = selected
        c = self._colors

        if root is None:
            self.summary.configure(text="Bir klasör seçip Tara’ya bas")
            self.cyl.set_data([], 0, 1)
            self._cyl_total = 1
            self._draw_bar([], 1, 0)
            self._render_rows([])
            self.clean_btn.configure(text="Yer aç — önerileri gör")
            return

        categories, cyl_total, used, free, full_disk = build_storage_breakdown(root)
        self._categories = categories
        self._cyl_total = max(cyl_total, 1)

        def tr(n: int) -> str:
            return format_bytes(n).replace(".", ",")

        if full_disk:
            self.summary.configure(
                text=f"{tr(used)}/{tr(cyl_total)} kullanılan  |  {tr(free)} kullanılabilir"
            )
        else:
            from disk_map.utils import drive_usage

            usage = drive_usage(root.path)
            if usage:
                d_total, d_used, d_free = usage
                self.summary.configure(
                    text=(
                        f"Taranan: {tr(used)}  ·  "
                        f"Disk: {tr(d_used)}/{tr(d_total)}  |  {tr(d_free)} boş"
                    )
                )
            else:
                self.summary.configure(text=f"Taranan: {tr(used)}")

        suggestable = sum(s.size for s in categories if s.key in {"other", "archive", "executable"})
        clean_hint = max(suggestable // 20, 0)
        if clean_hint > 0:
            self.clean_btn.configure(text=f"{format_bytes(clean_hint)} yer aç — önerileri gör")
        else:
            self.clean_btn.configure(text="Yer aç — önerileri gör")

        bar_free = free if full_disk else 0
        self._draw_bar(categories, self._cyl_total, bar_free)

        self.cyl.set_data(
            categories,
            free=bar_free,
            total=self._cyl_total,
            selected=selected,
            on_select=self._select,
        )
        self._render_rows(categories)
        self.clean_btn.configure(
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            text_color="#FFFFFF",
        )

    def _draw_bar(self, categories: list[CategoryStat], total: int, free: int) -> None:
        self.bar_canvas.delete("all")
        self.bar_canvas.update_idletasks()
        w = max(self.bar_canvas.winfo_width(), 40)
        h = 10
        if total <= 0:
            return
        x = 0.0
        # Kullanılan kategoriler (büyükten küçüğe soldan)
        for seg in sorted(categories, key=lambda s: s.size, reverse=True):
            sw = w * (seg.size / total)
            if sw < 1 and seg.size > 0:
                sw = 1
            self.bar_canvas.create_rectangle(x, 0, x + sw, h, fill=seg.color, outline="")
            x += sw
        if free > 0:
            self.bar_canvas.create_rectangle(x, 0, w, h, fill=FREE_COLOR, outline="")

    def _select(self, key: str | None) -> None:
        self._selected = key
        if self._scan_root is not None:
            self.set_root(self._scan_root, selected=key)
        if self._on_category:
            self._on_category(key)

    def _open_map(self, key: str) -> None:
        if self._on_open_map and key not in (FREE_KEY, "unscanned"):
            self._on_open_map(key)

    def _clean(self) -> None:
        if self._on_clean:
            self._on_clean()

    def _render_rows(self, categories: list[CategoryStat]) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        self._row_buttons.clear()
        c = self._colors
        total = max(self._cyl_total, 1)

        if not categories:
            ctk.CTkLabel(
                self.list_frame,
                text="Kategori yok",
                text_color=c["muted"],
            ).pack(anchor="w", padx=8, pady=12)
            return

        for seg in categories:
            selected = seg.key == self._selected
            pct = 100.0 * seg.size / total
            row = ctk.CTkFrame(
                self.list_frame,
                fg_color=c["row"] if not selected else _shade(c["accent"], 0.35),
                corner_radius=10,
                height=58,
            )
            row.pack(fill="x", pady=4, padx=2)
            row.pack_propagate(False)

            dot = ctk.CTkLabel(row, text="●", text_color=seg.color, font=ctk.CTkFont(size=16), width=24)
            dot.pack(side="left", padx=(12, 4))

            text_col = ctk.CTkFrame(row, fg_color="transparent")
            text_col.pack(side="left", fill="both", expand=True, pady=4)
            ctk.CTkLabel(
                text_col,
                text=seg.label,
                font=ctk.CTkFont(size=14),
                text_color=c["ink"],
                anchor="w",
            ).pack(fill="x")
            count_bit = f" · {seg.count:,} dosya".replace(",", ".") if seg.count else ""
            ctk.CTkLabel(
                text_col,
                text=f"{format_bytes(seg.size).replace('.', ',')}  (%{pct:.1f}){count_bit}",
                font=ctk.CTkFont(size=12),
                text_color=c["muted"],
                anchor="w",
            ).pack(fill="x")

            ctk.CTkLabel(
                row,
                text=f"%{pct:.0f}",
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=c["ink"],
                width=44,
            ).pack(side="right", padx=(0, 4))

            btn = ctk.CTkButton(
                row,
                text="›",
                width=36,
                height=36,
                fg_color="transparent",
                hover_color=c["chip_hover"],
                text_color=c["muted"],
                font=ctk.CTkFont(size=22),
                command=lambda k=seg.key: self._select(k if k != self._selected else None),
            )
            btn.pack(side="right", padx=(0, 6))

            def bind_row(widget: tk.Misc, key: str) -> None:
                widget.bind("<Button-1>", lambda _e, k=key: self._select(k if k != self._selected else None))
                widget.bind("<Double-Button-1>", lambda _e, k=key: self._open_map(k))

            bind_row(row, seg.key)
            for child in row.winfo_children():
                bind_row(child, seg.key)
