"""The Parts panel of the Vehicle window: a tile for every kind of part, like a content browser. Each tile shows a
minimalist icon of the part (its 3D shape, model3d.icon) above its name; the tiles wrap to the panel's width."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from ...designs import vehicle_schema as vs
from ..common import colors
from . import model3d
from .view3d import part_color

TILE, ICON = 108, 56  # a tile's width and its icon's size (before the screen's scaling)


class PartsGrid(ttk.Frame):
    """`on_add(bt)` adds a part (a tile double-clicked); `on_drag(bt, event, phase)` follows a tile being dragged,
    phase "start", "move" or "end"."""

    def __init__(self, parent: tk.Misc, px: Callable[[float], int], font,
                 on_add: Callable[[vs.BlockType], None],
                 on_drag: Callable[[vs.BlockType, tk.Event, str], None]) -> None:
        super().__init__(parent)
        self.px = px
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=colors.SURFACE, highlightthickness=0, borderwidth=0, height=px(100))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, command=self.canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.canvas.configure(yscrollcommand=scroll.set)
        self.tiles: dict[vs.BlockType, tk.Frame] = {}
        self.selected: vs.BlockType | None = None
        for _group, types in vs.palette():
            for bt in types:
                self.tiles[bt] = self._tile(bt, font, on_add, on_drag)
        self.canvas.bind("<Configure>", lambda e: self._lay_out(e.width, e.height))
        self.canvas.bind("<MouseWheel>", self._wheel)

    def _tile(self, bt: vs.BlockType, font, on_add, on_drag) -> tk.Frame:
        px = self.px
        tile = tk.Frame(self.canvas, background=colors.SURFACE, highlightthickness=px(1),
                        highlightbackground=colors.SURFACE, width=px(TILE), height=px(TILE))
        tile.pack_propagate(False)
        drawing = tk.Canvas(tile, width=px(ICON), height=px(ICON), background=colors.SURFACE, highlightthickness=0)
        drawing.pack(pady=(px(6), px(2)))
        color = part_color(model3d.family(bt.section, bt.type))
        for line in model3d.icon(bt.section, bt.type, px(ICON)):
            drawing.create_line(*line, fill=color, width=px(2), capstyle="round")
        label = tk.Label(tile, text=bt.title, font=font, background=colors.SURFACE, foreground=colors.TEXT,
                         wraplength=px(TILE - 8), justify="center")
        label.pack()
        for widget in (tile, drawing, label):
            widget.bind("<ButtonPress-1>", lambda e, b=bt: (self.select(b), on_drag(b, e, "start")))
            widget.bind("<B1-Motion>", lambda e, b=bt: on_drag(b, e, "move"))
            widget.bind("<ButtonRelease-1>", lambda e, b=bt: on_drag(b, e, "end"))
            widget.bind("<Double-1>", lambda _e, b=bt: on_add(b))
            widget.bind("<MouseWheel>", self._wheel)
        return tile

    def _lay_out(self, width: int, height: int) -> None:
        """As many tiles in a row as fit; the rest wrap, and the panel scrolls."""
        self.canvas.delete("tile")
        size, gap = self.px(TILE), self.px(6)
        per_row = max(1, (width - gap) // (size + gap))
        for index, tile in enumerate(self.tiles.values()):
            x, y = gap + (index % per_row) * (size + gap), gap + (index // per_row) * (size + gap)
            self.canvas.create_window(x, y, window=tile, anchor="nw", tags=("tile",))
        rows = (len(self.tiles) + per_row - 1) // per_row
        # never shorter than the view: a shorter region lets the wheel shift tiles that all fit
        self.canvas.configure(scrollregion=(0, 0, width, max(gap + rows * (size + gap), height)))

    def _wheel(self, event: tk.Event) -> None:
        """A step per notch, and at least one for a touchpad (it reports less than a notch at a time)."""
        if event.delta:
            steps = int(-event.delta / 120)
            self.canvas.yview_scroll(steps or (-1 if event.delta > 0 else 1), "units")

    def select(self, bt: vs.BlockType | None) -> None:
        """Mark the tile of `bt` (pressed last)."""
        self.selected = bt
        for kind, tile in self.tiles.items():
            tile.configure(highlightbackground=colors.SELECTION if kind is bt else colors.SURFACE)
