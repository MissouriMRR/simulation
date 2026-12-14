"""Panels with a tab strip on top, drawn like the main window's dock (ui/dock/dock.py builds its tabs on PanelTab).
A `Panel` is fixed in place: its tabs only switch what its body shows."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from . import colors


class PanelTab(tk.Frame):
    """A tab of a strip: a line along the top when active, then the title."""

    def __init__(self, strip: tk.Misc, title: str, font, px: Callable[[float], int]) -> None:
        super().__init__(strip, background=colors.TAB_STRIP)
        self.mark = tk.Frame(self, height=px(2), background=colors.TAB_STRIP)
        self.mark.pack(side="top", fill="x")
        self.title = tk.Label(self, text=title, font=font, padx=px(10), pady=px(3), background=colors.TAB_STRIP)
        self.title.pack(side="left")

    def style(self, active: bool) -> None:
        back = colors.SURFACE if active else colors.TAB_STRIP
        for widget in [self] + [w for w in self.winfo_children() if w is not self.mark]:
            widget.configure(background=back)
        self.title.configure(foreground=colors.TEXT if active else colors.MUTED)
        self.mark.configure(background=colors.TAB_MARK if active else back)


class Panel(tk.Frame):
    """The tab strip above the body. `add` a page (made as a child of `body`) under a title; clicking a tab shows its
    page."""

    def __init__(self, parent: tk.Misc, font, px: Callable[[float], int]) -> None:
        super().__init__(parent, background=colors.TAB_STRIP)
        self.font, self.px = font, px
        self.strip = tk.Frame(self, background=colors.TAB_STRIP)
        self.strip.pack(side="top", fill="x")
        self.body = ttk.Frame(self)
        self.body.pack(side="top", fill="both", expand=True)
        self.tabs: dict[str, PanelTab] = {}
        self.pages: dict[str, tk.Widget] = {}
        self.active: str | None = None

    def add(self, title: str, page: tk.Widget) -> None:
        tab = self.tabs[title] = PanelTab(self.strip, title, self.font, self.px)
        tab.pack(side="left")
        for widget in (tab, tab.mark, tab.title):
            widget.bind("<ButtonPress-1>", lambda _e, t=title: self.show(t))
        self.pages[title] = page
        if self.active is None:
            self.show(title)
        else:
            tab.style(False)

    def show(self, title: str) -> None:
        if self.active is not None:
            self.pages[self.active].pack_forget()
        self.active = title
        self.pages[title].pack(fill="both", expand=True)
        for name, tab in self.tabs.items():
            tab.style(name == title)

    def set_title(self, title: str, text: str) -> None:
        """What the tab `title` shows (it keeps its name in `tabs` and `pages`)."""
        self.tabs[title].title.configure(text=text)
