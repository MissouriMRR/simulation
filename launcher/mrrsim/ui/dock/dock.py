"""The dock: the four areas of the window, their tab strips, closing, reopening and dragging tabs between areas.

Every panel is made once, as a child of the window, and never made again. Showing it in an area is
`pack(in_=area.body)` and `lift()`; moving it to another area packs it there instead. The widget, and its native
window, stay the same, so the simulator moved into the Simulator panel goes wherever that panel goes.

Left, middle and right sit in a horizontal split; center and bottom share the middle in a vertical one. An area with no
tab leaves its split and comes back when a tab is dropped on its edge of the window. An area's size is its requested
width (or height), so a split that is rebuilt keeps it; the center takes whatever is left.
"""
from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from tkinter import ttk
from typing import Callable

from ..common import colors
from ..simulator import embed
from . import model

DRAG_PX = 8         # how far a tab is pulled before it is being dragged (a shorter pull is a click)
EDGE_PX = 40        # how wide the drop target at the edge of an empty area is
BAR_PX = 3          # how wide the bar showing where a dropped tab will go
INDICATOR_ALPHA = 0.35
HINT_ALPHA = 0.15   # the faint strips that show empty areas while a tab is dragged
CLOSE_MARK = "×"


@dataclass
class Drag:
    panel: str
    x: int
    y: int
    started: bool = False
    target: tuple[str, int] | None = None  # (area, index) the tab would be dropped at


class Tab(tk.Frame):
    """A tab of an area's strip: a line along the top when active, the title, and the close mark."""

    def __init__(self, strip: tk.Misc, dock: "DockManager", spec: model.PanelSpec) -> None:
        super().__init__(strip, background=colors.TAB_STRIP)
        self.panel = spec.id
        self.mark = tk.Frame(self, height=dock.px(2), background=colors.TAB_STRIP)
        self.mark.pack(side="top", fill="x")
        self.title = tk.Label(self, text=spec.title, font=dock.font, padx=dock.px(10), pady=dock.px(3),
                              background=colors.TAB_STRIP)
        self.title.pack(side="left")
        self.close = tk.Label(self, text=CLOSE_MARK, font=dock.font, padx=dock.px(4), background=colors.TAB_STRIP,
                              foreground=colors.MUTED, cursor="hand2")
        self.close.pack(side="left", padx=(0, dock.px(4)))
        for widget in (self, self.mark, self.title):
            widget.bind("<ButtonPress-1>", lambda e: dock.press(self.panel, e))
            widget.bind("<B1-Motion>", dock.motion)
            widget.bind("<ButtonRelease-1>", dock.release)
        self.close.bind("<ButtonRelease-1>", lambda _e: dock.close(self.panel))

    def style(self, active: bool) -> None:
        back = colors.SURFACE if active else colors.TAB_STRIP
        for widget in (self, self.title, self.close):
            widget.configure(background=back)
        self.title.configure(foreground=colors.TEXT if active else colors.MUTED)
        self.mark.configure(background=colors.TAB_MARK if active else back)


class DockArea(tk.Frame):
    """One area: the tab strip above the body the active panel is packed into."""

    def __init__(self, parent: tk.Misc, dock: "DockManager", name: str) -> None:
        super().__init__(parent, background=colors.TAB_STRIP, width=1, height=1)
        self.pack_propagate(False)  # the area's size is its own (see set_size), never its panel's
        self.dock, self.name = dock, name
        self.strip = tk.Frame(self, background=colors.TAB_STRIP)
        self.strip.pack(side="top", fill="x")
        self.body = ttk.Frame(self)
        self.body.pack(side="top", fill="both", expand=True)
        self.tabs: dict[str, Tab] = {}

    def show_tabs(self, panels: list[str], active: str | None) -> None:
        """The strip shows these tabs, `active` highlighted."""
        if list(self.tabs) != panels:
            for tab in self.tabs.values():
                tab.destroy()
            self.tabs = {p: Tab(self.strip, self.dock, self.dock.specs[p]) for p in panels}
            for tab in self.tabs.values():
                tab.pack(side="left")
        for panel, tab in self.tabs.items():
            tab.style(panel == active)

    def set_size(self, size: int) -> None:
        if self.name in ("left", "right"):
            self.configure(width=max(size, 1))
        elif self.name == "bottom":
            self.configure(height=max(size, 1))


def _rect(widget: tk.Misc) -> tuple[int, int, int, int]:
    return widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height()


def _inside(x: int, y: int, rect: tuple[int, int, int, int]) -> bool:
    return rect[0] <= x < rect[0] + rect[2] and rect[1] <= y < rect[1] + rect[3]


