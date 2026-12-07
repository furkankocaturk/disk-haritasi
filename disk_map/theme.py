from __future__ import annotations

from typing import Literal

ThemeName = Literal["dark", "light"]

DARK: dict[str, str] = {
    "bg": "#12181E",
    "panel": "#1A232C",
    "panel_alt": "#222D38",
    "ink": "#E8F0F5",
    "muted": "#8FA0AE",
    "line": "#334250",
    "entry": "#0F151A",
    "accent": "#2A9D8F",
    "accent_hover": "#21867A",
    "danger": "#D16B5A",
    "danger_hover": "#B84C3D",
    "tile_text": "#F3F7FA",
    "tile_stroke": "#0A1014",
    "chip": "#243140",
    "chip_hover": "#314455",
    "row": "#243140",
    "row_hover": "#314455",
}

LIGHT: dict[str, str] = {
    "bg": "#E7EEF2",
    "panel": "#F7FAFC",
    "panel_alt": "#EEF4F7",
    "ink": "#14212B",
    "muted": "#5B6B78",
    "line": "#C5D2DB",
    "entry": "#FFFFFF",
    "accent": "#0D7377",
    "accent_hover": "#095C5F",
    "danger": "#C45C4A",
    "danger_hover": "#A34839",
    "tile_text": "#F4F8FA",
    "tile_stroke": "#0B1C24",
    "chip": "#DCE6ED",
    "chip_hover": "#C5D2DB",
    "row": "#EEF4F7",
    "row_hover": "#DCE6ED",
}

THEMES: dict[ThemeName, dict[str, str]] = {
    "dark": DARK,
    "light": LIGHT,
}


def get_theme(name: ThemeName) -> dict[str, str]:
    return THEMES[name]
