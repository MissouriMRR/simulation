"""The menu bar and its menus drawn in the theme's colors, for a drawn theme (see theme.py). Windows draws its own menu
bar and menus light whatever the theme, with a light frame line; these are Tk widgets, and a menu opens in a window of
its own with no frame line at all.

MenuBar and DropMenu take the calls the window makes on tk.Menu (add_cascade; add_command, add_checkbutton,
add_separator), so the menus are built the same way for both; PopupMenu, a right-click menu, also takes tk_popup.
"""
from __future__ import annotations

import tkinter as tk
from typing import Callable

from ..simulator import embed
from . import colors, theme

CHECK = "✓"


class DropMenu:
    """A menu's entries, each {"type": "command" | "checkbutton" | "separator", "label", "command", "variable",
    "state"}; an entry whose state is "disabled" is shown grayed out and cannot be chosen."""

    def __init__(self) -> None:
        self.entries: list[dict] = []

    def add_command(self, label: str, command: Callable[[], object], state: str = "normal") -> None:
        self.entries.append({"type": "command", "label": label, "command": command, "state": state})

    def add_checkbutton(self, label: str, variable: tk.BooleanVar, command: Callable[[], object]) -> None:
        self.entries.append({"type": "checkbutton", "label": label, "variable": variable, "command": command})

    def add_separator(self) -> None:
        self.entries.append({"type": "separator"})

    def invoke(self, label: str) -> None:
        """Do what the entry `label` does; a check entry is checked or unchecked first, as on a tk.Menu."""
        _do(next(e for e in self.entries if e.get("label") == label))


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
        title = self.titles[label]
        top = self.popup = _menu_window(self, self.menus[label].entries, self.font, self.px, self.choose)
        top.geometry(f"+{title.winfo_rootx()}+{title.winfo_rooty() + title.winfo_height()}")
        _open(top, self._pressed, self.close)
        top.bind("<Motion>", self._moved)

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
        _do(entry)

    def close(self) -> None:
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None
        if self.shown is not None:
            self._light(self.shown, False)
            self.shown = None


class PopupMenu(DropMenu):
    """A right-click menu drawn in the theme's colors, opened at a point of the screen by tk_popup as a tk.Menu is. A
    press outside it or Esc closes it, as does choosing an entry. The entry under the pointer gets a faint white
    outline."""

    def __init__(self, parent: tk.Misc, font, px: Callable[[float], int]) -> None:
        super().__init__()
        self.parent, self.font, self.px = parent, font, px
        self.popup: tk.Toplevel | None = None

    def tk_popup(self, x: int, y: int) -> None:
        """Open the menu with its top left corner at the screen point (x, y), moved in to stay on the screen."""
        self.close()
        outline = theme.mix(colors.SELECTION, colors.SELECTION_TEXT, 0.45)
        top = self.popup = _menu_window(self.parent, self.entries, self.font, self.px, self.choose, outline)
        top.update_idletasks()
        x = max(0, min(x, top.winfo_screenwidth() - top.winfo_reqwidth()))
        y = max(0, min(y, top.winfo_screenheight() - top.winfo_reqheight()))
        top.geometry(f"+{x}+{y}")
        _open(top, self._pressed, self.close)

    def _pressed(self, event: tk.Event) -> None:
        top = self.popup
        if top is not None and not (top.winfo_rootx() <= event.x_root < top.winfo_rootx() + top.winfo_width()
                                    and top.winfo_rooty() <= event.y_root < top.winfo_rooty() + top.winfo_height()):
            self.close()

    def choose(self, entry: dict) -> None:
        """The entry was clicked: close the menu, then do what it does."""
        self.close()
        _do(entry)

    def close(self) -> None:
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None


def _menu_window(parent: tk.Misc, entries: list[dict], font, px: Callable[[float], int],
                 choose: Callable[[dict], None], outline: str | None = None) -> tk.Toplevel:
    """A menu's window, not yet placed: a row per entry (a disabled one grayed out, not lit nor chosen) and a line per
    separator. With an `outline` color, the lit row is outlined in it."""
    top = tk.Toplevel(parent, background=colors.SURFACE)
    top.overrideredirect(True)
    for entry in entries:
        if entry["type"] == "separator":
            tk.Frame(top, height=1, background=colors.BORDER).pack(fill="x", padx=px(8), pady=px(4))
            continue
        row = tk.Frame(top, background=colors.SURFACE, highlightthickness=1 if outline else 0,
                       highlightbackground=colors.SURFACE)
        row.pack(fill="x")
        checked = entry["type"] == "checkbutton" and entry["variable"].get()
        parts = [tk.Label(row, text=CHECK if checked else "", width=2, font=font, padx=px(6), pady=px(4)),
                 tk.Label(row, text=entry["label"], anchor="w", font=font, padx=px(6), pady=px(4))]
        parts[1].pack(side="right", fill="x", expand=True, padx=(0, px(24)))
        parts[0].pack(side="left")
        if entry.get("state") == "disabled":
            for widget in [row] + parts:
                widget.configure(background=colors.SURFACE)
            for part in parts:
                part.configure(foreground=colors.MUTED)
            continue
        for widget in [row] + parts:
            widget.bind("<Enter>", lambda _e, r=row: _paint_row(r, True, outline))
            widget.bind("<Leave>", lambda _e, r=row: _paint_row(r, False, outline))
            widget.bind("<ButtonRelease-1>", lambda _e, chosen=entry: choose(chosen))
        _paint_row(row, False)
    return top


def _open(top: tk.Toplevel, pressed: Callable[[tk.Event], None], close: Callable[[], None]) -> None:
    """Show the placed menu window with no frame line, taking every press so that one outside it closes it."""
    top.update_idletasks()
    embed.no_border(int(top.wm_frame(), 16))
    top.bind("<ButtonPress>", pressed)
    top.bind("<Escape>", lambda _e: close())
    try:
        top.grab_set()
    except tk.TclError:
        pass  # (the window is hidden) the menu still works
    top.focus_force()


def _paint_row(row: tk.Frame, lit: bool, outline: str | None = None) -> None:
    back, fore = (colors.SELECTION, colors.SELECTION_TEXT) if lit else (colors.SURFACE, colors.TEXT)
    row.configure(background=back)
    if outline:
        row.configure(highlightbackground=outline if lit else colors.SURFACE)
    for part in row.winfo_children():
        part.configure(background=back, foreground=fore)


def _do(entry: dict) -> None:
    """What choosing the entry does; a check entry is checked or unchecked first, as on a tk.Menu."""
    if entry["type"] == "checkbutton":
        entry["variable"].set(not entry["variable"].get())
    entry["command"]()
