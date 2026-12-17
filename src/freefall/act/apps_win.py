"""Windows: `open "Name"` starts a Start menu app or a known folder directly.

Only entries Windows itself lists in the Start menu can be started, never a path
or a command line from the model.
"""

from __future__ import annotations

import ctypes
import json
import re
import subprocess
import threading
import time
from ctypes import wintypes
from pathlib import Path

_FOLDERS = {
    "downloads": "shell:Downloads",
    "documents": "shell:Personal",
    "desktop": "shell:Desktop",
    "pictures": "shell:My Pictures",
    "music": "shell:My Music",
    "videos": "shell:My Video",
    "file explorer": "shell:MyComputerFolder",
}
_NO_WINDOW = 0x08000000
_CACHE = Path.home() / ".freefall" / "apps.json"  # names and ids only; refreshed on every start
_apps: dict[str, str] = {}
_ready = threading.Event()
_started = False


def _load() -> None:
    try:
        _apps.update(json.loads(_CACHE.read_text(encoding="utf-8")))
        _ready.set()
    except (OSError, ValueError, TypeError):
        pass
    script = (
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name,AppID)"
    )
    try:
        out = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=20, creationflags=_NO_WINDOW,
        ).stdout
        fresh: dict[str, str] = {}
        for app in json.loads(out.decode("utf-8-sig")):
            fresh.setdefault(app["Name"].lower(), app["AppID"])
        _apps.update(fresh)
        _CACHE.parent.mkdir(parents=True, exist_ok=True)
        _CACHE.write_text(json.dumps(fresh), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        pass  # find() then knows only the folders; the planner falls back to the Start menu
    finally:
        _ready.set()


def preload() -> None:
    """Read the Start menu list in the background (about a second)."""
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_load, name="freefall-apps", daemon=True).start()


def find(name: str) -> str | None:
    """The shell target for an app or folder name: exact, then prefix, then whole words."""
    key = name.strip().lower()
    if not key:
        return None
    if key in _FOLDERS:
        return _FOLDERS[key]
    preload()
    _ready.wait(5)
    words = re.compile(rf"\b{re.escape(key)}\b")
    skip = re.compile(r"\b(uninstall|help|readme|website|documentation)\b")
    names = sorted((n for n in list(_apps) if n == key or not skip.search(n)), key=len)
    for test in (lambda n: n == key, lambda n: n.startswith(key), words.search):
        for n in names:
            if test(n):
                return "shell:AppsFolder\\" + _apps[n]
    return None


def _bring_forward(name: str, before: int | None, timeout: float = 2.0) -> None:
    """Windows may open the app behind the current window. Wait for its window and put it in front."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = user32.IsIconic.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    key = name.strip().lower()

    def title(hwnd) -> str:
        text = ctypes.create_unicode_buffer(300)
        user32.GetWindowTextW(hwnd, text, 300)
        return text.value.lower()

    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        front = user32.GetForegroundWindow()
        if front and front != before:
            return
        found: list[int] = []

        def visit(hwnd, _, found=found):
            if user32.IsWindowVisible(hwnd) and key in title(hwnd):
                found.append(hwnd)
            return True

        user32.EnumWindows(callback(visit), 0)
        if found:
            if found[0] == before:
                return  # it already was in front
            if user32.IsIconic(found[0]):
                user32.ShowWindow(found[0], 9)  # restore
            # Only the program that sent the last input may change the front window: send one that does nothing.
            nothing = (ctypes.c_ubyte * 40)()
            user32.SendInput(1, ctypes.byref(nothing), 40)
            user32.SetForegroundWindow(found[0])
            return
        time.sleep(0.05)


def open_name(name: str) -> str | None:
    """Open it. None on success, else the reason."""
    target = find(name)
    if target is None:
        return "open_not_found: no app or folder by that name"
    user32 = ctypes.WinDLL("user32")
    user32.GetForegroundWindow.restype = wintypes.HWND
    before = user32.GetForegroundWindow()
    try:
        subprocess.Popen(["explorer.exe", target])
    except OSError as exc:
        return f"open failed: {exc}"
    _bring_forward(name, before)
    return None
