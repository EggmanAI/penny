"""Windows: the buttons, links and fields of the window in front, read from UI Automation.

The planner gets them as a numbered table next to the screenshot (elements.py), so it can write
`press #12` or `type #7 "Jev"` instead of guessing pixels. An element is looked up again right
before it is used: if it is gone or is now something else, the line is refused (`stale_target`).

Only the window in front and its open menus and dialogs are read, and only when a turn starts. The
value of a password field is never asked for.
"""

from __future__ import annotations

import asyncio
import ctypes
import itertools
import queue
import sys
import threading
import time
from ctypes import wintypes

from ..elements import ElementStore, ElementTable, parse_table
from ..types import Frame
from .mapping import Mapping

# UI Automation control type -> the role names the rest of the brain uses.
ROLES = {
    50000: "AXButton",
    50002: "AXCheckBox",
    50003: "AXComboBox",
    50004: "AXTextField",
    50005: "AXLink",
    50007: "AXCell",  # list item
    50011: "AXMenuItem",
    50013: "AXRadioButton",
    50015: "AXSlider",
    50019: "AXTab",
    50024: "AXRow",  # tree item
    50029: "AXRow",  # data item
    50030: "AXTextArea",  # document: kept only when it can be edited
    50031: "AXMenuButton",  # split button
}
DOCUMENT = 50030
VALUE_ROLES = {"AXTextField", "AXTextArea", "AXComboBox"}
RECT, CONTROL_TYPE, NAME, ENABLED, AUTOMATION_ID = 30001, 30003, 30005, 30010, 30011
HELP, OFFSCREEN, PASSWORD, VALUE, READ_ONLY = 30013, 30022, 30019, 30045, 30046
CONTROL_TYPE_PROPERTY = CONTROL_TYPE
DESCENDANTS = 4
READ_TIMEOUT_S = 0.9  # a slow app: the turn goes on with the picture alone
MAX_READ = 290  # parse_table refuses more than 300
MAX_VALUES = 40
POPUP_LAYERS = {"#32768": "menu", "#32770": "dialog"}

user32 = ctypes.WinDLL("user32", use_last_error=True) if hasattr(ctypes, "WinDLL") else None
if user32 is not None:
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]


def _text(call, hwnd) -> str:
    out = ctypes.create_unicode_buffer(256)
    call(hwnd, out, 256)
    return out.value


def _process(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def windows_in_front() -> list[tuple[int, str | None, str]]:
    """(window, layer, dialog title), what is on top first: open menus and dialogs of the app in
    front, then its window."""
    front = user32.GetForegroundWindow()
    if not front:
        return []
    root = user32.GetAncestor(front, 2) or front
    pid, popups = _process(root), []

    def visit(hwnd, _):
        if hwnd != root and user32.IsWindowVisible(hwnd) and _process(hwnd) == pid:
            layer = POPUP_LAYERS.get(_text(user32.GetClassNameW, hwnd))
            if layer:
                popups.append((hwnd, layer, _text(user32.GetWindowTextW, hwnd)))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(visit), 0)
    own = POPUP_LAYERS.get(_text(user32.GetClassNameW, root))
    return [*popups[:4], (root, own, _text(user32.GetWindowTextW, root) if own == "dialog" else "")]


