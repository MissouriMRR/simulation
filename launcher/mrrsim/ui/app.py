"""The window: pick a script, press Run.

`App` is the shell: the menu, the toolbar, the dock of panels and the status bar. The panels are made here and put in
the dock (ui/dock); each panel's behavior is in its folder: ui/run (Scripts, Run settings, the toolbar and what its
buttons do), ui/simulator. The vehicle designer is a window of its own (ui/vehicles, View > Vehicle).

The window does not start the simulator itself. It runs the command-line launcher (`mrrsim run <script> ...`) as a
background process and shows what it prints.
"""
from __future__ import annotations

import os
import queue
import sys
import tkinter as tk
import traceback
import webbrowser
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from ..core import config, paths
from ..designs import vehicle_design
from .common import colors, theme
from .common.launcher_process import Runner
from .common.menubar import DropMenu, MenuBar
from .common.output import ConsolePanel
from .common.values import ValueTiles
from .dock import model, store
from .dock.dock import DockManager
from .preferences import appearance
from .preferences.preferences_window import PreferencesWindow
from .run.run_controller import RunController
from .run.run_settings import RunSettings
from .run.scripts_panel import ScriptsPanel
from .run.toolbar import Toolbar
from .simulator import embed
from .simulator.simulator_panel import SimulatorPanel
from .vehicles.vehicle_window import VehicleWindow

POLL_MS = 100       # how often the window takes what the launcher printed
CLOSE_WAIT_S = 60   # closing during a run: how long the launcher gets to shut everything down before it is killed
SAVE_MS = 500       # the layout is saved this long after the last change to it
START_SIZE = (1780, 1000)  # the first start's window (before scaling); the Vehicle window opens at 85% of it
DOCS_URL = "https://missourimrr.github.io/simulation/"  # Help > Documentation
# the panels, in the order their tabs start in each area
PANELS = [
    model.PanelSpec("scripts", "Scripts", "left"),
    model.PanelSpec("simulator", "Simulator", "center"),
    model.PanelSpec("run_settings", "Run settings", "center"),
    model.PanelSpec("console", "Console", "bottom"),
    model.PanelSpec("values", "Values", "right"),
]
START_ACTIVE = {"center": "run_settings"}  # the tab showing in an area at the first start (else its first tab)


