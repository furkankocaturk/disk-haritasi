from __future__ import annotations

import os
import string
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk

from disk_map.export import export_tree_csv
from disk_map.filters import (
    TYPE_CHIPS,
    FilterQuery,
    filter_children,
    filter_summary,
    matching_size,
    parse_filter,
)
from disk_map.recycle import send_to_recycle_bin
from disk_map.scanner import DiskScanner, Node, ScanCancelled, flatten_dirs, remove_node
from disk_map.settings import as_theme, load_settings, push_recent, save_settings
from disk_map.shortcut import create_desktop_shortcut
from disk_map.storage_panel import StoragePanel
from disk_map.storage_stats import largest_files_for_category
from disk_map.suggestions import find_suggestions
from disk_map.theme import ThemeName, get_theme
from disk_map.treemap import Rect, children_for_map, is_other_bucket, squarify
from disk_map.utils import count_tree, format_bytes, format_drive_line, short_path


class TreemapCanvas(tk.Canvas):
    def __init__(
        self,
        master: tk.Misc,
        on_click: Callable[[Node], None],
        on_go_up: Callable[[], None],
        on_delete: Callable[[Node], None] | None,
        colors: dict[str, str],
        **kwargs,
    ) -> None:
        super().__init__(
            master,
            background=colors["bg"],
            highlightthickness=0,
            bd=0,
            **kwargs,
        )
        self._on_click = on_click
        self._on_go_up = on_go_up
        self._on_delete = on_delete
        self._colors = colors
        self._query = FilterQuery()
        self._rects: list[Rect] = []
        self._item_to_rect: dict[int, Rect] = {}
        self._hover_id: int | None = None
        self._last_hover: Rect | None = None
        self._node: Node | None = None
        self._view_total = 0

        self.bind("<Configure>", self._on_configure)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_left_click)
        self.bind("<Double-Button-1>", self._on_double_click)
        self.bind("<Button-3>", self._on_right_click)

    def set_colors(self, colors: dict[str, str]) -> None:
        self._colors = colors
        self.configure(background=colors["bg"])
        self.redraw()

    def set_filter(self, text: str) -> None:
        self._query = parse_filter(text)
        self.redraw()

    def set_node(self, node: Node | None) -> None:
        self._node = node
        self.redraw()

    def view_total(self) -> int:
        return self._view_total

    def redraw(self) -> None:
        self.delete("all")
        self._rects.clear()
        self._item_to_rect.clear()
        self._hover_id = None
        self._view_total = 0

        width = max(self.winfo_width(), 10)
        height = max(self.winfo_height(), 10)
        c = self._colors

        if self._node is None:
            self.create_text(
                width / 2,
                height / 2,
                text="Bir klasör seçip Tara’ya bas",
                fill=c["muted"],
                font=("Segoe UI", 14),
            )
            return

        if self._query.active:
            kids = filter_children(self._node, self._query)
            # Küçükleri birleştir
            if len(kids) > 40:
                head = kids[:39]
                tail = kids[39:]
                other = Node(
                    name=f"Diğer ({len(tail)} öğe)",
                    path=self._node.path,
                    size=sum(k.size for k in tail),
                    is_dir=False,
                )
                kids = head + [other]
        else:
            kids = children_for_map(self._node)

        if not kids:
            msg = "Filtreye uyan öğe yok" if self._query.active else "Bu klasör boş veya erişilemiyor"
            self.create_text(
                width / 2,
                height / 2,
                text=msg,
                fill=c["muted"],
                font=("Segoe UI", 14),
            )
            return

        self._view_total = sum(k.size for k in kids) or 1
        pad = 3
        self._rects = squarify(
            kids,
            pad,
            pad,
            width - pad * 2,
            height - pad * 2,
            parent_total=self._view_total,
        )
        total = self._view_total

        for rect in self._rects:
            item = self.create_rectangle(
                rect.x,
                rect.y,
                rect.x + rect.w,
                rect.y + rect.h,
                fill=rect.color,
                outline=c["tile_stroke"],
                width=1,
                tags=("tile",),
            )
            self._item_to_rect[item] = rect

            if rect.w >= 68 and rect.h >= 34:
                pct = 100.0 * rect.node.size / total
                label = rect.node.name
                if getattr(rect.node, "skipped", False):
                    label = f"{label} ≈"
                if len(label) > 28:
                    label = label[:25] + "…"
                self.create_text(
                    rect.x + 8,
                    rect.y + 10,
                    anchor="nw",
                    text=label,
                    fill=c["tile_text"],
                    font=("Segoe UI Semibold", 10),
                    width=max(rect.w - 14, 20),
                    tags=("label",),
                )
                if rect.h >= 52:
                    size_txt = format_bytes(rect.node.size)
                    if getattr(rect.node, "skipped", False):
                        size_txt = f"≈ {size_txt} (hızlı)"
                    self.create_text(
                        rect.x + 8,
                        rect.y + 28,
                        anchor="nw",
                        text=f"{size_txt}  ·  {pct:.1f}%",
                        fill=c["tile_text"],
                        font=("Segoe UI", 9),
                        tags=("label",),
                    )

    def _on_configure(self, _event: tk.Event) -> None:
        self.redraw()

    def _hit(self, event: tk.Event) -> Rect | None:
        items = self.find_overlapping(event.x, event.y, event.x, event.y)
        for item in reversed(items):
            if item in self._item_to_rect:
                return self._item_to_rect[item]
        return None

    def _on_motion(self, event: tk.Event) -> None:
        rect = self._hit(event)
        if self._hover_id is not None:
            self.itemconfigure(self._hover_id, width=1)
            self._hover_id = None
        if rect is None:
            self.configure(cursor="")
            self._last_hover = None
            self.event_generate("<<TileHover>>", when="tail")
            return
        for item, r in self._item_to_rect.items():
            if r is rect:
                self.itemconfigure(item, width=2)
                self._hover_id = item
                break
        can_enter = (
            rect.node.is_dir
            and not is_other_bucket(rect.node)
            and not getattr(rect.node, "skipped", False)
        )
        self.configure(cursor="hand2" if can_enter or getattr(rect.node, "skipped", False) else "")
        self._last_hover = rect
        self.event_generate("<<TileHover>>", when="tail")

    def _on_leave(self, _event: tk.Event) -> None:
        if self._hover_id is not None:
            self.itemconfigure(self._hover_id, width=1)
            self._hover_id = None
        self._last_hover = None
        self.event_generate("<<TileHover>>", when="tail")

    def _on_left_click(self, event: tk.Event) -> None:
        rect = self._hit(event)
        if rect is None:
            self._on_go_up()
            return
        if rect.node.is_dir and not is_other_bucket(rect.node):
            self._on_click(rect.node)

    def _on_double_click(self, event: tk.Event) -> None:
        rect = self._hit(event)
        if rect is None:
            return
        path = rect.node.path
        if os.path.exists(path):
            os.startfile(path)  # type: ignore[attr-defined]

    def _copy(self, text: str) -> None:
        self.clipboard_clear()
        self.clipboard_append(text)

    def _on_right_click(self, event: tk.Event) -> None:
        rect = self._hit(event)
        if rect is None:
            return
        menu = tk.Menu(self, tearoff=0, bg=self._colors["panel"], fg=self._colors["ink"])
        menu.add_command(
            label="Explorer’da aç",
            command=lambda: os.startfile(rect.node.path),  # type: ignore[attr-defined]
        )
        if rect.node.is_dir and not is_other_bucket(rect.node):
            label = "Derin tara / içine gir" if getattr(rect.node, "skipped", False) else "İçine gir"
            menu.add_command(label=label, command=lambda: self._on_click(rect.node))
        menu.add_separator()
        menu.add_command(label="Yolu kopyala", command=lambda: self._copy(rect.node.path))
        menu.add_command(
            label="Boyutu kopyala",
            command=lambda: self._copy(format_bytes(rect.node.size)),
        )
        if self._on_delete and not is_other_bucket(rect.node):
            menu.add_separator()
            menu.add_command(
                label="Geri Dönüşüm’e gönder",
                command=lambda: self._on_delete(rect.node),
            )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def hovered(self) -> Rect | None:
        return self._last_hover


class DiskMapApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self._settings = load_settings()
        self._theme_name: ThemeName = as_theme(str(self._settings.get("theme", "dark")))
        self._colors = get_theme(self._theme_name)

        self.title("Disk Haritası")
        self.geometry(str(self._settings.get("geometry") or "1180x720"))
        self.minsize(960, 600)

        ctk.set_appearance_mode(self._theme_name)
        ctk.set_default_color_theme("green")
        self.configure(fg_color=self._colors["bg"])

        self._scanner = DiskScanner()
        self._root_node: Node | None = None
        self._current: Node | None = None
        self._trail: list[Node] = []
        self._forward: list[Node] = []
        self._scan_thread: threading.Thread | None = None
        self._tree_counts: tuple[int, int] = (0, 0)
        self._scan_started = 0.0
        self._skipped_count = 0

        default_path = self._settings.get("last_path") or str(Path.home() / "Downloads")
        self.path_var = tk.StringVar(value=str(default_path))
        self.filter_var = tk.StringVar(value="")
        self.theme_var = tk.StringVar(value="Koyu" if self._theme_name == "dark" else "Açık")
        self.skip_heavy_var = tk.BooleanVar(value=bool(self._settings.get("skip_heavy", True)))
        mode = str(self._settings.get("view_mode") or "harita")
        self.view_mode_var = tk.StringVar(value="Depolama" if mode == "depolama" else "Harita")
        self._storage_category: str | None = None

        self._build()
        self._bind_shortcuts()
        self._apply_theme()
        self._apply_view_mode(self.view_mode_var.get())
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(100, self._focus_safe)

    def _focus_safe(self) -> None:
        try:
            self.focus_force()
        except tk.TclError:
            pass

    def _build(self) -> None:
        c = self._colors

        self.header = ctk.CTkFrame(self, fg_color=c["panel"], corner_radius=0, height=70)
        self.header.pack(fill="x")
        self.header.pack_propagate(False)

        self.title_label = ctk.CTkLabel(
            self.header,
            text="Disk Haritası",
            font=ctk.CTkFont(family="Segoe UI Semibold", size=20),
            text_color=c["ink"],
        )
        self.title_label.pack(side="left", padx=(18, 14), pady=16)

        self.path_entry = ctk.CTkEntry(
            self.header,
            textvariable=self.path_var,
            width=360,
            height=34,
            fg_color=c["entry"],
            border_color=c["line"],
            text_color=c["ink"],
        )
        self.path_entry.pack(side="left", padx=(0, 4), pady=16)
        self.path_entry.bind("<Return>", lambda _e: self._start_scan())

        self.recent_btn = ctk.CTkButton(
            self.header,
            text="▾",
            width=34,
            height=34,
            command=self._show_recent_menu,
        )
        self.recent_btn.pack(side="left", padx=(0, 6), pady=16)

        self.browse_btn = ctk.CTkButton(
            self.header,
            text="Gözat",
            width=70,
            height=34,
            command=self._browse,
        )
        self.browse_btn.pack(side="left", padx=(0, 6), pady=16)

        self.scan_btn = ctk.CTkButton(
            self.header,
            text="Tara",
            width=72,
            height=34,
            command=self._start_scan,
        )
        self.scan_btn.pack(side="left", padx=(0, 6), pady=16)

        self.cancel_btn = ctk.CTkButton(
            self.header,
            text="İptal",
            width=64,
            height=34,
            command=self._cancel_scan,
            state="disabled",
        )
        self.cancel_btn.pack(side="left", padx=(0, 8), pady=16)

        self.theme_switch = ctk.CTkSegmentedButton(
            self.header,
            values=["Koyu", "Açık"],
            variable=self.theme_var,
            command=self._on_theme_change,
            width=110,
            height=34,
        )
        self.theme_switch.pack(side="right", padx=(0, 12), pady=16)

        self.view_switch = ctk.CTkSegmentedButton(
            self.header,
            values=["Harita", "Depolama"],
            variable=self.view_mode_var,
            command=self._on_view_mode,
            width=170,
            height=34,
        )
        self.view_switch.pack(side="right", padx=(0, 8), pady=16)

        self.help_btn = ctk.CTkButton(
            self.header,
            text="?",
            width=34,
            height=34,
            command=self._show_help,
        )
        self.help_btn.pack(side="right", padx=(0, 8), pady=16)

        # Hızlı yollar
        self.quick_bar = ctk.CTkFrame(self, fg_color=c["bg"], height=38)
        self.quick_bar.pack(fill="x", padx=16, pady=(8, 0))
        self.quick_bar.pack_propagate(False)
        self._quick_buttons: list[ctk.CTkButton] = []
        self._rebuild_quick_bar()

        # Gezinme + breadcrumb
        self.nav_bar = ctk.CTkFrame(self, fg_color=c["bg"], height=40)
        self.nav_bar.pack(fill="x", padx=16, pady=(6, 0))
        self.nav_bar.pack_propagate(False)

        self.back_btn = ctk.CTkButton(
            self.nav_bar,
            text="← Geri",
            width=78,
            height=30,
            command=self._go_back,
            state="disabled",
        )
        self.back_btn.pack(side="left")

        self.forward_btn = ctk.CTkButton(
            self.nav_bar,
            text="İleri →",
            width=78,
            height=30,
            command=self._go_forward,
            state="disabled",
        )
        self.forward_btn.pack(side="left", padx=(6, 0))

        self.up_btn = ctk.CTkButton(
            self.nav_bar,
            text="↑ Üst",
            width=70,
            height=30,
            command=self._go_up,
            state="disabled",
        )
        self.up_btn.pack(side="left", padx=(6, 8))

        self.skip_check = ctk.CTkCheckBox(
            self.nav_bar,
            text="Ağır klasörleri atla",
            variable=self.skip_heavy_var,
            command=self._on_skip_toggle,
            font=ctk.CTkFont(size=12),
            checkbox_width=18,
            checkbox_height=18,
        )
        self.skip_check.pack(side="left", padx=(0, 8))

        self.export_btn = ctk.CTkButton(
            self.nav_bar,
            text="CSV",
            width=54,
            height=30,
            command=self._export_csv,
        )
        self.export_btn.pack(side="right", padx=(4, 0))

        self.suggest_btn = ctk.CTkButton(
            self.nav_bar,
            text="Öneriler",
            width=80,
            height=30,
            command=self._show_suggestions,
        )
        self.suggest_btn.pack(side="right", padx=(4, 0))

        self.shortcut_btn = ctk.CTkButton(
            self.nav_bar,
            text="Kısayol",
            width=70,
            height=30,
            command=self._manual_shortcut,
        )
        self.shortcut_btn.pack(side="right", padx=(4, 0))

        self.crumb_frame = ctk.CTkFrame(self.nav_bar, fg_color="transparent")
        self.crumb_frame.pack(side="left", fill="both", expand=True)

        self.body = ctk.CTkFrame(self, fg_color=c["bg"])
        self.body.pack(fill="both", expand=True, padx=16, pady=10)

        self.map_frame = ctk.CTkFrame(self.body, fg_color=c["panel"], corner_radius=12)
        self.map_frame.pack(side="left", fill="both", expand=True)

        self.canvas = TreemapCanvas(
            self.map_frame,
            on_click=self._enter_node,
            on_go_up=self._go_back,
            on_delete=self._delete_node,
            colors=c,
        )
        self.canvas.pack(fill="both", expand=True, padx=8, pady=8)
        self.canvas.bind("<<TileHover>>", self._on_tile_hover)

        self.storage_panel = StoragePanel(
            self.map_frame,
            colors=c,
            on_category=self._on_storage_category,
            on_clean=self._show_suggestions,
            on_open_map=self._open_category_in_map,
        )

        self.side = ctk.CTkFrame(self.body, fg_color=c["panel"], corner_radius=12, width=310)
        self.side.pack(side="right", fill="y", padx=(12, 0))
        self.side.pack_propagate(False)

        self.side_title = ctk.CTkLabel(
            self.side,
            text="En büyükler",
            font=ctk.CTkFont(family="Segoe UI Semibold", size=15),
            text_color=c["ink"],
        )
        self.side_title.pack(anchor="w", padx=14, pady=(14, 4))

        self.filter_entry = ctk.CTkEntry(
            self.side,
            textvariable=self.filter_var,
            placeholder_text="Ara: ad, .mp4, video, pdf…",
            height=32,
            fg_color=c["entry"],
            border_color=c["line"],
            text_color=c["ink"],
        )
        self.filter_entry.pack(fill="x", padx=12, pady=(0, 6))
        self.filter_var.trace_add("write", lambda *_: self._on_filter_change())

        self.type_chip_frame = ctk.CTkFrame(self.side, fg_color="transparent")
        self.type_chip_frame.pack(fill="x", padx=10, pady=(0, 6))
        self._type_chip_buttons: list[ctk.CTkButton] = []
        self._build_type_chips()

        self.filter_hint = ctk.CTkLabel(
            self.side,
            text="",
            font=ctk.CTkFont(size=11),
            text_color=c["muted"],
            anchor="w",
            wraplength=270,
        )
        self.filter_hint.pack(fill="x", padx=14, pady=(0, 4))

        self.list_frame = ctk.CTkScrollableFrame(self.side, fg_color=c["panel"])
        self.list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 6))

        self.detail_label = ctk.CTkLabel(
            self.side,
            text="Bir kutunun üzerine gel",
            font=ctk.CTkFont(size=12),
            text_color=c["muted"],
            anchor="w",
            justify="left",
            wraplength=270,
        )
        self.detail_label.pack(fill="x", padx=14, pady=(0, 6))

        self.total_label = ctk.CTkLabel(
            self.side,
            text="Toplam: —",
            font=ctk.CTkFont(family="Segoe UI Semibold", size=13),
            text_color=c["ink"],
            anchor="w",
        )
        self.total_label.pack(fill="x", padx=14, pady=(0, 14))

        self.footer = ctk.CTkFrame(self, fg_color=c["panel"], height=36, corner_radius=0)
        self.footer.pack(fill="x", side="bottom")
        self.footer.pack_propagate(False)

        self.status = ctk.CTkLabel(
            self.footer,
            text="Hazır · Fare geri tuşu / Alt+← ile üst klasöre dön",
            font=ctk.CTkFont(size=12),
            text_color=c["muted"],
            anchor="w",
        )
        self.status.pack(side="left", fill="x", expand=True, padx=16, pady=8)

        self.progress = ctk.CTkProgressBar(
            self.footer,
            width=160,
            height=8,
            progress_color=c["accent"],
            fg_color=c["line"],
        )
        self.progress.pack(side="right", padx=16)
        self.progress.set(0)

    def _rebuild_quick_bar(self) -> None:
        for child in self.quick_bar.winfo_children():
            child.destroy()
        self._quick_buttons.clear()

        ctk.CTkLabel(
            self.quick_bar,
            text="Hızlı:",
            text_color=self._colors["muted"],
            font=ctk.CTkFont(size=12),
        ).pack(side="left", padx=(2, 8))

        home = Path.home()
        shortcuts: list[tuple[str, str]] = [
            ("Ev", str(home)),
            ("Downloads", str(home / "Downloads")),
            ("Desktop", str(home / "Desktop")),
            ("Documents", str(home / "Documents")),
        ]
        for letter in string.ascii_uppercase:
            drive = f"{letter}:\\"
            if Path(drive).exists():
                shortcuts.append((f"{letter}:", drive))

        for label, path in shortcuts[:12]:
            btn = ctk.CTkButton(
                self.quick_bar,
                text=label,
                width=70,
                height=28,
                command=lambda p=path: self._quick_path(p),
            )
            btn.pack(side="left", padx=3)
            self._quick_buttons.append(btn)

    def _bind_shortcuts(self) -> None:
        # Windows: fare geri/ileri (X1/X2) genelde Button-4 / Button-5
        for seq, handler in (
            ("<Button-4>", self._on_mouse_back),
            ("<Button-5>", self._on_mouse_forward),
            ("<X1>", self._on_mouse_back),
            ("<X2>", self._on_mouse_forward),
        ):
            try:
                self.bind_all(seq, handler, add="+")
            except tk.TclError:
                pass

        self.bind_all("<Alt-Left>", lambda e: self._nav_key(e, self._go_back), add="+")
        self.bind_all("<Alt-Right>", lambda e: self._nav_key(e, self._go_forward), add="+")
        self.bind_all("<F5>", lambda e: self._nav_key(e, self._start_scan), add="+")
        self.bind_all("<F1>", lambda e: self._nav_key(e, self._show_help), add="+")
        self.bind_all("<Control-e>", lambda e: self._nav_key(e, self._export_csv), add="+")
        self.bind_all("<Control-Key-1>", lambda e: self._nav_key(e, lambda: self._switch_view("Harita")), add="+")
        self.bind_all("<Control-Key-2>", lambda e: self._nav_key(e, lambda: self._switch_view("Depolama")), add="+")
        self.bind_all("<Escape>", lambda e: self._nav_key(e, self._go_back), add="+")
        self.bind_all("<BackSpace>", self._on_backspace, add="+")

    def _typing_in_entry(self) -> bool:
        focus = self.focus_get()
        return isinstance(focus, (tk.Entry, ctk.CTkEntry))

    def _nav_key(self, event: tk.Event, action: Callable[[], None]) -> str | None:
        if self._typing_in_entry() and event.keysym in {"BackSpace", "Escape"}:
            return None
        action()
        return "break"

    def _on_backspace(self, event: tk.Event) -> str | None:
        if self._typing_in_entry():
            return None
        self._go_back()
        return "break"

    def _on_mouse_back(self, _event: tk.Event) -> str:
        self._go_back()
        return "break"

    def _on_mouse_forward(self, _event: tk.Event) -> str:
        self._go_forward()
        return "break"

    def _on_theme_change(self, value: str) -> None:
        self._theme_name = "light" if value == "Açık" else "dark"
        self._colors = get_theme(self._theme_name)
        ctk.set_appearance_mode(self._theme_name)
        self._apply_theme()
        self._settings["theme"] = self._theme_name
        save_settings(self._settings)

    def _on_view_mode(self, value: str) -> None:
        self._apply_view_mode(value)
        self._settings["view_mode"] = "depolama" if value == "Depolama" else "harita"
        save_settings(self._settings)

    def _apply_view_mode(self, value: str) -> None:
        storage = value == "Depolama"
        if storage:
            self.canvas.pack_forget()
            self.storage_panel.pack(fill="both", expand=True, padx=4, pady=4)
            self.storage_panel.set_root(self._root_node, selected=self._storage_category)
            self.side_title.configure(
                text="Kategori dosyaları" if self._storage_category else "Kategoriler"
            )
        else:
            self.storage_panel.pack_forget()
            self.canvas.pack(fill="both", expand=True, padx=8, pady=8)
            self.side_title.configure(text="En büyükler")
        if self._current is not None:
            self._fill_top_list(self._current)

    def _switch_view(self, value: str) -> None:
        self.view_mode_var.set(value)
        self._on_view_mode(value)

    def _open_category_in_map(self, key: str) -> None:
        """Depolama kategorisinden harita + filtreye geç."""
        self._storage_category = key
        if key == "other":
            self.filter_var.set("dosya")
        else:
            self.filter_var.set(key)
        self._switch_view("Harita")
        self.status.configure(text=f"Harita filtresi: {key}")

    def _on_storage_category(self, key: str | None) -> None:
        self._storage_category = key
        if key:
            self.side_title.configure(text="Kategori dosyaları")
            if key not in ("unscanned", "free", "other"):
                self.filter_var.set(key)
            else:
                self.filter_var.set("")
        else:
            self.side_title.configure(text="Kategoriler")
        if self._root_node is not None:
            self._fill_storage_file_list()


    def _apply_theme(self) -> None:
        c = self._colors
        self.configure(fg_color=c["bg"])
        self.header.configure(fg_color=c["panel"])
        self.quick_bar.configure(fg_color=c["bg"])
        self.nav_bar.configure(fg_color=c["bg"])
        self.body.configure(fg_color=c["bg"])
        self.map_frame.configure(fg_color=c["panel"])
        self.side.configure(fg_color=c["panel"])
        self.list_frame.configure(fg_color=c["panel"])
        self.footer.configure(fg_color=c["panel"])

        self.title_label.configure(text_color=c["ink"])
        self.side_title.configure(text_color=c["ink"])
        self.detail_label.configure(text_color=c["muted"])
        self.total_label.configure(text_color=c["ink"])
        self.status.configure(text_color=c["muted"])

        self.path_entry.configure(fg_color=c["entry"], border_color=c["line"], text_color=c["ink"])
        self.filter_entry.configure(fg_color=c["entry"], border_color=c["line"], text_color=c["ink"])
        self.filter_hint.configure(text_color=c["muted"])
        self._style_type_chips()

        for btn, fg, hover, text in (
            (self.browse_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.recent_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.scan_btn, c["accent"], c["accent_hover"], "#FFFFFF"),
            (self.cancel_btn, c["danger"], c["danger_hover"], "#FFFFFF"),
            (self.back_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.forward_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.up_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.export_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.suggest_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.shortcut_btn, c["chip"], c["chip_hover"], c["ink"]),
            (self.help_btn, c["chip"], c["chip_hover"], c["ink"]),
        ):
            btn.configure(fg_color=fg, hover_color=hover, text_color=text)

        self.skip_check.configure(
            text_color=c["ink"],
            fg_color=c["accent"],
            hover_color=c["accent_hover"],
            border_color=c["line"],
        )

        self.theme_switch.configure(
            fg_color=c["line"],
            selected_color=c["accent"],
            selected_hover_color=c["accent_hover"],
            unselected_color=c["chip"],
            unselected_hover_color=c["chip_hover"],
            text_color=c["ink"],
        )
        self.view_switch.configure(
            fg_color=c["line"],
            selected_color=c["accent"],
            selected_hover_color=c["accent_hover"],
            unselected_color=c["chip"],
            unselected_hover_color=c["chip_hover"],
            text_color=c["ink"],
        )
        self.progress.configure(progress_color=c["accent"], fg_color=c["line"])
        self.canvas.set_colors(c)
        self.storage_panel.set_colors(c)

        for btn in self._quick_buttons:
            btn.configure(fg_color=c["chip"], hover_color=c["chip_hover"], text_color=c["ink"])

        if self._current is not None:
            self._show_current()
        elif self._root_node is not None:
            self.storage_panel.set_root(self._root_node, selected=self._storage_category)

    def _browse(self) -> None:
        path = filedialog.askdirectory(initialdir=self.path_var.get() or str(Path.home()))
        if path:
            self.path_var.set(path)

    def _quick_path(self, path: str) -> None:
        self.path_var.set(path)
        self._start_scan()

    def _set_busy(self, busy: bool) -> None:
        if not busy:
            self._scan_thread = None
        self.scan_btn.configure(state="disabled" if busy else "normal")
        self.cancel_btn.configure(state="normal" if busy else "disabled")
        if busy:
            self.progress.configure(mode="indeterminate")
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.configure(mode="determinate")
            self.progress.set(0)

    def _on_skip_toggle(self) -> None:
        self._settings["skip_heavy"] = bool(self.skip_heavy_var.get())
        save_settings(self._settings)

    def _start_scan(self) -> None:
        if self._scan_thread is not None:
            return
        path = self.path_var.get().strip().strip('"')
        if not path:
            messagebox.showwarning("Disk Haritası", "Bir klasör yolu gir.")
            return
        if not Path(path).exists():
            messagebox.showerror("Disk Haritası", "Yol bulunamadı.")
            return
        if not Path(path).is_dir():
            messagebox.showerror("Disk Haritası", "Tarama için bir klasör seç.")
            return

        self._set_busy(True)
        self._scan_started = time.time()
        self.status.configure(text="Taranıyor…")
        skip_heavy = bool(self.skip_heavy_var.get())
        scanner = DiskScanner()
        self._scanner = scanner

        def worker() -> None:
            def on_progress(current: str, files: int, dirs: int, skipped: int) -> None:
                short = short_path(current, 56)
                skip_bit = f" · {skipped} atlandı" if skipped else ""
                self.after(
                    0,
                    lambda: self.status.configure(
                        text=f"Taranıyor · {dirs} klasör · {files} dosya{skip_bit} · {short}"
                    ),
                )

            try:
                root = scanner.scan(
                    path,
                    on_progress=on_progress,
                    skip_heavy=skip_heavy,
                )
            except ScanCancelled:
                self.after(0, self._on_scan_cancelled)
                return
            except Exception as exc:  # noqa: BLE001
                self.after(0, lambda error=exc: self._on_scan_error(error))
                return

            self.after(0, lambda: self._on_scan_done(root))

        self._scan_thread = threading.Thread(target=worker, daemon=True)
        self._scan_thread.start()

    def _cancel_scan(self) -> None:
        self._scanner.cancel()
        self.status.configure(text="İptal ediliyor…")

    def _on_scan_cancelled(self) -> None:
        self._set_busy(False)
        self.status.configure(text="Tarama iptal edildi")

    def _on_scan_error(self, exc: Exception) -> None:
        self._set_busy(False)
        self.status.configure(text="Hata")
        messagebox.showerror("Disk Haritası", str(exc))

    def _on_scan_done(self, root: Node) -> None:
        self._set_busy(False)
        self._root_node = root
        self._trail = [root]
        self._forward.clear()
        self._current = root
        self._tree_counts = count_tree(root)
        elapsed = max(0.1, time.time() - self._scan_started)

        self._settings["last_path"] = root.path
        self._settings["recent_paths"] = push_recent(
            list(self._settings.get("recent_paths") or []),
            root.path,
        )
        self._settings["skip_heavy"] = bool(self.skip_heavy_var.get())
        save_settings(self._settings)

        self._show_current()
        dirs, files = self._tree_counts
        drive = format_drive_line(root.path)
        drive_bit = f" · {drive}" if drive else ""
        self.status.configure(
            text=(
                f"Tamam · {format_bytes(root.size)} · {dirs} klasör · {files} dosya"
                f" · {elapsed:.1f}s{drive_bit}"
            )
        )

    def _build_type_chips(self) -> None:
        for child in self.type_chip_frame.winfo_children():
            child.destroy()
        self._type_chip_buttons.clear()

        # 2 satır için basit wrap: pack left, yeni frame her 4 chip'te
        row: ctk.CTkFrame | None = None
        for i, (label, value) in enumerate(TYPE_CHIPS):
            if i % 4 == 0:
                row = ctk.CTkFrame(self.type_chip_frame, fg_color="transparent")
                row.pack(fill="x", pady=2)
            assert row is not None
            btn = ctk.CTkButton(
                row,
                text=label,
                width=68,
                height=26,
                font=ctk.CTkFont(size=11),
                command=lambda v=value: self._set_type_filter(v),
            )
            btn.pack(side="left", padx=2)
            self._type_chip_buttons.append(btn)
        self._style_type_chips()

    def _style_type_chips(self) -> None:
        c = self._colors
        active = parse_filter(self.filter_var.get())
        active_type = next(iter(active.types), "") if len(active.types) == 1 and not active.text_parts and not active.extensions and not active.kind else None
        if not self.filter_var.get().strip():
            active_type = ""

        for btn, (label, value) in zip(self._type_chip_buttons, TYPE_CHIPS):
            selected = (active_type == value) if active_type is not None else False
            if value == "" and not self.filter_var.get().strip():
                selected = True
            btn.configure(
                fg_color=c["accent"] if selected else c["chip"],
                hover_color=c["accent_hover"] if selected else c["chip_hover"],
                text_color="#FFFFFF" if selected else c["ink"],
            )

    def _set_type_filter(self, value: str) -> None:
        self.filter_var.set(value)

    def _show_current(self) -> None:
        node = self._current
        if node is None:
            return
        query = parse_filter(self.filter_var.get())
        self.canvas.set_filter(self.filter_var.get())
        self.canvas.set_node(node)
        self.storage_panel.set_root(self._root_node, selected=self._storage_category)

        if query.active:
            matched = matching_size(node, query)
            summary = filter_summary(query)
            self.total_label.configure(
                text=f"Eşleşen: {format_bytes(matched)} / {format_bytes(node.size)}"
            )
            self.filter_hint.configure(text=summary or "Filtre aktif")
        else:
            self.total_label.configure(text=f"Bu seviye: {format_bytes(node.size)}")
            self.filter_hint.configure(text="Tür chip’i veya .mp4 / video / pdf yaz")

        self._render_breadcrumbs()
        self._update_nav_buttons()
        self._style_type_chips()
        if self.view_mode_var.get() == "Depolama" and self._storage_category:
            self._fill_storage_file_list()
        else:
            self._fill_top_list(node)

    def _update_nav_buttons(self) -> None:
        self.back_btn.configure(state="normal" if len(self._trail) > 1 else "disabled")
        self.up_btn.configure(state="normal" if len(self._trail) > 1 else "disabled")
        self.forward_btn.configure(state="normal" if self._forward else "disabled")

    def _render_breadcrumbs(self) -> None:
        for child in self.crumb_frame.winfo_children():
            child.destroy()

        c = self._colors
        for i, node in enumerate(self._trail):
            if i > 0:
                ctk.CTkLabel(
                    self.crumb_frame,
                    text="›",
                    text_color=c["muted"],
                    font=ctk.CTkFont(size=13),
                ).pack(side="left", padx=4)

            label = node.name
            if i == 0:
                label = short_path(node.path, 28)
            elif len(label) > 22:
                label = label[:19] + "…"

            btn = ctk.CTkButton(
                self.crumb_frame,
                text=label,
                height=28,
                width=28,
                fg_color=c["chip"] if i < len(self._trail) - 1 else c["accent"],
                hover_color=c["chip_hover"] if i < len(self._trail) - 1 else c["accent_hover"],
                text_color=c["ink"] if i < len(self._trail) - 1 else "#FFFFFF",
                font=ctk.CTkFont(size=12),
                command=lambda n=node: self._jump_to(n),
            )
            btn.pack(side="left")

    def _jump_to(self, node: Node) -> None:
        if node not in self._trail:
            return
        idx = self._trail.index(node)
        if idx == len(self._trail) - 1:
            return
        leaving = self._trail[idx + 1 :]
        self._forward = list(reversed(leaving)) + self._forward
        self._trail = self._trail[: idx + 1]
        self._current = self._trail[-1]
        self._show_current()

    def _on_filter_change(self) -> None:
        self._style_type_chips()
        if self._current is None:
            return
        self._show_current()

    def _fill_storage_file_list(self) -> None:
        for child in self.list_frame.winfo_children():
            child.destroy()
        c = self._colors
        if self._root_node is None or not self._storage_category:
            ctk.CTkLabel(
                self.list_frame,
                text="Soldan bir kategori seç",
                text_color=c["muted"],
            ).pack(anchor="w", padx=8, pady=8)
            return

        items = largest_files_for_category(self._root_node, self._storage_category, limit=25)
        if not items:
            ctk.CTkLabel(
                self.list_frame,
                text="Bu kategoride dosya yok veya taranmadı",
                text_color=c["muted"],
            ).pack(anchor="w", padx=8, pady=8)
            return

        total = sum(i.size for i in items) or 1
        for item in items:
            pct = 100.0 * item.size / total
            row = ctk.CTkFrame(self.list_frame, fg_color="transparent")
            row.pack(fill="x", pady=3, padx=4)
            name = item.name if len(item.name) <= 28 else item.name[:25] + "…"
            btn = ctk.CTkButton(
                row,
                text=name,
                anchor="w",
                height=30,
                fg_color=c["row"],
                hover_color=c["row_hover"],
                text_color=c["ink"],
                font=ctk.CTkFont(size=12),
                command=lambda p=item.path: os.startfile(p) if os.path.exists(p) else None,
            )
            btn.pack(fill="x")
            ctk.CTkLabel(
                row,
                text=f"{format_bytes(item.size)}  ({pct:.1f}%)",
                font=ctk.CTkFont(size=11),
                text_color=c["muted"],
                anchor="w",
            ).pack(fill="x", padx=8)

    def _fill_top_list(self, node: Node) -> None:
        if self.view_mode_var.get() == "Depolama" and self._storage_category:
            self._fill_storage_file_list()
            return

        for child in self.list_frame.winfo_children():
            child.destroy()

        query = parse_filter(self.filter_var.get())
        if query.active:
            items = filter_children(node, query)[:20]
        else:
            items = node.sorted_children(limit=20)

        if not items and self._root_node is not None and not query.active:
            items = sorted(flatten_dirs(self._root_node), key=lambda n: n.size, reverse=True)[:20]

        c = self._colors
        if not items:
            ctk.CTkLabel(
                self.list_frame,
                text="Filtreye uyan öğe yok" if query.active else "Öğe yok",
                text_color=c["muted"],
            ).pack(anchor="w", padx=8, pady=8)
            return

        total = self.canvas.view_total() or matching_size(node, query) or node.size or 1
        for item in items:
            pct = 100.0 * item.size / total
            row = ctk.CTkFrame(self.list_frame, fg_color="transparent")
            row.pack(fill="x", pady=3, padx=4)

            name = item.name if len(item.name) <= 26 else item.name[:23] + "…"
            if getattr(item, "skipped", False):
                prefix = "Atlandı · "
            elif item.is_dir:
                prefix = "Klasör · "
            else:
                prefix = "Dosya · "
            if item.is_dir and not is_other_bucket(item):
                cmd = lambda n=item: self._enter_node(n)
            else:
                cmd = lambda n=item: os.startfile(n.path) if os.path.exists(n.path) else None

            btn = ctk.CTkButton(
                row,
                text=f"{prefix}{name}",
                anchor="w",
                height=30,
                fg_color=c["row"],
                hover_color=c["row_hover"],
                text_color=c["ink"],
                font=ctk.CTkFont(size=12),
                command=cmd,
            )
            btn.pack(fill="x")
            ctk.CTkLabel(
                row,
                text=f"{format_bytes(item.size)}  ({pct:.1f}%)",
                font=ctk.CTkFont(size=11),
                text_color=c["muted"],
                anchor="w",
            ).pack(fill="x", padx=8)

    def _enter_node(self, node: Node) -> None:
        if not node.is_dir or is_other_bucket(node):
            return

        # Filtre görünümünden gelindiyse gerçek düğüme çöz
        if self._current is not None:
            for child in self._current.children:
                if child.is_dir and child.path == node.path:
                    node = child
                    break

        if getattr(node, "skipped", False):
            if messagebox.askyesno(
                "Disk Haritası",
                f"“{node.name}” hızlı taramada atlandı (yaklaşık boyut).\n\n"
                "Bu klasörü şimdi derinlemesine tarayıp açmak ister misin?",
            ):
                self.path_var.set(node.path)
                was = self.skip_heavy_var.get()
                self.skip_heavy_var.set(False)
                self._start_scan()
                self.skip_heavy_var.set(was)
            return

        if self._current is node:
            return
        if node in self._trail:
            self._jump_to(node)
            return
        self._trail.append(node)
        self._forward.clear()
        self._current = node
        self._show_current()

    def _go_back(self) -> None:
        if len(self._trail) <= 1:
            return
        current = self._trail.pop()
        self._forward.insert(0, current)
        self._current = self._trail[-1]
        self._show_current()

    def _go_forward(self) -> None:
        if not self._forward:
            return
        node = self._forward.pop(0)
        self._trail.append(node)
        self._current = node
        self._show_current()

    def _go_up(self) -> None:
        self._go_back()

    def _on_tile_hover(self, _event: tk.Event | None = None) -> None:
        rect = self.canvas.hovered()
        if rect is None:
            self.detail_label.configure(text="Bir kutunun üzerine gel · boş alana tıkla = geri")
            return
        kind = "Klasör" if rect.node.is_dir else "Dosya"
        extra = ""
        if getattr(rect.node, "skipped", False):
            extra = "\n≈ Hızlı tarama (içerik atlandı)"
        self.detail_label.configure(
            text=(
                f"{kind}: {rect.node.name}\n{format_bytes(rect.node.size)}"
                f"\n{short_path(rect.node.path, 48)}{extra}"
            )
        )

    def _show_recent_menu(self) -> None:
        menu = tk.Menu(self, tearoff=0, bg=self._colors["panel"], fg=self._colors["ink"])
        recent = list(self._settings.get("recent_paths") or [])
        if not recent:
            menu.add_command(label="Son yol yok", state="disabled")
        else:
            for path in recent:
                menu.add_command(
                    label=short_path(path, 60),
                    command=lambda p=path: self._quick_path(p),
                )
        try:
            menu.tk_popup(
                self.recent_btn.winfo_rootx(),
                self.recent_btn.winfo_rooty() + self.recent_btn.winfo_height(),
            )
        finally:
            menu.grab_release()

    def _export_csv(self) -> None:
        if self._root_node is None:
            messagebox.showinfo("Disk Haritası", "Önce bir klasör tara.")
            return
        stamp = time.strftime("%Y%m%d_%H%M%S")
        default = Path.home() / "Desktop" / f"disk_haritasi_{stamp}.csv"
        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=default.name,
            initialdir=str(default.parent),
        )
        if not path:
            return
        try:
            dest = export_tree_csv(self._root_node, Path(path))
            self.status.configure(text=f"CSV kaydedildi · {dest}")
            messagebox.showinfo("Disk Haritası", f"Dışa aktarıldı:\n{dest}")
        except OSError as exc:
            messagebox.showerror("Disk Haritası", str(exc))

    def _show_suggestions(self) -> None:
        if self._root_node is None:
            messagebox.showinfo("Disk Haritası", "Önce bir klasör tara.")
            return
        items = find_suggestions(self._root_node)
        win = ctk.CTkToplevel(self)
        win.title("Temizlik önerileri")
        win.geometry("640x480")
        win.configure(fg_color=self._colors["bg"])
        win.transient(self)

        ctk.CTkLabel(
            win,
            text="Büyük / temizlenebilir klasörler",
            font=ctk.CTkFont(family="Segoe UI Semibold", size=16),
            text_color=self._colors["ink"],
        ).pack(anchor="w", padx=16, pady=(16, 8))

        box = ctk.CTkScrollableFrame(win, fg_color=self._colors["panel"])
        box.pack(fill="both", expand=True, padx=16, pady=(0, 12))

        if not items:
            ctk.CTkLabel(
                box,
                text="Öneri bulunamadı.",
                text_color=self._colors["muted"],
            ).pack(padx=12, pady=12)
            return

        for sug in items:
            row = ctk.CTkFrame(box, fg_color=self._colors["row"], corner_radius=8)
            row.pack(fill="x", pady=4, padx=4)
            ctk.CTkLabel(
                row,
                text=f"{sug.node.name}  ·  {format_bytes(sug.node.size)}",
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=self._colors["ink"],
                anchor="w",
            ).pack(fill="x", padx=10, pady=(8, 0))
            ctk.CTkLabel(
                row,
                text=sug.reason,
                font=ctk.CTkFont(size=11),
                text_color=self._colors["muted"],
                anchor="w",
                wraplength=560,
                justify="left",
            ).pack(fill="x", padx=10, pady=(2, 0))
            ctk.CTkLabel(
                row,
                text=short_path(sug.node.path, 70),
                font=ctk.CTkFont(size=11),
                text_color=self._colors["muted"],
                anchor="w",
            ).pack(fill="x", padx=10, pady=(0, 4))
            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.pack(fill="x", padx=8, pady=(0, 8))
            ctk.CTkButton(
                btns,
                text="Aç",
                width=70,
                height=28,
                fg_color=self._colors["accent"],
                command=lambda p=sug.node.path: os.startfile(p),  # type: ignore[attr-defined]
            ).pack(side="left", padx=4)
            ctk.CTkButton(
                btns,
                text="Haritada göster",
                width=120,
                height=28,
                fg_color=self._colors["chip"],
                text_color=self._colors["ink"],
                command=lambda n=sug.node: self._reveal_suggestion(n, win),
            ).pack(side="left", padx=4)

    def _reveal_suggestion(self, node: Node, win: ctk.CTkToplevel) -> None:
        win.destroy()
        if self._root_node is None:
            return
        # Kökten yola kadar trail kur
        parts = Path(node.path).parts
        root_parts = Path(self._root_node.path).parts
        if parts[: len(root_parts)] != root_parts:
            self.path_var.set(node.path)
            self._start_scan()
            return

        trail = [self._root_node]
        cursor = self._root_node
        for name in parts[len(root_parts) :]:
            match = next((c for c in cursor.children if c.is_dir and c.name == name), None)
            if match is None:
                break
            trail.append(match)
            cursor = match
        self._trail = trail
        self._forward.clear()
        self._current = trail[-1]
        self._show_current()

    def _delete_node(self, node: Node) -> None:
        if is_other_bucket(node):
            return
        if not messagebox.askyesno(
            "Geri Dönüşüm",
            f"“{node.name}” Geri Dönüşüm Kutusu’na gönderilsin mi?\n\n{node.path}",
        ):
            return
        try:
            send_to_recycle_bin(node.path)
        except OSError as exc:
            messagebox.showerror("Disk Haritası", str(exc))
            return

        if self._root_node is not None:
            remove_node(self._root_node, node.path)

        deleted = Path(node.path)
        self._trail = [
            n
            for n in self._trail
            if Path(n.path) != deleted and deleted not in Path(n.path).parents
        ]
        if not self._trail and self._root_node is not None:
            self._trail = [self._root_node]
        if self._trail:
            self._current = self._trail[-1]
        self._forward.clear()
        self._show_current()
        self.status.configure(text=f"Geri dönüşüme gönderildi · {node.name}")

    def _show_help(self) -> None:
        messagebox.showinfo(
            "Disk Haritası — Yardım",
            "Gezinme\n"
            "• Klasöre tıkla = içine gir\n"
            "• Fare geri / Alt+← / Backspace / Esc = geri\n"
            "• Fare ileri / Alt+→ = ileri\n"
            "• Boş alana tıkla = geri\n"
            "• Sağ tık = Explorer, kopyala, sil\n\n"
            "Filtre\n"
            "• Chip’ler: Video, Görsel, Ses…\n"
            "• .mp4, pdf, video tatil\n\n"
            "Görünüm\n"
            "• Harita = treemap klasör haritası\n"
            "• Depolama = silindir + kategori (telefon tarzı)\n"
            "• Ctrl+1 Harita · Ctrl+2 Depolama\n"
            "• Depolamada kategoriye çift tık = haritada filtrele\n\n"
            "Diğer\n"
            "• F5 = yeniden tara\n"
            "• Ctrl+E = CSV dışa aktar\n"
            "• F1 = bu yardım\n"
            "• Ağır klasörleri atla = hızlı tarama\n"
            "• Öneriler = node_modules, cache vb.\n"
            "• Kısayol = masaüstü simgesi oluştur",
        )

    def _manual_shortcut(self) -> None:
        try:
            link = create_desktop_shortcut()
            self._settings["shortcut_created"] = True
            save_settings(self._settings)
            messagebox.showinfo("Disk Haritası", f"Masaüstü kısayolu oluşturuldu:\n{link}")
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Disk Haritası", f"Kısayol oluşturulamadı:\n{exc}")

    def _on_close(self) -> None:
        try:
            self._settings["geometry"] = self.geometry()
            self._settings["theme"] = self._theme_name
            self._settings["last_path"] = self.path_var.get().strip()
            self._settings["skip_heavy"] = bool(self.skip_heavy_var.get())
            self._settings["view_mode"] = (
                "depolama" if self.view_mode_var.get() == "Depolama" else "harita"
            )
            save_settings(self._settings)
        finally:
            self.destroy()


def run() -> None:
    app = DiskMapApp()
    app.mainloop()
