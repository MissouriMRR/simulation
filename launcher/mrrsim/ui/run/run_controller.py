"""What the toolbar's buttons do: Run, Run IARC (the file as IARC-10's flight code; see commands.py), Stop, Run doctor,
Kill Unreal, and package installs.

The controller starts the command-line launcher through the shared `Runner` (see ui/common/launcher_process.py) and
receives its output line by line from the window (`handle_line`, `handle_exit`). It has no widgets of its own: the
script comes from the Scripts panel, the options from Run settings, and what it says goes to the status bar.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, simpledialog

from ...core import hardware, paths
from ...userscripts import pipinstall, scripts
from ..common.launcher_process import kill_unreal
from ..common.values import value_line
from .commands import (
    DOCTOR_SUMMARY,
    IARC_DESIGN,
    MAX_VEHICLES,
    PROGRESS,
    STOPPED,
    build_hardware_command,
    build_run_command,
    doctor_command,
    doctor_status,
    iarc_command,
    iarc_drones,
    iarc_ports_problem,
    line_tag,
    pip_command,
    pip_status,
    valid_resolution,
)


class RunController:
    """`utility` says what is running: None for a simulation, else "doctor", "pip" or "pip-remove"."""

    def __init__(self, app) -> None:
        self.app = app
        self.cfg, self.runner, self.library = app.cfg, app.runner, app.library
        self.stopping = False  # Stop was pressed during this run
        self.utility: str | None = None  # the utility run (doctor or a package install) going or last run; None: a simulation
        self.doctor_summary: tuple[int, int, int] | None = None  # (checks, failed, warnings) of the last doctor run

    def _say(self, text: str) -> None:
        self.app.status.configure(text=text)

    # ------------------------------------------------------------------------------------ running
    def run(self) -> None:
        """Run: check the options, then start the selected script in the simulator (or, with Fly with hardware ticked,
        the simulator for the devices)."""
        info, settings = self.app.scripts.selected(), self.app.run_settings
        if settings.hardware.get():
            self.run_hardware()
            return
        if self.runner.running or info is None:
            return
        try:
            count = int(settings.vehicles.get())
        except (tk.TclError, ValueError):
            count = 0  # not a number: the same message as a number out of range
        if not 1 <= count <= MAX_VEHICLES:
            messagebox.showerror("MRRSimulator", f"Vehicles must be a number from 1 to {MAX_VEHICLES}.")
            return
        size = settings.resolution.get().strip()
        if not self._size_ok(size):
            return
        typed = settings.script_args.get().strip()
        try:
            scripts.split_args(typed)
        except ValueError as exc:
            messagebox.showerror("MRRSimulator", f"The script arguments are not valid ({exc}).\nCheck the quotes.")
            return
        design = self.library.selected()  # None: the provided vehicle
        scripts.save_args(info.path, typed)  # remembered for the next time this script is picked
        command = build_run_command(self.cfg.source, info.path, count, settings.cameras_off.get(), size or None,
                                    project=info.project, script_args=typed, design=design,
                                    shown_here=self._shown_here())
        self._launch(command, f"--- running {info.name} with {count} vehicle(s)"
                     + (f" of the design \"{design}\"" if design else "") + " ---")

    def _typed_devices(self) -> list[str] | None:
        """The device addresses typed in Run settings, or None after saying what is wrong with them."""
        try:
            devices = hardware.devices_from_text(self.app.run_settings.devices.get())
        except hardware.DeviceError as exc:
            messagebox.showerror("MRRSimulator", f"Device addresses: {exc}.")
            return None
        if not devices:
            messagebox.showerror("MRRSimulator", "Type the address of each device that flies a vehicle, for example "
                                                 "192.168.4.30, under Fly with hardware.")
            return None
        if len(devices) > MAX_VEHICLES:
            messagebox.showerror("MRRSimulator", f"At most {MAX_VEHICLES} devices: one flies each vehicle.")
            return None
        return devices

    def run_hardware(self) -> None:
        """Run with Fly with hardware ticked: the simulator with one vehicle per device typed in Run settings and no
        script; each device connects to its vehicle over the network."""
        settings = self.app.run_settings
        if self.runner.running:
            return
        size = settings.resolution.get().strip()
        if not self._size_ok(size):
            return
        devices = self._typed_devices()
        if devices is None:
            return
        hardware.save_devices(settings.devices.get())
        design = self.library.selected()  # None: the provided vehicle
        command = build_hardware_command(self.cfg.source, devices, settings.cameras_off.get(), size or None,
                                         design=design, shown_here=self._shown_here())
        self._launch(command, f"--- flying {len(devices)} vehicle(s)"
                     + (f" of the design \"{design}\"" if design else "")
                     + " with the devices at " + ", ".join(devices) + " ---")

    def run_iarc(self) -> None:
        """Run IARC: the selected file as IARC-10's flight code, one IARC Drone per drone of drones_in_mission at the
        Huntsville field, each copy at its drone's IP from mission_config.json (see commands.py). The Vehicles box, the
        vehicle choice and the script arguments are not used; the cameras-off box is."""
        info, settings = self.app.scripts.selected(), self.app.run_settings
        if self.runner.running or info is None:
            return
        size = settings.resolution.get().strip()
        if not self._size_ok(size):
            return
        try:
            drones = iarc_drones(info.project)
            copied = self.library.ensure_shipped()  # the IARC Drone, if it is not in the designs folder yet
        except (ValueError, OSError) as exc:
            messagebox.showerror("MRRSimulator", str(exc))
            return
        if copied:  # now it is in the lists too
            settings.refresh_design_choices()
            self.app.vehicles_tab.refresh_designs()
        why = iarc_ports_problem(drones)
        if why:
            messagebox.showerror("MRRSimulator", why)
            return
        command = iarc_command(self.cfg.source, info.path, drones, settings.cameras_off.get(), size or None,
                               project=info.project, shown_here=self._shown_here())
        self._launch(command, f"--- running {info.name} in IARC mode: {len(drones)} drone(s) of the design "
                              f"\"{IARC_DESIGN}\", one copy of the file each, at "
                              + ", ".join(f"{ip}:{port}" for _n, ip, port in drones) + " ---")

    def _shown_here(self) -> bool:
        """Will the Simulator panel show the simulator? Then the launcher opens no window of its own for it."""
        return self.app.run_settings.show_sim.get() and self.cfg.unreal.windowed

    def _size_ok(self, size: str) -> bool:
        """Can the simulator window be `size` ("" is the configured size)? If not, says so."""
        if size and not valid_resolution(size):
            messagebox.showerror("MRRSimulator", "The simulator window size must look like 960x540.")
            return False
        return True

    def _launch(self, command: list[str], note: str) -> None:
        """Start a simulation with `command`, after `note` in the output; the simulator goes into its panel if wanted."""
        self.app.note(note)
        self.utility = None
        self.app.reset_values()
        self.set_running("Starting...")
        self._start(command)
        show_sim = self.app.run_settings.show_sim
        if show_sim.get():
            self.app.simulator.watch(
                wanted=lambda: self.runner.running and self.utility is None and show_sim.get() and not self.app.closing,
                on_attached=lambda: self._say("The simulator is in the Simulator tab"),
            )

    # ------------------------------------------------------------------------------------ utilities
    def check(self) -> None:
        """Run doctor: check this computer and the project files, and the selected script's imports."""
        if self.runner.running:
            return
        if self.app.run_settings.hardware.get():
            devices = self._typed_devices()
            if devices is None:
                return
            self.app.note(f"--- running doctor for the devices at {', '.join(devices)} ---")
            command = doctor_command(self.cfg.source, devices=devices)
        else:
            info = self.app.scripts.selected()
            self.app.note("--- running doctor" + (f" for {info.name}" if info else "") + " ---")
            command = doctor_command(self.cfg.source, info.path if info else None, info.project if info else None)
        self.utility = "doctor"
        self.doctor_summary = None
        self.set_running("Running doctor...")
        self._start(command)

    def install_package(self) -> None:
        """Ask for package names, then run `mrrsim pip install` (or `remove`) like the doctor: output below, no simulation."""
        if self.runner.running:
            messagebox.showinfo("MRRSimulator", "Wait for the current run to finish first.")
            return
        text = simpledialog.askstring(
            "Install Python package",
            "Package name(s), for example  tqdm  or  requests==2.32.3\n"
            "Several names can be separated by spaces. Needs the internet once;\n"
            "afterwards the package works offline in every script.\n\n"
            "To take packages out again, type  remove  and their names.",
            parent=self.app.root)
        if not text or not text.strip():
            return
        words = pipinstall.split_names(text)
        removing = words[0].lower() in ("remove", "uninstall")
        try:
            names = pipinstall.validate_names(words[1:]) if removing else pipinstall.validate(words)
        except ValueError as exc:
            messagebox.showerror("MRRSimulator", str(exc))
            return
        self.app.note(f"--- {'removing' if removing else 'installing'} {' '.join(names)} ---")
        self.utility = "pip-remove" if removing else "pip"
        self.doctor_summary = None
        self.set_running("Removing packages..." if removing else "Installing packages (needs the internet)...")
        self._start(pip_command(self.cfg.source, removing, names))

    def _start(self, command: list[str]) -> None:
        """Start the launcher with `command`; if it cannot start, say why and go back to idle."""
        try:
            self.runner.start(command, paths.work_dir())
        except OSError as exc:
            self.set_idle("Could not start")
            messagebox.showerror("MRRSimulator", f"Could not start the launcher:\n{exc}")

    def kill(self) -> None:
        """Force-close Unreal. If a run is going, the rest of it is stopped too: with the simulator gone
        there is nothing left for the script to fly in or land."""
        active = self.runner.running and self.utility is None
        if active and not messagebox.askyesno(
            "MRRSimulator", "Kill Unreal now?\n\nThe simulation that is running will be stopped."
        ):
            return
        count = kill_unreal(self.cfg.unreal.exe.name)
        if not count:
            self.app.note("Unreal was not running.")
            self._say("Unreal is not running")
            return
        self.app.note(f"Unreal was killed ({count} process{'es' if count != 1 else ''}).")
        if not active:
            self._say("Unreal killed")
            return
        self.stopping = True
        self.runner.request_stop()
        self._say("Unreal killed: stopping everything...")

    def stop(self) -> None:
        """Stop: the script (or the doctor, or a package install) is killed at once, then the launcher shuts everything
        down. Nothing is expected of the script, landing included."""
        if not self.runner.running:
            return
        self.stopping = True
        self.runner.request_stop()
        self._say("Stopping...")

    # ------------------------------------------------------------------------------------ the launcher's output
    def handle_line(self, text: str) -> None:
        """One line the launcher printed: a value box, or the output (colored by what kind of line it is)."""
        shown = value_line(text)
        if shown is not None:  # a value box, not a line of the output
            self.app.set_value(*shown)
            return
        self.app.show_output(text, line_tag(text))
        summary = DOCTOR_SUMMARY.search(text) if self.utility == "doctor" else None
        if summary:
            self.doctor_summary = tuple(int(n) for n in summary.groups())  # type: ignore[assignment]
        if self.utility is None and not self.stopping:
            for fragment, message in PROGRESS:
                if fragment in text:
                    self._say(message)

    def handle_exit(self, code: int) -> None:
        """The launcher ended: say how it went."""
        if self.utility in ("pip", "pip-remove"):
            self.set_idle(pip_status(code, self.app.console.output.contents(), self.utility == "pip-remove"))
        elif self.utility == "doctor":
            self.set_idle(doctor_status(code, self.doctor_summary))
        elif code == 0:
            self.set_idle("Finished")
        elif code == STOPPED:
            self.set_idle("Stopped")
        else:
            self.set_idle(f"Stopped with an error (code {code}): see the output")
        self.app.note(f"--- finished (exit code {code}) ---")

    def set_running(self, status: str) -> None:
        """Something is running: the buttons that start things are off and Stop is on."""
        self.stopping = False
        self.app.toolbar.set_running(True)
        self.app.scripts.install_button.state(["disabled"])
        self._say(status)

    def set_idle(self, status: str) -> None:
        """Nothing is running: the buttons that start things are on and Stop is off."""
        self.app.toolbar.set_running(False)
        self.app.scripts.install_button.state(["!disabled"])
        self._say(status)
