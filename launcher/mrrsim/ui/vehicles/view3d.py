"""The 3D view of the Vehicle window: the vehicle's wireframe model (model3d.py) on a canvas. Dragging turns it, the
scroll wheel zooms, and a click picks the part under the pointer."""
from __future__ import annotations

import tkinter as tk
from typing import Callable

from ..common import colors
from . import model3d

DRAG_PX = 4          # a press that moves less than this is a click
PICK_PX = 10         # how near a click must be to a part's lines to pick it
GRID_M, GRID_LINES = 0.25, 9  # the floor under the vehicle: its spacing and how many lines each way


def part_color(family: str) -> str:
    """The color of a family of parts (model3d.family), read when drawing so the theme in use applies."""
    return {"frame": colors.PART_FRAME, "rotor": colors.PART_ROTOR, "camera": colors.PART_CAMERA,
            "ranging": colors.PART_RANGING, "navigation": colors.PART_NAVIGATION, "power": colors.PART_POWER,
            "moving": colors.PART_MOVING}[family]


class ModelView(tk.Canvas):
    """`show` the parts of a design and the selected one; `on_pick(key)` is called with the part clicked."""

    def __init__(self, parent: tk.Misc, px: Callable[[float], int], on_pick: Callable[[model3d.Key], None]) -> None:
        super().__init__(parent, background=colors.SURFACE, highlightthickness=0, borderwidth=0)
        self.px, self.on_pick = px, on_pick
        self.camera = model3d.Camera()
        self.parts: list[model3d.Part] = []
        self.selected: model3d.Key | None = None
        self._press: tuple[int, int] | None = None
        self._dragged = False
        self._fitted = False  # framed once per design: edits keep the view where it is
        self.bind("<Configure>", lambda _e: self.redraw())
        self.bind("<ButtonPress-1>", self._pressed)
        self.bind("<B1-Motion>", self._dragging)
        self.bind("<ButtonRelease-1>", self._released)
        self.bind("<Enter>", lambda _e: self.bind_all("<MouseWheel>", self._wheel))
        self.bind("<Leave>", lambda _e: self.unbind_all("<MouseWheel>"))

    def show(self, doc: dict | None, selected: model3d.Key | None, refit: bool = False) -> None:
        """Draw this design (None: nothing) with `selected` highlighted; `refit` frames it anew (another design)."""
        self.parts = model3d.parts(doc) if doc is not None else []
        self.selected = selected
        if refit or not self._fitted:
            self.camera = model3d.Camera()
            self.camera.fit(self.parts)
            self._fitted = doc is not None
        self.redraw()

    def select(self, selected: model3d.Key | None) -> None:
        self.selected = selected
        self.redraw()

    def _size(self) -> tuple[int, int]:
        return max(self.winfo_width(), 1), max(self.winfo_height(), 1)

    def redraw(self) -> None:
        self.delete("model")
        width, height = self._size()
        self._floor(width, height)
        chosen = []
        for part in self.parts:
            if part.key == self.selected:
                chosen.append(part)  # drawn last, so on top
            else:
                self._draw(part, part_color(part.family) if part.enabled else colors.MUTED, 1, width, height)
        for part in chosen:
            self._draw(part, colors.SELECTION, 3, width, height)

    def _draw(self, part: model3d.Part, color: str, line_width: int, width: int, height: int) -> None:
        for a, b in part.segments:
            pa, pb = self.camera.project(a, width, height), self.camera.project(b, width, height)
            if pa is not None and pb is not None:
                self.create_line(*pa, *pb, fill=color, width=self.px(line_width), tags=("model", "part"))

    def _floor(self, width: int, height: int) -> None:
        """A grid at the level of the vehicle's lowest point, so up and down read at a glance."""
        points = [p for part in self.parts for segment in part.segments for p in segment if part.key[0] != "sensors"]
        level = max((p[2] for p in points), default=0.0)
        cx, cy = self.camera.target[0], self.camera.target[1]
        half = GRID_M * (GRID_LINES // 2)
        for k in range(GRID_LINES):
            offset = -half + k * GRID_M
            for a, b in (((cx + offset, cy - half, level), (cx + offset, cy + half, level)),
                         ((cx - half, cy + offset, level), (cx + half, cy + offset, level))):
                pa, pb = self.camera.project(a, width, height), self.camera.project(b, width, height)
                if pa is not None and pb is not None:
                    self.create_line(*pa, *pb, fill=colors.BORDER, tags=("model", "floor"))

    def part_at(self, x: float, y: float) -> model3d.Key | None:
        """The part under the view's point (x, y), if any."""
        width, height = self._size()
        return model3d.pick(self.parts, self.camera, width, height, x, y, self.px(PICK_PX))

    def _pressed(self, event) -> None:
        self._press, self._dragged = (event.x, event.y), False

    def _dragging(self, event) -> None:
        if self._press is None:
            return
        dx, dy = event.x - self._press[0], event.y - self._press[1]
        if not self._dragged and max(abs(dx), abs(dy)) < self.px(DRAG_PX):
            return
        self._dragged = True
        self.camera.turn(dx, dy)
        self._press = (event.x, event.y)
        self.redraw()

    def _released(self, event) -> None:
        if self._press is not None and not self._dragged:
            key = self.part_at(event.x, event.y)
            if key is not None:
                self.on_pick(key)
        self._press = None

    def _wheel(self, event) -> str:
        notches = round(event.delta / 120) or (1 if event.delta > 0 else -1)
        self.camera.zoom(notches)
        self.redraw()
        return "break"
