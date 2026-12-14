"""The layout file: where the panels were and the window's size and position, remembered between launches.

It is Documents\\MRRSimulator\\layout.json (MRRSIM_LAYOUT_FILE changes it, for tests). A file that is missing, damaged
or of another version gives the starting layout, and the next save replaces it.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Callable

from ...core import paths
from . import model

GEOMETRY = re.compile(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$")  # as Tk gives it: "1400x900+50+40", "1400x900+-8+-8"


def layout_file() -> Path:
    override = os.environ.get("MRRSIM_LAYOUT_FILE")
    return Path(override) if override else paths.work_dir() / "layout.json"


def load(specs: list[model.PanelSpec], scale: float = 1.0, active: dict[str, str] | None = None,
         room: tuple[int, int] | None = None) -> model.Layout:
    """The remembered layout, fitted to today's panels and screen; the starting layout when there is none to read."""
    try:
        data = json.loads(layout_file().read_text(encoding="utf-8-sig"))
        return model.reconcile(model.from_json(data), specs, scale, room)
    except (OSError, ValueError):
        return model.default_layout(specs, scale, active)


def save(layout: model.Layout) -> None:
    """Write the layout in one step."""
    target = layout_file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        tmp.write_text(json.dumps(model.to_json(layout), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        pass


def window_geometry(saved: str, room_w: int, room_h: int, visible: Callable[[int, int, int, int], bool]) -> str | None:
    """The geometry to open the window with: the saved size, never bigger than the room on the screen, at the saved
    position while that is still on a monitor (`visible(x, y, w, h)`). None when no usable geometry was saved."""
    match = GEOMETRY.match(saved)
    if not match:
        return None
    w, h, x, y = (int(n) for n in match.groups())
    w, h = min(w, room_w), min(h, room_h)
    if w < 1 or h < 1:
        return None
    return f"{w}x{h}+{x}+{y}" if visible(x, y, w, h) else f"{w}x{h}"
