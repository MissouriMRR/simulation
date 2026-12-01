"""The menu bar and its menus drawn in the theme's colors, for a drawn theme (see theme.py). Windows draws its own menu
bar and menus light whatever the theme, with a light frame line; these are Tk widgets, and a menu opens in a window of
its own with no frame line at all.

MenuBar and DropMenu take the calls the window makes on tk.Menu (add_cascade; add_command, add_checkbutton,
add_separator), so the menus are built the same way for both.
"""
from __future__ import annotations

import tkinter as tk
from typing import Callable

from ..simulator import embed
from . import colors, theme

CHECK = "✓"


class DropMenu:
    """A menu's entries, each {"type": "command" | "checkbutton" | "separator", "label", "command", "variable"}."""

    def __init__(self) -> None:
        self.entries: list[dict] = []

    def add_command(self, label: str, command: Callable[[], object]) -> None:
        self.entries.append({"type": "command", "label": label, "command": command})

    def add_checkbutton(self, label: str, variable: tk.BooleanVar, command: Callable[[], object]) -> None:
        self.entries.append({"type": "checkbutton", "label": label, "variable": variable, "command": command})

    def add_separator(self) -> None:
        self.entries.append({"type": "separator"})

    def invoke(self, label: str) -> None:
        """Do what the entry `label` does; a check entry is checked or unchecked first, as on a tk.Menu."""
        entry = next(e for e in self.entries if e.get("label") == label)
        if entry["type"] == "checkbutton":
            entry["variable"].set(not entry["variable"].get())
        entry["command"]()


class MenuBar(tk.Frame):
    """The menus' titles in a row. Pressing one opens its menu below it; a press outside, Esc, or choosing an entry
    closes it, and while one is open, pointing at another title opens that one."""

    def __init__(self, parent: tk.Misc, font, px: Callable[[float], int]) -> None:
        super().__init__(parent, background=colors.WINDOW)
        self.font, self.px = font, px
        self.menus: dict[str, DropMenu] = {}
        self.titles: dict[str, tk.Label] = {}
        self.popup: tk.Toplevel | None = None  # the open menu's window
        self.shown: str | None = None           # the title of the open menu
        self.hover = theme.mix(colors.WINDOW, colors.TEXT, 0.15)

    def add_cascade(self, label: str, menu: DropMenu) -> None:
        title = tk.Label(self, text=label, font=self.font, background=colors.WINDOW, foreground=colors.TEXT,
                         padx=self.px(10), pady=self.px(3))
        title.pack(side="left")
        title.bind("<Enter>", lambda _e: self._light(label, True))
        title.bind("<Leave>", lambda _e: self._light(label, label == self.shown))
        title.bind("<ButtonPress-1>", lambda _e: self.open(label))
        self.menus[label], self.titles[label] = menu, title

    def _light(self, label: str, on: bool) -> None:
        self.titles[label].configure(background=self.hover if on else colors.WINDOW)

    def _title_at(self, x: int, y: int) -> str | None:
        """The title under this screen point, if any."""
        under = self.winfo_containing(x, y)
        return next((label for label, title in self.titles.items() if title is under), None)

    def open(self, label: str) -> None:
        """Open the menu `label` (closing the one that is open); an empty menu opens nothing."""
        self.close()
        if not self.menus[label].entries:
            return
        self.shown = label
        self._light(label, True)
        title, px = self.titles[label], self.px
        top = self.popup = tk.Toplevel(self, background=colors.SURFACE)
        top.overrideredirect(True)
        for entry in self.menus[label].entries:
            if entry["type"] == "separator":
                tk.Frame(top, height=1, background=colors.BORDER).pack(fill="x", padx=px(8), pady=px(4))
                continue
            row = tk.Frame(top, background=colors.SURFACE)
            row.pack(fill="x")
            checked = entry["type"] == "checkbutton" and entry["variable"].get()
            parts = [tk.Label(row, text=CHECK if checked else "", width=2, font=self.font, padx=px(6), pady=px(4)),
                     tk.Label(row, text=entry["label"], anchor="w", font=self.font, padx=px(6), pady=px(4))]
            parts[1].pack(side="right", fill="x", expand=True, padx=(0, px(24)))
            parts[0].pack(side="left")
            for widget in [row] + parts:
                widget.bind("<Enter>", lambda _e, r=row: self._paint_row(r, True))
                widget.bind("<Leave>", lambda _e, r=row: self._paint_row(r, False))
                widget.bind("<ButtonRelease-1>", lambda _e, chosen=entry: self.choose(chosen))
            self._paint_row(row, False)
        top.geometry(f"+{title.winfo_rootx()}+{title.winfo_rooty() + title.winfo_height()}")
        top.update_idletasks()
        embed.no_border(int(top.wm_frame(), 16))
        top.bind("<ButtonPress>", self._pressed)
        top.bind("<Motion>", self._moved)
        top.bind("<Escape>", lambda _e: self.close())
        try:
            top.grab_set()  # every press comes here, so one outside the menu closes it
        except tk.TclError:
            pass  # (the window is hidden) the menu still works
        top.focus_force()

    @staticmethod
    def _paint_row(row: tk.Frame, lit: bool) -> None:
        back, fore = (colors.SELECTION, colors.SELECTION_TEXT) if lit else (colors.SURFACE, colors.TEXT)
        row.configure(background=back)
        for part in row.winfo_children():
            part.configure(background=back, foreground=fore)

    def _pressed(self, event: tk.Event) -> None:
        """A press while a menu is open: outside it, the menu closes, and a press on another title opens that one."""
        top = self.popup
        if top is None or (top.winfo_rootx() <= event.x_root < top.winfo_rootx() + top.winfo_width()
                           and top.winfo_rooty() <= event.y_root < top.winfo_rooty() + top.winfo_height()):
            return
        was, label = self.shown, self._title_at(event.x_root, event.y_root)
        self.close()
        if label is not None and label != was:
            self.open(label)

    def _moved(self, event: tk.Event) -> None:
        label = self._title_at(event.x_root, event.y_root)
        if label is not None and label != self.shown and self.menus[label].entries:
            self.open(label)

    def choose(self, entry: dict) -> None:
        """The entry was clicked: close the menu, then do what it does."""
        self.close()
        if entry["type"] == "checkbutton":
            entry["variable"].set(not entry["variable"].get())
        entry["command"]()

    def close(self) -> None:
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None
        if self.shown is not None:
            self._light(self.shown, False)
            self.shown = None
