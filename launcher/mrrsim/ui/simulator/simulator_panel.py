"""The Simulator panel: Unreal's window inside this window, with the camera keys (view.py).

While a windowed run is going, the panel holds Unreal's own window. Starting a run starts the watching, the window ends
it. Closing the panel only hides it: Unreal stays inside and keeps running, and the panel opens again when the next
run's simulator arrives."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from ..common import colors
from .view import SimulatorView

PANEL = "simulator"  # this panel's id in the dock


class SimulatorPanel(ttk.Frame):
    """The Simulator panel: the view Unreal's window is moved into, and a note while there is none."""

    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent)
        self.app = app
        self.view = SimulatorView(self)
        self.view.pack(fill="both", expand=True)
        self.note = tk.Label(self.view, background=colors.SIM_BACKGROUND, foreground=colors.SIM_NOTE, font=app.font,
                             justify="center", text="The simulator appears here while a run is going.\n"
                                                    "(Run settings: \"Show the simulator inside this window\")")
        self.note.place(relx=0.5, rely=0.5, anchor="center")

    def dock_changed(self) -> None:
        """The panels moved, closed or switched: refit the simulator."""
        self.view.resize()

    def watch(self, wanted: Callable[[], bool], on_attached: Callable[[], None]) -> None:
        """After a run starts: wait for Unreal's window (while `wanted()`), then move it into this panel and call
        `on_attached`. Does nothing when Unreal is not set to run in a window."""
        if self.app.cfg.unreal.windowed:
            self.view.watch(self.app.cfg.unreal.exe.name, wanted, lambda: self._attached(on_attached))

    def _attached(self, on_attached: Callable[[], None]) -> None:
        """Unreal's window is in the panel: show the panel (opening it again if it was closed)."""
        self.note.place_forget()
        self.app.dock.show(PANEL)
        on_attached()

    def release(self) -> None:
        """Give Unreal's window back (it is about to close, or the run is over) and show the note again."""
        self.view.release()
        self.note.place(relx=0.5, rely=0.5, anchor="center")
