"""The Vehicle window (View > Vehicle): the vehicle designer (vehicle_tab.py) in a window of its own.

It is made with the main window and hidden until it is first opened; closing it only hides it again, so a design with
unsaved changes stays open (closing the main window still asks about them). It belongs to the main window, so it is
always in front of it: as a window of its own, the main window took the front back right after the View menu closed.
It still has its own minimize and maximize buttons and taskbar button.
"""
from __future__ import annotations

from typing import Callable

import tkinter as tk

from ...designs import vehicle_design as vd
from ..simulator import embed
from .vehicle_tab import VehiclesTab

SIZE_SHARE = 0.85  # it opens at this share of the main window's starting width and height


class VehicleWindow(tk.Toplevel):
    def __init__(self, app, library: vd.Library, start_size: tuple[int, int],
                 on_selection_changed: Callable[[], None]) -> None:
        super().__init__(app.root)
        self.withdraw()
        self.app = app
        self.title("Vehicle")
        self.protocol("WM_DELETE_WINDOW", self.withdraw)
        self._placed = False
        self.designer = VehiclesTab(self, app, library, on_selection_changed=on_selection_changed)
        self.designer.pack(fill="both", expand=True)
        self._start = tuple(min(int(n * SIZE_SHARE), room) for n, room in zip(start_size, app._room()))

    def show(self) -> None:
        """Open the window, or bring it to the front if it is open."""
        if not self._placed:
            self._placed = True
            self.geometry("{}x{}".format(*self._start))
        self.deiconify()
        self.app.dark_title_bar(self)
        self.update_idletasks()
        embed.keep_in_front_of(int(self.wm_frame(), 16), int(self.app.root.wm_frame(), 16))
        self.lift()
        self.focus_force()