class _Reader:
    """UI Automation, used from one thread only."""

    def __init__(self) -> None:
        # Multithreaded COM, as UI Automation clients should use. comtypes sets it up on import.
        sys.coinit_flags = 0
        import comtypes
        import comtypes.client

        try:
            comtypes.CoInitializeEx(0)
        except OSError:
            pass  # this thread already has another mode, which works too
        self.lib = comtypes.client.GetModule("UIAutomationCore.dll")
        self.uia = comtypes.client.CreateObject(
            "{e22ad333-b25f-460c-83d0-0581107395c9}", interface=self.lib.IUIAutomation2
        )
        self.uia.ConnectionTimeout = self.uia.TransactionTimeout = int(READ_TIMEOUT_S * 1000)
        kinds = None
        for control in ROLES:
            one = self.uia.CreatePropertyCondition(CONTROL_TYPE_PROPERTY, control)
            kinds = one if kinds is None else self.uia.CreateOrCondition(kinds, one)
        self.wanted = self.uia.CreateAndCondition(kinds, self.uia.CreatePropertyCondition(OFFSCREEN, False))
        self.cache = self.uia.CreateCacheRequest()
        for prop in (RECT, CONTROL_TYPE, NAME, ENABLED, AUTOMATION_ID, HELP, PASSWORD, READ_ONLY):
            self.cache.AddProperty(prop)
        self.handles: dict[str, dict[int, object]] = {}
        self.woken: set[int] = set()

    def _find(self, hwnd):
        """Every wanted element in a window. Browsers and Electron apps build their tree only once
        something asks for it, so the first, nearly empty answer is asked for again."""
        tries = 1
        if hwnd not in self.woken and _text(user32.GetClassNameW, hwnd).startswith(("Chrome_WidgetWin", "Mozilla")):
            tries = 3
        self.woken.add(hwnd)
        while True:
            found = self.uia.ElementFromHandle(hwnd).FindAllBuildCache(DESCENDANTS, self.wanted, self.cache)
            tries -= 1
            if tries <= 0 or found.Length > 8:
                return found
            time.sleep(0.2)

    def read(self, frame: Frame, table_id: str) -> dict:
        place = Mapping.for_frame(frame)
        right, bottom = place.origin_x + place.width_pt, place.origin_y + place.height_pt
        sx, sy = frame.width / place.width_pt, frame.height / place.height_pt
        elements: list[dict] = []
        handles: dict[int, object] = {}
        values = 0
        truncated = False
        for hwnd, layer, title in windows_in_front():
            box = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(box))
            clip = (
                max(box.left, place.origin_x),
                max(box.top, place.origin_y),
                min(box.right, right),
                min(box.bottom, bottom),
            )
            if clip[0] >= clip[2] or clip[1] >= clip[3]:
                continue  # on another screen: not in the picture
            try:
                found = self._find(hwnd)
            except Exception:  # the window closed, or its app is too slow
                continue
            for i in range(found.Length):
                if len(elements) >= MAX_READ:
                    truncated = True
                    break
                el = found.GetElement(i)
                r = el.CachedBoundingRectangle
                l, t = max(r.left, clip[0]), max(r.top, clip[1])
                w, h = min(r.right, clip[2]) - l, min(r.bottom, clip[3]) - t
                if w < 3 or h < 3:
                    continue
                control = el.CachedControlType
                if control == DOCUMENT and el.GetCachedPropertyValue(READ_ONLY) is not False:
                    continue  # a web page or a viewer, not a place to type
                role = ROLES.get(control)
                name = el.CachedName or ""
                if role is None or (not name and role in ("AXCell", "AXRow")):
                    continue
                item = {
                    "n": len(elements) + 1,
                    "role": role,
                    "title": name,
                    "help": el.CachedHelpText or "",
                    "id": el.CachedAutomationId or "",
                    "enabled": bool(el.CachedIsEnabled),
                    "x": int((l - place.origin_x) * sx),
                    "y": int((t - place.origin_y) * sy),
                    "w": max(1, int(w * sx)),
                    "h": max(1, int(h * sy)),
                }
                if layer:
                    item["layer"] = layer
                if title:
                    item["dialog"] = title
                if el.CachedIsPassword:
                    item["help"] = item["help"] or "password field"
                elif role in VALUE_ROLES and values < MAX_VALUES:
                    values += 1
                    try:
                        value = el.GetCurrentPropertyValue(VALUE)
                    except Exception:
                        value = None
                    if isinstance(value, str):
                        item["value"] = value[:200]
                handles[item["n"]] = el
                elements.append(item)
        self.handles[table_id] = handles
        while len(self.handles) > 3:
            del self.handles[next(iter(self.handles))]
        return {
            "table": table_id,
            "frame_seq": frame.seq,
            "frame": [frame.width, frame.height],
            "elements": elements,
            "truncated": truncated,
        }

    def locate(self, table_id: str, n: int, was: dict, focus: bool) -> tuple[float, float, bool]:
        """Where element #n is now (screen pixels) and whether it took the focus. LookupError when it changed."""
        el = self.handles.get(table_id, {}).get(n)
        if el is None:
            raise LookupError("the table is too old")
        try:
            role, name = ROLES.get(el.CurrentControlType), " ".join((el.CurrentName or "").split())[:200]
            r, hidden, enabled = el.CurrentBoundingRectangle, el.CurrentIsOffscreen, el.CurrentIsEnabled
        except Exception:
            raise LookupError("it is gone") from None
        if role != was["role"] or name != was.get("title", ""):
            raise LookupError("it is something else now")
        if hidden or r.right - r.left < 3 or r.bottom - r.top < 3:
            raise LookupError("it is not on screen")
        if not enabled:
            raise LookupError("it is disabled")
        focused = False
        if focus:
            try:
                el.SetFocus()
                focused = bool(el.CurrentHasKeyboardFocus)
            except Exception:
                focused = False
        return (r.left + r.right) / 2, (r.top + r.bottom) / 2, focused


class WindowElements(ElementStore):
    """The table the brain reads, filled on demand from a thread of its own."""

    def __init__(self, ring) -> None:
        super().__init__()
        self.ring = ring
        self.read_ms = 0.0
        self._ids = itertools.count(1)
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._pending: asyncio.Future | None = None
        threading.Thread(target=self._work, name="freefall-elements", daemon=True).start()

    def _work(self) -> None:
        reader = None
        while True:
            job, loop, future = self._jobs.get()
            try:
                if reader is None:
                    reader = _Reader()
                result, error = job(reader), None
            except Exception as exc:
                result, error = None, exc

            def finish(future=future, result=result, error=error) -> None:
                if not future.done():
                    future.set_exception(error) if error else future.set_result(result)

            try:
                loop.call_soon_threadsafe(finish)
            except RuntimeError:  # the run is over
                return

    def _ask(self, job) -> asyncio.Future:
        loop = asyncio.get_running_loop()
        future = loop.create_future()
        self._jobs.put((job, loop, future))
        return future

    async def _refresh(self, frame: Frame) -> None:
        started = time.perf_counter()
        table = parse_table(await self._ask(lambda reader: reader.read(frame, f"w{next(self._ids)}")))
        self.read_ms = (time.perf_counter() - started) * 1000
        self.put(table)

    async def wait_for(self, seq: int, width: int, height: int, timeout: float = 0.3) -> ElementTable | None:
        t = self.latest
        if t is not None and t.frame_seq >= seq and t.fits(width, height):
            return t
        frame = next((f for f in reversed(self.ring.latest(8)) if f.seq >= seq), None) or self.ring.newest()
        if frame is None or (frame.width, frame.height) != (width, height):
            return None
        if self._pending is None or self._pending.done():
            self._pending = asyncio.ensure_future(self._refresh(frame))
        done, _ = await asyncio.wait({self._pending}, timeout=max(timeout, READ_TIMEOUT_S))
        if not done or self._pending.exception() is not None:
            # An old table could point at what is no longer there.
            return None
        return self.for_frame(width, height)

    async def locate(self, cmd, focus: bool) -> tuple[float, float, bool]:
        args = cmd.args
        async with asyncio.timeout(2.0):
            return await self._ask(lambda reader: reader.locate(args["table"], args["el"], args["element"], focus))
