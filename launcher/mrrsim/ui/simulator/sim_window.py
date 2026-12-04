"""The command line's simulator window: `mrrsim run` and `mrrsim up` show Unreal inside a plain window of ours

The window lives in a thread of its own while the launcher runs the session in the main thread; every Tk call is made
in that thread.
"""
from __future__ import annotations

import threading
import tkinter as tk
from typing import Callable

from ...core import paths
from ...core.config import Config
from .view import SimulatorView

CHECK_MS = 200  # how often the window looks whether the run is over


class SimWindow:
    """`open()` when the run starts, `close()` when it is over (the window waits for Unreal's window meanwhile)."""

    def __init__(self, cfg: Config, fullscreen: bool, on_close: Callable[[], None]) -> None:
        self.cfg, self.fullscreen, self.on_close = cfg, fullscreen, on_close
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._run, name="simulator-window", daemon=True)

    def open(self) -> None:
        self._thread.start()

    def close(self) -> None:
        self._over.set()
        self._thread.join(timeout=10)

    def _run(self) -> None:
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # Unreal's pixels
        except (OSError, AttributeError):
            pass
        root = tk.Tk()
        root.withdraw()
        root.title("MRRSimulator")
        icon = paths.app_icon()
        if icon.is_file():
            try:
                root.iconbitmap(default=str(icon))
            except tk.TclError:
                pass  # the window works without its icon
        view = SimulatorView(root)
        view.configure(width=self.cfg.unreal.width, height=self.cfg.unreal.height)
        view.pack(fill="both", expand=True)
        if self.fullscreen:
            root.attributes("-fullscreen", True)
        root.protocol("WM_DELETE_WINDOW", lambda: self._closed_by_hand(root))
        view.watch(self.cfg.unreal.exe.name, lambda: not self._over.is_set(), root.deiconify)

        def check() -> None:
            if self._over.is_set():
                view.release()
                root.destroy()
            else:
                root.after(CHECK_MS, check)

        root.after(CHECK_MS, check)
        root.mainloop()
        del view, root, check  # Tk's objects are freed in this thread: Tcl aborts the process if another thread does

    def _closed_by_hand(self, root: tk.Tk) -> None:
        """The window goes away now, and Unreal with it, while `on_close` stops the run."""
        root.withdraw()
        self.on_close()
