"""The Run settings panel: the selected script (its title, description and notes) and the options of a run.

The toolbar's Run reads the options from here (run_controller.py); Run IARC reads the window size and the cameras box.
With Fly with hardware ticked, devices on the network fly the vehicles instead of a script.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...core import hardware
from ...designs import vehicle_design
from ...userscripts import projects, scripts
from ..common import colors
from ..simulator import embed
from .commands import MAX_VEHICLES, PROVIDED_CHOICE, RESOLUTIONS


class RunSettings(ttk.Frame):
    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent, padding=app.px(16))
        self.app, self.library = app, app.library
        px = app.px
        self.columnconfigure(0, weight=1)
        self.title_label = ttk.Label(self, text="", font=app.font_title)
        self.title_label.grid(row=0, column=0, sticky="w")
        # plain tk labels: they can be given a fixed number of lines, so the options below stay where they are
        # whichever script is selected (and however long its description is)
        panel = ttk.Style(self).lookup("TFrame", "background") or colors.WINDOW
        text_kw = dict(justify="left", anchor="nw", bg=panel, font=app.font, borderwidth=0, padx=0, pady=0)
        self.details = tk.Label(self, text="", height=3, **text_kw)
        self.details.grid(row=1, column=0, sticky="ew", pady=(px(8), 0))
        self.notes = tk.Label(self, text="", height=3, fg=colors.MUTED, **text_kw)  # notes, then the file path
        self.notes.grid(row=2, column=0, sticky="ew", pady=(px(6), 0))
        ttk.Separator(self).grid(row=3, column=0, sticky="ew", pady=px(10))

        options = ttk.Frame(self)  # three columns of settings side by side, so nothing is squeezed
        options.grid(row=4, column=0, sticky="ew")
        options.columnconfigure((0, 1, 2), weight=1, uniform="options")
        vehicles_box = ttk.Frame(options)
        vehicles_box.grid(row=0, column=0, sticky="ew", padx=(0, px(18)))
        ttk.Label(vehicles_box, text="Vehicles").pack(anchor="w")
        self.vehicles = tk.IntVar(value=1)
        self.vehicles_box = ttk.Spinbox(vehicles_box, from_=1, to=MAX_VEHICLES, width=8, textvariable=self.vehicles)
        self.vehicles_box.pack(anchor="w", fill="x", pady=(px(4), 0), ipady=px(3))
        window_box = ttk.Frame(options)
        window_box.grid(row=0, column=1, sticky="ew", padx=(px(18), 0))
        ttk.Label(window_box, text="Simulator window").pack(anchor="w")
        self.resolution = tk.StringVar(value=f"{app.cfg.unreal.width}x{app.cfg.unreal.height}")
        ttk.Combobox(window_box, textvariable=self.resolution, values=RESOLUTIONS, width=14).pack(
            anchor="w", fill="x", pady=(px(4), 0), ipady=px(3))
        design_box = ttk.Frame(options)
        design_box.grid(row=0, column=2, sticky="ew", padx=(px(18), 0))
        ttk.Label(design_box, text="Vehicle (View > Vehicle to design one)").pack(anchor="w")
        self.design_var = tk.StringVar(value=PROVIDED_CHOICE)
        self.design_combo = ttk.Combobox(design_box, textvariable=self.design_var, values=[PROVIDED_CHOICE], state="readonly")
        self.design_combo.pack(anchor="w", fill="x", pady=(px(4), 0), ipady=px(3))
        self.design_combo.bind("<<ComboboxSelected>>", lambda _e: self._design_chosen())
        args_box = ttk.Frame(options)
        args_box.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(px(12), 0))
        ttk.Label(args_box, text="Script arguments (optional, for example -s)").pack(anchor="w")
        self.script_args = tk.StringVar(value="")
        ttk.Entry(args_box, textvariable=self.script_args).pack(anchor="w", fill="x", pady=(px(4), 0), ipady=px(3))
        hardware_box = ttk.Frame(options)
        hardware_box.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(px(12), 0))
        self.hardware = tk.BooleanVar(value=False)
        ttk.Checkbutton(hardware_box, text="Fly with hardware: devices on your network fly the vehicles",
                        variable=self.hardware, command=self._hardware_changed).pack(anchor="w")
        ttk.Label(hardware_box, text="Device addresses (one per vehicle, separated by commas)").pack(
            anchor="w", pady=(px(6), 0))
        self.devices = tk.StringVar(value=hardware.load_devices())
        self.devices_entry = ttk.Entry(hardware_box, textvariable=self.devices)
        self.devices_entry.pack(anchor="w", fill="x", pady=(px(4), 0), ipady=px(3))
        self.devices.trace_add("write", lambda *_a: self._follow_devices())
        self._hardware_changed()

        self.cameras_off = tk.BooleanVar(value=False)
        self.show_sim = tk.BooleanVar(value=embed.available())
        checks = ttk.Frame(self)
        checks.grid(row=5, column=0, sticky="w", pady=(px(12), 0))
        ttk.Checkbutton(
            checks, text="Turn the cameras off", variable=self.cameras_off
        ).pack(anchor="w")
        self.show_sim_check = ttk.Checkbutton(
            checks, text="Show the simulator inside this window", variable=self.show_sim
        )
        if embed.available():
            self.show_sim_check.pack(anchor="w", pady=(px(6), 0))
        # long texts wrap at the panel's width, whatever size it is
        self.bind("<Configure>", lambda e: [w.configure(wraplength=max(px(240), e.width - px(40)))
                                             for w in (self.details, self.notes)])

    def show(self, info: scripts.ScriptInfo | None, group: projects.Group | None) -> None:
        """Show the selected script, a group's heading or missing file (`info` None, `group` set), or nothing."""
        if info is None:
            self.script_args.set("")
        if info is None and group is not None:
            self.title_label.configure(text=group.name)
            self.details.configure(text="Pick a script of the project to run it. The whole folder is available "
                                        "to the script, so its imports work.")
            self.notes.configure(text=f"Folder: {group.root}" + ("" if group.root.is_dir() else "\nThis folder was not found."))
            return
        if info is None:
            self.title_label.configure(text="No script selected")
            self.details.configure(text="Pick an example, or list your project's scripts with Add Script")
            self.notes.configure(text="")
            return
        notes = []
        if info.needs_airsim:
            notes.append("Uses the Project AirSim client (cameras and sensors)." if not info.project else
                         "This project uses the Project AirSim client (cameras and sensors).")
        if info.vehicles:
            notes.append(f"Written for {info.vehicles} vehicle(s).")
            if not self.hardware.get():  # with hardware, the devices say how many
                self.vehicles.set(min(info.vehicles, MAX_VEHICLES))
        if info.problem:
            notes.append(f"Warning: {info.problem}")
        self.title_label.configure(text=info.name)
        self.details.configure(text=info.description or "No description. A docstring at the top of the file shows up here.")
        self.script_args.set(scripts.load_args(info.path))
        where = f"Project folder: {info.project}" if info.project else f"File: {info.path}"
        self.notes.configure(text="\n".join(notes + [where]))

    # ------------------------------------------------------------------------------------ hardware in the loop
    def _hardware_changed(self) -> None:
        """Fly with hardware was ticked or unticked: the addresses are typed and the vehicles follow them, or the other
        way round."""
        on = self.hardware.get()
        self.devices_entry.state(["!disabled"] if on else ["disabled"])
        self.vehicles_box.state(["disabled"] if on else ["!disabled"])
        self._follow_devices()

    def _follow_devices(self) -> None:
        """With Fly with hardware ticked, Vehicles is the number of addresses typed (while they can be read)."""
        if not self.hardware.get():
            return
        try:
            count = len(hardware.devices_from_text(self.devices.get()))
        except hardware.DeviceError:
            return
        if count:
            self.vehicles.set(min(count, MAX_VEHICLES))

    # ------------------------------------------------------------------------------------ vehicle designs
    def refresh_design_choices(self) -> None:
        """The list of vehicles: the provided one and every design that can fly with this launcher."""
        names = []
        for name in self.library.names():
            try:
                if not self.library.load(name).runnable_problem():
                    names.append(name)
            except vehicle_design.DesignError:
                continue
        self.design_combo.configure(values=[PROVIDED_CHOICE] + names)
        chosen = self.library.selected()
        self.design_var.set(chosen if chosen in names else PROVIDED_CHOICE)

    def _design_chosen(self) -> None:
        """The student picked a vehicle here."""
        name = self.design_var.get()
        self.library.select(None if name == PROVIDED_CHOICE else name)
        self.app.vehicles_tab.refresh_designs()
