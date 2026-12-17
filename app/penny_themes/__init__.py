# penny_themes/__init__.py - Pluggable theme loader: drop one small `theme_<name>.py` file here to add a new theme.
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter

_DIR = Path(__file__).resolve().parent


def list_themes() -> list[dict[str, Any]]:
    """Discover every `theme_*.py` file present in penny_themes/. Missing files (like gitignored theme_claude.py) are skipped."""
    found: list[dict[str, Any]] = []
    for path in sorted(_DIR.glob("theme_*.py")):
        mod_name = f"penny_themes.{path.stem}"
        try:
            mod = sys.modules.get(mod_name)
            if mod is None:
                mod = importlib.import_module(mod_name)
            theme = getattr(mod, "THEME", None)
            if isinstance(theme, dict) and theme.get("id"):
                found.append(theme)
        except Exception:
            continue
    found.sort(key=lambda t: (t.get("order", 50), t["id"]))
    return found


def get_theme(theme_id: str | None = None) -> dict[str, Any]:
    """Return the requested theme, falling back cleanly to Classic (or the first available theme)."""
    themes = list_themes()
    want = (theme_id or "classic").strip().lower()
    for t in themes:
        if t["id"] == want:
            return t
    for t in themes:
        if t["id"] == "classic":
            return t
    return themes[0]


def current_theme() -> dict[str, Any]:
    from penny_settings import load

    return get_theme(load().get("theme", "classic"))


def paint_emblem(p: QPainter, theme_id: str, rect: QRectF) -> None:
    fn = get_theme(theme_id).get("paint_emblem")
    if callable(fn):
        fn(p, rect)


def paint_preview(p: QPainter, theme_id: str, rect: QRectF, compact: bool = False) -> None:
    fn = get_theme(theme_id).get("paint_preview")
    if callable(fn):
        fn(p, rect, compact)
