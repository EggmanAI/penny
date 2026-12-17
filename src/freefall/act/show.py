"""Drawings, pointing and pointer moves as JSON lines, for a program that shows them (Penny).

The command line has no overlay of its own. With `--warm`, every drawing (draw.py), `point` and
real pointer move is printed as `show: {...}` in screen pixels; whoever started the run draws it.
"""

from __future__ import annotations

from typing import Any

from .. import draw
from ..types import Frame
from .mapping import Mapping

POINT_VERBS = {"point_at", "el_point"}


def shows(verb: str) -> bool:
    return verb in draw.ALL_DRAW_VERBS or verb in POINT_VERBS or verb == "skill"


def event(cmd, frame: Frame | None) -> dict[str, Any] | None:
    """What to show for a command, or None when it cannot be placed."""
    a = cmd.args
    if cmd.verb == "skill":  # something the caller does itself
        return {"kind": "skill", "name": a["name"], "args": a["args"]}
    kind = "point" if cmd.verb in POINT_VERBS else draw.base_verb(cmd.verb)
    out: dict[str, Any] = {"kind": kind}
    for key in ("id", "color", "keep", "width", "n", "straight"):
        if key in a:
            out[key] = a[key]
    text = a.get("text") or a.get("label")
    if text:
        out["text"] = draw.strip_links(text)
    if kind in ("clear", "erase") and "x" not in a:
        return out
    if frame is None:
        return None
    place = Mapping.for_frame(frame)

    def at(x, y) -> list[float]:
        return list(place.to_global(x, y))

    def size(w, h) -> list[float]:
        return [round(v, 1) for v in place.scale_delta(w, h)]

    if "element" in a:
        el = a["element"]
        (x, y), (w, h) = at(el["x"], el["y"]), size(el["w"], el["h"])
        out["rect"] = [x, y, w, h]
        out["at"] = [round(x + w / 2, 1), round(y + h / 2, 1)]
    elif kind in ("box", "highlight", "ellipse", "erase"):
        (x, y), (w, h) = at(a["x"], a["y"]), size(a["w"], a["h"])
        out["rect"] = [x, y, w, h]
    elif kind == "circle":
        (x, y), (r, _) = at(a["x"], a["y"]), size(a["r"], a["r"])
        out["rect"] = [x - r, y - r, 2 * r, 2 * r]
    elif kind in ("line", "arrow"):
        out["points"] = [at(a["x1"], a["y1"]), at(a["x2"], a["y2"])]
    elif kind == "stroke":
        out["points"] = [at(x, y) for x, y in a["pts"]]
    elif kind in ("pen", "marker"):
        x, y = a["x"], a["y"]
        points = [at(x, y)]
        for dx, dy in a["moves"]:
            x, y = x + dx, y + dy
            points.append(at(x, y))
        out["points"] = points
    elif "x" in a:
        out["at"] = at(a["x"], a["y"])
    return out


def figure_event(what: str, data: Any, frame: Frame) -> dict[str, Any]:
    """A `figure` block line by line (commands.LineParser.on_figure)."""
    if what == "part":
        return {"kind": "figure_part", "svg": data}
    if what == "end":
        return {"kind": "figure_end"}
    place = Mapping.for_frame(frame)
    if what == "edit":
        out: dict[str, Any] = {"kind": "figure_edit", "id": data["id"], "action": data["action"]}
        for key in ("part", "scale", "title"):
            if key in data:
                out[key] = data[key]
        if all(k in data for k in ("x", "y", "w", "h")):
            x, y = place.to_global(data["x"], data["y"])
            w, h = place.scale_delta(data["w"], data["h"])
            out["rect"] = [x, y, round(w, 1), round(h, 1)]
            out["size"] = [data["w"], data["h"]]
        elif "x" in data and "y" in data:
            x, y = place.to_global(data["x"], data["y"])
            out["at"] = [x, y]
        elif "w" in data and "h" in data:
            w, h = place.scale_delta(data["w"], data["h"])
            out["delta"] = [round(w, 1), round(h, 1)]
            out["size"] = [data["w"], data["h"]]
        return out
    x, y = place.to_global(data["x"], data["y"])
    w, h = place.scale_delta(data["w"], data["h"])
    out = {"kind": "figure", "rect": [x, y, round(w, 1), round(h, 1)], "size": [data["w"], data["h"]],
           "title": data["title"]}
    if "id" in data:
        out["id"] = data["id"]
    return out
