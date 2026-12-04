"""The simulator inside a window: Unreal's own window moved into a frame (embed.py), and the camera keys.

The GUI's Simulator panel and the command line's window both show the simulator with this view.
The scene loader holds the cameras (containers/script/freecam_server.py).
"""
from __future__ import annotations

import time
import tkinter as tk
from typing import Callable

from ..common import colors
from . import embed, freecam

KEEP_SIZE_MS = 1500  # how often the simulator is put back to the view's size (Unreal resizes itself when a vehicle spawns)
FLY_MS = 33          # how often the keys are read and the free camera moves (about 30 times a second)
FREE, CHASE = "free", "chase"  # the scene loader's names of the cameras the view needs to know
VK_W, VK_A, VK_S, VK_D, VK_Q, VK_E, VK_CONTROL, VK_RBUTTON = 0x57, 0x41, 0x53, 0x44, 0x51, 0x45, 0x11, 0x02


class SimulatorView(tk.Frame):
    """The frame Unreal's window is moved into."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, background=colors.SIM_BACKGROUND, highlightthickness=0, borderwidth=0)
        self.embedder: embed.Embedder | None = None
        self._timers: dict[str, str] = {}  # pending timers by name: "poll" (waiting for Unreal), "keep_size", "fly"
        self.link: freecam.Link | None = None
        self.mode = CHASE
        self.camera: freecam.CameraPose | None = None  # where the free camera is (from the scene loader, then flown)
        self.speed = freecam.SPEED_M_S
        self._look_from: tuple[int, int] | None = None  # where the cursor is held while the right button turns the view
        self._last_tick = 0.0
        self.bind("<Configure>", lambda _e: self.resize())
        self.bind("<ButtonPress>", lambda _e: self.focus_force())  # clicked: the camera keys are on
        for sequence, step in (("<Tab>", 1), ("<Control-Tab>", 1), ("<Shift-Tab>", -1), ("<Control-Shift-Tab>", -1)):
            self.bind(sequence, lambda _e, s=step: self.cycle(s))
        self.bind("<Control-KeyPress>", lambda _e: "break")  # Ctrl flies faster: no shortcut of the window acts
        top = self.winfo_toplevel()
        top.bind("<ButtonPress>", self._clicked, add="+")
        top.bind("<MouseWheel>", self._on_wheel, add="+")
        self.bind("<Destroy>", self._on_destroy, add="+")

    # ------------------------------------------------------------------------------------ timers
    def _later(self, name: str, ms: int, fn: Callable[[], None]) -> None:
        """Run `fn` in `ms` as the timer `name`; a pending timer of that name is replaced."""
        self._cancel(name)

        def fire() -> None:
            self._timers.pop(name, None)
            fn()

        self._timers[name] = self.after(ms, fire)

    def _cancel(self, *names: str) -> None:
        """Cancel the pending timers of these names (all of them when no name is given)."""
        for name in names or tuple(self._timers):
            pending = self._timers.pop(name, None)
            if pending is not None:
                self.after_cancel(pending)

    def _on_destroy(self, event: tk.Event) -> None:
        """The view is gone, so its timers must not fire again (they would run inside another window's event loop)."""
        if event.widget is self:
            self._cancel()
            if self.link is not None:
                self.link.close()

    # ------------------------------------------------------------------------------------ the camera keys
    @property
    def has_keys(self) -> bool:
        """Do the camera keys act now: the view was clicked last, and is shown in the window the user works in?"""
        return (self.embedder is not None and self._focused() and self.winfo_ismapped()
                and embed.foreground_window() == int(self.winfo_toplevel().wm_frame(), 16))

    def _focused(self) -> bool:
        # by name: focus_get() fails while a combobox's list (a widget tkinter does not know) has the focus
        return str(self.tk.call("focus")) == str(self)

    def _clicked(self, event: tk.Event) -> None:
        """A click anywhere else in the window gives the keys back to it."""
        if event.widget is not self and self._focused():
            self.winfo_toplevel().focus_set()

    def cycle(self, step: int) -> str:
        """Tab (1) or Shift+Tab (-1): the next or previous camera. The scene loader answers with the camera now shown."""
        if self.link is not None and self.has_keys:
            self._look_from = None
            self.link.send({"cmd": "cycle", "step": step})
        return "break"  # Tab never moves the focus off the simulator

    def _on_wheel(self, event) -> str | None:
        """In Free camera the scroll wheel sets how fast it flies; otherwise the wheel is left alone."""
        if self.mode != FREE or not self.has_keys:
            return None
        notches = round(event.delta / 120) or (1 if event.delta > 0 else -1)
        self.speed = freecam.wheel_speed(self.speed, notches)
        return "break"

    def _fly(self) -> None:
        """Take the scene loader's answers, fly the free camera with the keys, and come back in FLY_MS."""
        now = time.monotonic()
        dt = min(max(now - self._last_tick, 0.001), 0.1)  # a stall does not become a jump
        self._last_tick = now
        while (answer := self.link.reply()) is not None:
            if "mode" in answer:
                self.mode = answer["mode"]
                self.camera = freecam.CameraPose(*answer["pose"]) if "pose" in answer else None
        if self.mode == FREE and self.camera is not None and self.has_keys:
            self._move(dt)
        else:
            self._look_from = None
        self._later("fly", FLY_MS, self._fly)

    def _move(self, dt: float) -> None:
        def axis(plus: int, minus: int) -> int:
            return int(embed.key_down(plus)) - int(embed.key_down(minus))

        dx = dy = 0
        if embed.key_down(VK_RBUTTON):  # turn: the cursor stays put, how far it was pushed is the turn
            x, y = embed.cursor_pos()
            if self._look_from is None:
                self._look_from = (x, y)
            dx, dy = x - self._look_from[0], y - self._look_from[1]
            embed.set_cursor_pos(*self._look_from)
        else:
            self._look_from = None
        moved = freecam.step(self.camera, dt, axis(VK_W, VK_S), axis(VK_D, VK_A), axis(VK_E, VK_Q),
                             embed.key_down(VK_CONTROL), dx, dy, self.speed)
        if moved != self.camera:
            self.camera = moved
            self.link.send({"cmd": "pose", "pose": moved.as_list()})

    # ------------------------------------------------------------------------------------ the simulator's window
    def resize(self) -> None:
        """Make the simulator fill the view again (the view changed size, moved, or was shown)."""
        if self.embedder is not None:
            self.embedder.resize()

    def watch(self, exe_name: str, wanted: Callable[[], bool], on_attached: Callable[[], None]) -> None:
        """After a run starts: wait for the window of the program `exe_name` (while `wanted()`), then move it into this
        view and call `on_attached`. Does nothing off Windows."""
        if not embed.available():
            return
        self.release()  # an earlier run's simulator, and its watching, end here
        self.update_idletasks()
        embed.wait_for_window(self.winfo_id(), exe_name, lambda ms, fn: self._later("poll", ms, fn),
                              lambda embedder: self._attached(embedder, on_attached), wanted)

    def _attached(self, embedder: embed.Embedder, on_attached: Callable[[], None]) -> None:
        """Unreal's window is in the view: keep it the view's size, and start reading the camera keys."""
        self.embedder = embedder
        if self.link is None:
            self.link = freecam.Link()
        on_attached()
        self._keep_size()
        self._last_tick = time.monotonic()
        self._later("fly", FLY_MS, self._fly)

    def _keep_size(self) -> None:
        """Unreal resizes its own window when the vehicle spawns; put it back to the view's size."""
        embedder = self.embedder
        if embedder is None:
            return
        if not embedder.attached:
            self.release()
            return
        embedder.resize()
        self._later("keep_size", KEEP_SIZE_MS, self._keep_size)

    def release(self) -> None:
        """Give Unreal's window back (it is about to close, or the run is over) and stop watching. The next run starts
        on Chase camera again."""
        self._cancel()
        self.mode, self.camera, self._look_from = CHASE, None, None
        embedder, self.embedder = self.embedder, None
        if embedder is not None:
            embedder.release()