class App:
    """The window: the panels, the fonts and styles they use, and the launcher process they share."""

    def __init__(self, root: tk.Tk, cfg: config.Config, runner: Runner | None = None) -> None:
        self.root, self.cfg = root, cfg
        self.runner = runner or Runner()
        self.closing = False           # the window closes as soon as the run has stopped
        self._closing_left_s = 0.0     # while closing: the time left before the launcher is killed
        self._poll_id: str | None = None
        self._save_id: str | None = None
        self._alive = True             # False once the window is destroyed
        self._placed = False           # True once the window has its starting size and place
        self.reopen = False            # Preferences' Save: open a new window once this one has closed (main)
        self._preferences: PreferencesWindow | None = None

        appearance.apply(appearance.load())  # the saved colors, before any widget takes one
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)  # 1.25 at 125% screen scaling
        root.title("MRRSimulator")
        self._set_icon()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.report_callback_exception = self._callback_failed
        root.bind("<Destroy>", self._on_destroy, add="+")
        root.bind("<Configure>", self._on_configure, add="+")
        self._build()
        self.scripts.refresh()
        self._place_window()
        self.dark_title_bar(root)
        self._poll_id = root.after(POLL_MS, self._poll)

    # ---------------------------------------------------------------------------------- layout
    def _set_icon(self) -> None:
        """The program's icon for the window and for every dialog it opens (the exe's own icon does not reach Tk)."""
        icon = paths.app_icon()
        if os.name != "nt" or not icon.is_file():
            return
        try:
            self.root.iconbitmap(default=str(icon))
        except tk.TclError:
            pass  # the window works without its icon

    def px(self, n: float) -> int:
        """A size in pixels that grows with the screen's scaling (125%, 150% ...), so spacing stays roomy."""
        return int(round(n * self.scale))

    def _style(self) -> None:
        """The fonts and the ttk styles every tab uses, in the theme's colors when it is drawn (see common/theme.py)."""
        base = tkfont.nametofont("TkDefaultFont")
        base.configure(family="Segoe UI", size=10)
        tkfont.nametofont("TkTextFont").configure(family="Segoe UI", size=10)
        self.font = base
        self.font_bold = tkfont.Font(family="Segoe UI", size=10, weight="bold")
        self.font_title = tkfont.Font(family="Segoe UI", size=14, weight="bold")
        self.font_category = tkfont.Font(family="Segoe UI", size=11, weight="bold")
        self.font_icon = tkfont.Font(family="Segoe MDL2 Assets", size=12)  # Windows' own icons, as letters
        style = ttk.Style(self.root)
        self.painted = not appearance.native()  # the theme's Window colors are not Light's: draw the widgets in them
        if self.painted:
            style.theme_use(theme.THEME)  # first: the sizes below are set for the style in use
        # a row is the text plus generous air above and below, so neighboring rows never touch
        style.configure("Treeview", rowheight=self.font.metrics("linespace") + self.px(18), font=self.font)
        style.configure("Dense.Treeview", rowheight=self.font.metrics("linespace") + self.px(9), font=self.font)  # the Vehicle window
        style.configure("TButton", padding=(self.px(14), self.px(8)))
        style.configure("Tool.TButton", padding=(self.px(12), self.px(5)))  # the toolbar
        style.configure("Accent.TButton", padding=(self.px(18), self.px(5)), font=self.font_bold)
        style.configure("Danger.TButton", padding=(self.px(12), self.px(5)), foreground=colors.ERROR, font=self.font_bold)
        style.configure("Small.TButton", padding=(self.px(9), self.px(5)))  # panels with many buttons
        style.configure("Icon.TButton", padding=0, font=self.font_icon)  # an icon on a square button
        style.configure("SmallAccent.TButton", padding=(self.px(9), self.px(5)), font=self.font_bold)
        style.configure("TNotebook.Tab", padding=(self.px(20), self.px(6)), font=self.font_bold)
        style.configure("TLabelframe", padding=self.px(14))
        style.configure("TLabelframe.Label", font=self.font_bold)
        style.configure("TCheckbutton", padding=(0, self.px(4)))
        if self.painted:
            theme.paint(self.root, style)

    def dark_title_bar(self, window: tk.Misc) -> None:
        """A drawn theme with a dark window gets a dark title bar too (the main window's and the Preferences'). Call it
        after the window's other settings: Tk makes the frame (title bar) again when one of them changes."""
        if self.painted and appearance.is_dark(colors.WINDOW):
            window.update()  # shown and settled: its frame is the one that stays
            embed.dark_title_bar(int(window.wm_frame(), 16))

    def _room(self) -> tuple[int, int]:
        """The most room the window may take on the screen (leaving the taskbar and some air)."""
        return self.root.winfo_screenwidth() - self.px(40), self.root.winfo_screenheight() - self.px(90)

    def _place_window(self) -> None:
        """Open where the window was last, at the size it had (maximized if it was), but never bigger than the screen;
        the first time, at a comfortable size. The window cannot get smaller than its contents need."""
        root = self.root
        root.update_idletasks()
        room_w, room_h = self._room()
        need_w, need_h = min(root.winfo_reqwidth(), room_w), min(root.winfo_reqheight(), room_h)
        root.minsize(need_w, need_h)
        layout = self.dock.layout
        saved = store.window_geometry(layout.geometry, room_w, room_h, embed.on_a_monitor)
        start_w, start_h = (self.px(n) for n in START_SIZE)
        root.geometry(saved or f"{min(max(start_w, need_w), room_w)}x{min(max(start_h, need_h), room_h)}")
        if layout.zoomed:
            root.state("zoomed")
        self._placed = True

    def _build(self) -> None:
        """The styles, the menu, toolbar, dock and status bar, then the panels and the design library they share."""
        root = self.root
        self._style()
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)  # rows: a drawn theme's menu bar, the toolbar, the dock, the status bar
        self.library = vehicle_design.Library(paths.vehicles_dir(), self.cfg.scene.config_dir)
        try:
            self.library.ensure_shipped()  # the IARC Drone and any other shipped design: in every list from the start
        except OSError:
            pass  # the folder cannot be written now; Run IARC tries again and says why
        self.controller = RunController(self)
        self.toolbar = Toolbar(root, self, self.controller)
        self.toolbar.grid(row=1, column=0, sticky="ew")
        self.dock = DockManager(root, PANELS, store.load(PANELS, self.scale, START_ACTIVE, self._room()), px=self.px,
                                font=self.font, default=lambda: model.default_layout(PANELS, self.scale, START_ACTIVE),
                                on_change=self._dock_changed)
        self.dock.outer.grid(row=2, column=0, sticky="nsew")
        status_bar = tk.Frame(root, background=colors.STATUS_BAR)
        status_bar.grid(row=3, column=0, sticky="ew")
        self.status = tk.Label(status_bar, text="", anchor="w", justify="left", font=self.font,
                               background=colors.STATUS_BAR, padx=self.px(10), pady=self.px(3))
        self.status.pack(fill="x")
        status_bar.bind("<Configure>", lambda e: self.status.configure(wraplength=max(e.width - self.px(20), 1)))

        # the panels: children of the window, shown by the dock wherever their tabs are
        self.console = ConsolePanel(root, self)
        values_panel = ttk.Frame(root, padding=(0, self.px(8), self.px(6), 0))
        self.values = ValueTiles(values_panel, self)
        self.values.pack(fill="x")
        self.run_settings = RunSettings(root, self)
        self.scripts = ScriptsPanel(root, self)
        self.simulator = SimulatorPanel(root, self)
        for panel, widget in (("scripts", self.scripts), ("simulator", self.simulator), ("run_settings", self.run_settings),
                              ("console", self.console), ("values", values_panel)):
            self.dock.attach(panel, widget)
        self.vehicle_window = VehicleWindow(self, self.library, tuple(self.px(n) for n in START_SIZE),
                                            on_selection_changed=self.run_settings.refresh_design_choices)
        self.vehicles_tab = self.vehicle_window.designer
        self._menus()
        self.dock.apply()
        self.run_settings.refresh_design_choices()
        self.controller.set_idle("Ready")

    def _menus(self) -> None:
        """File, Edit, View and Help: Windows' own menu bar, or in a drawn theme one drawn in its colors (Windows draws
        its menus light whatever the theme)."""
        if self.painted:
            menu = self.menubar = MenuBar(self.root, self.font, self.px)
            menu.grid(row=0, column=0, sticky="ew")
            submenus = [DropMenu() for _ in range(4)]
        else:
            menu, self.menubar = tk.Menu(self.root, tearoff=False), None
            submenus = [tk.Menu(menu, tearoff=False) for _ in range(4)]
        file_menu, edit, view, help_menu = submenus  # File: empty for now
        edit.add_command(label="Preferences...", command=self.open_preferences)
        help_menu.add_command(label="Documentation", command=lambda: webbrowser.open(DOCS_URL))  # in the default browser
        view.add_command(label="Vehicle", command=self.vehicle_window.show)
        view.add_separator()
        for label, submenu in (("File", file_menu), ("Edit", edit), ("View", view), ("Help", help_menu)):
            menu.add_cascade(label=label, menu=submenu)
        self.dock.fill_view_menu(view)
        if not self.painted:
            self.root.configure(menu=menu)

    # ------------------------------------------------------------------------------------ preferences
    def open_preferences(self) -> None:
        """Edit > Preferences: the Preferences window (the one already open, if there is one)."""
        if self._preferences is not None and self._preferences.winfo_exists():
            self._preferences.lift()
            return
        self._preferences = PreferencesWindow(self)

    def reopen_window(self) -> bool:
        """Close this window so main() opens a new one (built in the colors just saved), keeping the layout. Not during
        a run, and not when unsaved design changes are kept; returns whether the window is closing."""
        if self.runner.running:
            return False
        self.save_layout()
        if not self.vehicles_tab.confirm_discard():
            return False
        self.simulator.release()
        self.reopen = True
        self.root.destroy()
        return True

    # ------------------------------------------------------------------------------------ the layout
    def _dock_changed(self) -> None:
        """Panels moved, closed, opened or resized: refit the simulator, save soon."""
        self.simulator.dock_changed()
        self._save_soon()

    def _on_configure(self, event: tk.Event) -> None:
        """The window moved or changed size: remember it (its normal size and place; maximized only as a flag)."""
        if event.widget is not self.root or not self._placed:
            return
        state = self.root.state()
        if state == "normal":
            self.dock.layout.geometry = self.root.geometry()
        if state in ("normal", "zoomed"):
            self.dock.layout.zoomed = state == "zoomed"
            self._save_soon()

    def _save_soon(self) -> None:
        if self._save_id is not None:
            self.root.after_cancel(self._save_id)
        self._save_id = self.root.after(SAVE_MS, self.save_layout)

    def save_layout(self) -> None:
        """Write the layout file now."""
        if self._save_id is not None:
            self.root.after_cancel(self._save_id)
            self._save_id = None
        store.save(self.dock.layout)

    # ------------------------------------------------------------------------------------ shared by the panels
    def show_output(self, text: str, tag: str | None = None) -> None:
        """A line of output in the Console (it keeps every line while it is closed)."""
        self.console.output.append(text, tag)

    def note(self, text: str) -> None:
        """A line of the window's own (not the launcher's), shown in the muted color."""
        self.show_output(text, "note")

    def clear_output(self) -> None:
        self.console.output.clear()

    def set_value(self, key: str, number: float | None) -> None:
        """A new Altitude or Throttle in the value boxes (kept while the Values panel is closed)."""
        self.values.set(key, number)

    def reset_values(self) -> None:
        """Empty the value boxes (a new run starts)."""
        self.values.reset()

    # ------------------------------------------------------------------------------------ the launcher's output
    def _poll(self) -> None:
        """Take what the launcher printed since the last look; while closing, kill a launcher that will not stop.
        Runs every POLL_MS until the window is destroyed."""
        self._poll_id = None
        try:
            while self._alive:
                kind, payload = self.runner.events.get_nowait()
                if kind == "line":
                    self.controller.handle_line(str(payload))
                else:
                    self._finished(int(payload))
        except queue.Empty:
            pass
        if not self._alive:  # the run's end closed the window
            return
        if self.closing and self.runner.running:
            self._closing_left_s -= POLL_MS / 1000
            if self._closing_left_s <= 0:  # it will not stop: the launcher's Job Object takes Unreal with it
                self.runner.kill()
        self._poll_id = self.root.after(POLL_MS, self._poll)

    def _finished(self, code: int) -> None:
        """The launcher ended: give the simulator window back, then close (if that was asked) or say how it went."""
        self.simulator.release()
        if self.closing:
            self.root.destroy()
            return
        self.controller.handle_exit(code)

    def _on_destroy(self, event: tk.Event) -> None:
        """The window is gone, so its timers must not fire again (they would run inside another window's event loop)."""
        if event.widget is not self.root:
            return
        self._alive = False
        for name in ("_poll_id", "_save_id"):
            pending = getattr(self, name)
            if pending is not None:
                self.root.after_cancel(pending)
                setattr(self, name, None)

    def _callback_failed(self, kind: type, error: BaseException, trace) -> None:
        """A button or timer of the window failed. The windowed exe has no console for the traceback, so the student is
        told in a box (and the traceback still goes to the console when there is one)."""
        if sys.stderr is not None:
            traceback.print_exception(kind, error, trace)
        messagebox.showerror("MRRSimulator", "Something went wrong in the window:\n\n"
                             + "".join(traceback.format_exception_only(kind, error)).strip())

    def on_close(self) -> None:
        """The window's close button. Unsaved design changes are asked about; a running simulation is stopped first
        (the script is killed and the launcher shuts everything down), and the window closes when it has. The layout
        is saved first."""
        self.save_layout()
        if not self.vehicles_tab.confirm_discard():  # unsaved changes to a vehicle design
            return
        if self.runner.running:
            if not messagebox.askyesno("MRRSimulator", "A simulation is still running. Stop it and close this window?"):
                return
            self.closing = True
            self.controller.stop()
            self._closing_left_s = CLOSE_WAIT_S
            return
        self.simulator.release()
        self.root.destroy()


def main(cfg: config.Config | None = None) -> int:
    """Open the window (`mrrsim gui`, MRRSimulatorGUI.exe). Returns the exit code: 2 when the settings cannot be read."""
    if os.name == "nt":
        try:  # sharp text on high-DPI screens
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass
    try:
        cfg = cfg or config.load(paths.find_config())
    except (OSError, ValueError) as exc:  # not found, not readable, or not valid (ConfigError is a ValueError)
        _error_box(f"MRRSimulator could not read its settings:\n\n{exc}")
        return 2
    while True:  # a window closed by Preferences' Save is opened again, in the new colors
        root = tk.Tk()
        app = App(root, cfg)
        root.mainloop()
        if not app.reopen:
            return 0


def _error_box(message: str) -> None:
    """An error box with no window behind it (before there is one)."""
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("MRRSimulator", message)
    root.destroy()
