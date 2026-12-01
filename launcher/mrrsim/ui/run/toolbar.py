"""The toolbar under the menu: Run, Run IARC and Stop on the left, Run doctor and Kill Unreal on the right. It is fixed
(not a panel), so the buttons stay in reach whatever the panels show."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk


class Toolbar(ttk.Frame):
    def __init__(self, parent: tk.Misc, app, controller) -> None:
        super().__init__(parent, padding=(app.px(8), app.px(6)))
        px = app.px
        self.run_button = ttk.Button(self, text="Run", command=controller.run, style="Accent.TButton")
        self.run_button.pack(side="left")
        self.iarc_button = ttk.Button(self, text="Run IARC", command=controller.run_iarc, style="Tool.TButton")
        self.iarc_button.pack(side="left", padx=(px(8), 0))
        self.stop_button = ttk.Button(self, text="Stop", command=controller.stop, style="Tool.TButton")
        self.stop_button.pack(side="left", padx=(px(8), 0))
        self.kill_button = ttk.Button(self, text="Kill Unreal", command=controller.kill, style="Danger.TButton")
        self.kill_button.pack(side="right")
        self.check_button = ttk.Button(self, text="Run doctor", command=controller.check, style="Tool.TButton")
        self.check_button.pack(side="right", padx=(0, px(8)))

    def set_running(self, running: bool) -> None:
        """While something runs, the buttons that start things are off and Stop is on (Kill Unreal always works)."""
        for button in (self.run_button, self.iarc_button, self.check_button):
            button.state(["disabled"] if running else ["!disabled"])
        self.stop_button.state(["!disabled"] if running else ["disabled"])
