from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from disk_map.theme import ThemeName

SETTINGS_DIR = Path.home() / ".diskharitasi"
SETTINGS_PATH = SETTINGS_DIR / "settings.json"

DEFAULTS: dict[str, Any] = {
    "theme": "dark",
    "geometry": "1180x720",
    "last_path": "",
    "recent_paths": [],
    "skip_heavy": True,
    "shortcut_created": False,
    "view_mode": "harita",
}


def load_settings() -> dict[str, Any]:
    data = dict(DEFAULTS)
    try:
        if SETTINGS_PATH.exists():
            loaded = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update(loaded)
    except (OSError, json.JSONDecodeError):
        pass

    theme = data.get("theme", "dark")
    if theme not in ("dark", "light"):
        data["theme"] = "dark"
    if not isinstance(data.get("recent_paths"), list):
        data["recent_paths"] = []
    return data


def save_settings(data: dict[str, Any]) -> None:
    try:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError:
        pass


def push_recent(paths: list[str], path: str, limit: int = 8) -> list[str]:
    cleaned = str(Path(path))
    items = [p for p in paths if p and p != cleaned]
    items.insert(0, cleaned)
    return items[:limit]


def as_theme(name: str) -> ThemeName:
    return "light" if name == "light" else "dark"
