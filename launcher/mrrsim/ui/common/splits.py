"""Dividers between panes that move when the mouse is let go. While one is dragged, a line shows where it will land:
laying out every widget of both panes at each step of the mouse made them lag and jitter."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from . import colors

LINE_PX = 4  # how thick the line showing where a dragged divider will land


def resize_on_release(split: ttk.Panedwindow, px: Callable[[float], int]) -> None:
    """Drag the dividers of `split` as a line; its panes take their new sizes once, on release."""
    horizontal = str(split.cget("orient")) == "horizontal"
    drag: dict = {}

    def pointer(event) -> int:
        return event.x if horizontal else event.y

    def show(pos: int) -> None:
        drag["pos"] = pos
        x, y = split.winfo_rootx(), split.winfo_rooty()
        if horizontal:
            drag["line"].geometry(f"{px(LINE_PX)}x{split.winfo_height()}+{x + pos}+{y}")
        else:
            drag["line"].geometry(f"{split.winfo_width()}x{px(LINE_PX)}+{x}+{y + pos}")

    def press(event):
        sash = split.identify(event.x, event.y)
        if sash == "":
            return None
        sash = int(sash)
        line = tk.Toplevel(split, background=colors.DROP_INDICATOR)
        line.overrideredirect(True)
        line.attributes("-topmost", True)  # above the simulator's native window too
        drag.update(sash=sash, offset=pointer(event) - split.sashpos(sash), line=line)
        show(split.sashpos(sash))
        return "break"  # not ttk's own drag, which resizes the panes at every step

    def motion(event):
        if not drag:
            return None
        size = split.winfo_width() if horizontal else split.winfo_height()
        show(max(0, min(size, pointer(event) - drag["offset"])))
        return "break"

    def release(_event) -> None:
        if drag:
            drag["line"].destroy()
            split.sashpos(drag["sash"], drag["pos"])
            drag.clear()

    split.bind("<Button-1>", press, add="+")
    split.bind("<B1-Motion>", motion, add="+")
    split.bind("<ButtonRelease-1>", release, add="+")