class DockManager:
    """The areas and the panels in them. `layout` is the model; every change goes through it, then `apply` makes the
    widgets match and `on_change` is called (the window saves the layout and tells the Simulator panel)."""

    def __init__(self, parent: tk.Misc, specs: list[model.PanelSpec], layout: model.Layout, *, px: Callable[[float], int],
                 font, default: Callable[[], model.Layout], on_change: Callable[[], None]) -> None:
        self.root = parent.winfo_toplevel()
        self.specs = {s.id: s for s in specs}
        self.layout = layout
        self.px, self.font = px, font
        self._default, self.on_change = default, on_change
        self.panels: dict[str, tk.Widget] = {}
        self.view_vars: dict[str, tk.BooleanVar] = {}
        self.outer = ttk.PanedWindow(parent, orient="horizontal")
        self.left = DockArea(self.outer, self, "left")
        self.middle = ttk.PanedWindow(self.outer, orient="vertical")
        self.right = DockArea(self.outer, self, "right")
        self.center = DockArea(self.middle, self, "center")
        self.bottom = DockArea(self.middle, self, "bottom")
        self.areas = {"left": self.left, "center": self.center, "right": self.right, "bottom": self.bottom}
        for split in (self.outer, self.middle):  # a sash was dragged: remember the sizes
            split.bind("<ButtonRelease-1>", lambda _e: self.root.after_idle(self._record_sizes), add="+")
        self._drag: Drag | None = None
        self._indicator: tk.Toplevel | None = None
        self._hints: list[tk.Toplevel] = []

    # ------------------------------------------------------------------------------------------------ panels
    def attach(self, panel: str, widget: tk.Widget) -> None:
        """The widget of a panel (a child of the window, made by its owner)."""
        self.panels[panel] = widget

    def apply(self) -> None:
        """Make the areas, tabs and panels match the layout."""
        for name, area in self.areas.items():
            state = self.layout.areas[name]
            area.show_tabs(state.panels, state.active)
        for panel, widget in self.panels.items():
            where = self.layout.area_of(panel)
            if where is None or self.layout.areas[where].active != panel:
                widget.pack_forget()
                continue
            body = self.areas[where].body
            if widget.winfo_manager() != "pack" or str(widget.pack_info().get("in")) != str(body):
                widget.pack_forget()
                widget.pack(in_=body, fill="both", expand=True)
            widget.lift()  # above the dock's frames, which may be newer than the panel
        self._place_areas()
        for panel, var in self.view_vars.items():
            var.set(self.layout.area_of(panel) is not None)
        self.on_change()

    def _place_areas(self) -> None:
        """Only areas with tabs are in the splits, in their order; a split is rebuilt only when that changes."""
        def present(name: str) -> bool:
            return bool(self.layout.areas[name].panels)

        for name, area in self.areas.items():
            area.set_size(self.layout.areas[name].size)
        middle = [a for a in (self.center, self.bottom) if present(a.name)]
        outer = ([self.left] if present("left") else []) + ([self.middle] if middle else []) \
            + ([self.right] if present("right") else [])
        self._set_panes(self.middle, middle)
        self._set_panes(self.outer, outer)

    def _set_panes(self, split: ttk.PanedWindow, wanted: list[tk.Widget]) -> None:
        if [str(p) for p in split.panes()] == [str(w) for w in wanted]:
            return
        for pane in split.panes():
            split.forget(pane)
        for widget in wanted:  # center (and the middle column) take what the side areas leave
            split.add(widget, weight=1 if widget in (self.center, self.middle) else 0)

    def _record_sizes(self) -> None:
        """After a sash was dragged: each side area's size as it is now."""
        for name in ("left", "right", "bottom"):
            area = self.areas[name]
            if self.layout.areas[name].panels and area.winfo_ismapped():
                size = area.winfo_height() if name == "bottom" else area.winfo_width()
                self.layout.areas[name].size = size
                area.set_size(size)
        self.on_change()

    # ------------------------------------------------------------------------------------------------ changes
    def _change(self, layout: model.Layout) -> None:
        self.layout = layout
        self.apply()

    def activate(self, panel: str) -> None:
        self._change(model.activate(self.layout, panel))

    def close(self, panel: str) -> None:
        self._change(model.close(self.layout, panel))

    def show(self, panel: str) -> None:
        """Open `panel` if it is closed (where it was last) and make it the active tab of its area."""
        self._change(model.reopen(self.layout, panel, list(self.specs.values())))

    def move(self, panel: str, area: str, index: int | None = None) -> None:
        self._change(model.move(self.layout, panel, area, index))

    def reset(self) -> None:
        """Every panel back where it starts (the window keeps its size and place)."""
        fresh = self._default()
        fresh.geometry, fresh.zoomed = self.layout.geometry, self.layout.zoomed
        self._change(fresh)

    def is_showing(self, panel: str) -> bool:
        """Is `panel` open and the active tab of its area?"""
        return model.is_showing(self.layout, panel)

    def fill_view_menu(self, menu) -> None:
        """The View menu (a tk.Menu, or the drawn one of common/menubar.py): one check per panel (checked while open)
        and Reset layout."""
        for spec in self.specs.values():
            var = self.view_vars[spec.id] = tk.BooleanVar(self.root, value=self.layout.area_of(spec.id) is not None)
            menu.add_checkbutton(label=spec.title, variable=var,
                                 command=lambda p=spec.id, v=var: self.show(p) if v.get() else self.close(p))
        menu.add_separator()
        menu.add_command(label="Reset layout", command=self.reset)

    # ------------------------------------------------------------------------------------------------ dragging
    def press(self, panel: str, event: tk.Event) -> None:
        """A tab was pressed: it becomes active, and may be dragged."""
        self._drag = Drag(panel, event.x_root, event.y_root)
        if not self.is_showing(panel):
            self.activate(panel)

    def motion(self, event: tk.Event) -> None:
        drag = self._drag
        if drag is None:
            return
        if not drag.started:
            if abs(event.x_root - drag.x) < self.px(DRAG_PX) and abs(event.y_root - drag.y) < self.px(DRAG_PX):
                return
            drag.started = True
            self.root.bind("<Escape>", self.cancel_drag)
            self._show_hints()
        found = self.target(event.x_root, event.y_root)
        drag.target = found[:2] if found else None
        self._show_indicator(found[2] if found else None)

    def release(self, _event: tk.Event | None = None) -> None:
        drag = self._drag
        self.cancel_drag()
        if drag is not None and drag.started and drag.target is not None:
            self.move(drag.panel, *drag.target)

    def cancel_drag(self, _event: tk.Event | None = None) -> None:
        self._drag = None
        self.root.unbind("<Escape>")
        self._show_indicator(None)
        for hint in self._hints:
            hint.destroy()
        self._hints = []

    def _empty_targets(self) -> dict[str, tuple[int, int, int, int]]:
        """Where a tab is dropped to bring back an area that has none: a strip along that area's edge."""
        x, y, w, h = _rect(self.outer)
        edge = self.px(EDGE_PX)
        shown = {name for name, state in self.layout.areas.items() if state.panels}
        left = self.left.winfo_rootx() + self.left.winfo_width() if "left" in shown else x
        right = self.right.winfo_rootx() if "right" in shown else x + w
        found = {}
        if "left" not in shown:
            found["left"] = (x, y, edge, h)
        if "right" not in shown:
            found["right"] = (x + w - edge, y, edge, h)
        if "bottom" not in shown:
            found["bottom"] = (left, y + h - edge, right - left, edge)
        if "center" not in shown:
            found["center"] = (left, y, right - left, edge)
        return found

    def target(self, x: int, y: int) -> tuple[str, int, tuple[int, int, int, int]] | None:
        """Where a tab dragged to the screen point (x, y) would go: (area, index, the rectangle to highlight); None
        outside the dock."""
        if not _inside(x, y, _rect(self.outer)):
            return None
        for name, rect in self._empty_targets().items():
            if _inside(x, y, rect):
                return name, 0, rect
        for name, area in self.areas.items():
            panels = self.layout.areas[name].panels
            if not panels or not _inside(x, y, _rect(area)):
                continue
            strip = _rect(area.strip)
            if y >= strip[1] + strip[3]:
                return name, len(panels), _rect(area)  # over the body: the last tab
            tabs = list(area.tabs.values())
            index = next((i for i, t in enumerate(tabs) if x < t.winfo_rootx() + t.winfo_width() // 2), len(tabs))
            edge = tabs[index].winfo_rootx() if index < len(tabs) else tabs[-1].winfo_rootx() + tabs[-1].winfo_width()
            return name, index, (edge - self.px(BAR_PX) // 2, strip[1], self.px(BAR_PX), strip[3])
        return None

    def _overlay(self, rect: tuple[int, int, int, int], alpha: float) -> tk.Toplevel:
        """A see-through rectangle above everything, the simulator included (a Toplevel: a native window covers any
        widget of this one), that the mouse passes through."""
        top = tk.Toplevel(self.root, background=colors.DROP_INDICATOR)
        top.overrideredirect(True)
        try:
            top.attributes("-alpha", alpha, "-topmost", True)
        except tk.TclError:
            pass  # an opaque indicator still shows where the tab goes
        top.geometry("{2}x{3}+{0}+{1}".format(*rect))
        top.update_idletasks()
        embed.click_through(int(top.wm_frame(), 16))
        return top

    def _show_indicator(self, rect: tuple[int, int, int, int] | None) -> None:
        if rect is None:
            if self._indicator is not None:
                self._indicator.destroy()
                self._indicator = None
            return
        if self._indicator is None:
            self._indicator = self._overlay(rect, INDICATOR_ALPHA)
        else:
            self._indicator.geometry("{2}x{3}+{0}+{1}".format(*rect))

    def _show_hints(self) -> None:
        self._hints = [self._overlay(rect, HINT_ALPHA) for rect in self._empty_targets().values()]
