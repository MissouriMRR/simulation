"""What the toolbar's buttons do (ui/run/run_controller.py, ui/run/toolbar.py): running, stopping, the doctor, package
installs, Kill Unreal and Run IARC, and what the status bar says."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from mrrsim.core import hardware
from mrrsim.ui.run import run_controller as run_module
from mrrsim.userscripts import scripts

from .window_fixture import GUI, NEEDS_GUI, WindowTest


@unittest.skipUnless(GUI, NEEDS_GUI)
class RunController(WindowTest):
    def setUp(self):
        super().setUp()
        self.run, self.bar, self.settings = self.app.controller, self.app.toolbar, self.app.run_settings

    def status(self):
        return self.app.status.cget("text")

    @staticmethod
    def pip_part(command):
        """The `pip ...` words of a launcher command (between the settings file and the stop file)."""
        return command[command.index("pip"):command.index("--stop-file")]

    def test_the_toolbar_has_the_run_buttons_and_the_window_starts_ready(self):
        texts = [b.cget("text") for b in (self.bar.run_button, self.bar.iarc_button, self.bar.stop_button,
                                         self.bar.check_button, self.bar.kill_button)]
        self.assertEqual(texts, ["Run", "Run IARC", "Stop", "Run doctor", "Kill Unreal"])
        self.assertEqual(self.status(), "Ready")
        self.assertIn("disabled", self.bar.stop_button.state())

    def test_kill_when_unreal_is_not_running(self):
        with mock.patch.object(run_module, "kill_unreal", return_value=0) as kill:
            self.run.kill()
        kill.assert_called_once_with(self.cfg.unreal.exe.name)  # the exe the settings name, not a fixed one
        self.assertEqual(self.status(), "Unreal is not running")
        self.assertIn("was not running", self.text())

    def test_kill_when_idle_just_kills_unreal_without_asking(self):
        with mock.patch.object(run_module, "kill_unreal", return_value=2), \
                mock.patch.object(run_module.messagebox, "askyesno") as ask, mock.patch.object(self.app.runner, "request_stop") as stop:
            self.run.kill()
        ask.assert_not_called()
        stop.assert_not_called()
        self.assertEqual(self.status(), "Unreal killed")
        self.assertIn("2 processes", self.text())

    def test_kill_during_a_run_asks_first_and_then_stops_the_run(self):
        self.run.set_running("Running")
        self.run._start([sys.executable, "-c", "import time; time.sleep(30)"])
        self.root.update()
        with mock.patch.object(run_module, "kill_unreal") as kill, mock.patch.object(run_module.messagebox, "askyesno", return_value=False):
            self.run.kill()  # the answer is no: nothing happens
        kill.assert_not_called()
        stops = []
        with mock.patch.object(run_module, "kill_unreal", return_value=1), mock.patch.object(run_module.messagebox, "askyesno", return_value=True), \
                mock.patch.object(self.app.runner, "request_stop", side_effect=lambda: stops.append(1)):
            self.run.kill()
            self.assertFalse(self.pump(lambda: len(stops) > 1, 2))  # one request: it already kills the script
        self.assertEqual(len(stops), 1)
        self.assertIn("stopping everything", self.status())
        self.app.runner.kill()
        self.pump(lambda: not self.app.runner.running, 10)

    def test_the_kill_button_is_never_disabled(self):
        self.run.set_running("Running")
        self.assertNotIn("disabled", self.bar.kill_button.state())
        self.run.set_idle("Ready")
        self.assertNotIn("disabled", self.bar.kill_button.state())

    def test_script_arguments_are_passed_on_and_remembered_for_that_script(self):
        self.select("takeoff_land.py")
        self.assertEqual(self.settings.script_args.get(), "")
        self.settings.script_args.set("-s --fast")
        started = []
        with mock.patch.object(self.run, "_start", side_effect=started.append):
            self.run.run()
        self.assertIn("--script-args=-s --fast", started[0])
        self.run.set_idle("Ready")
        self.select("diag_arming.py")
        self.assertEqual(self.settings.script_args.get(), "")  # another script has its own
        self.select("takeoff_land.py")
        self.assertEqual(self.settings.script_args.get(), "-s --fast")

    def test_a_broken_quote_stops_the_run_with_a_message(self):
        self.select("takeoff_land.py")
        self.settings.script_args.set('--name "oops')
        with mock.patch.object(self.run, "_start") as start, mock.patch.object(run_module.messagebox, "showerror") as error:
            self.run.run()
        start.assert_not_called()
        error.assert_called_once()

    def test_install_package_runs_the_pip_command_like_the_doctor(self):
        started = []
        with mock.patch.object(run_module.simpledialog, "askstring", return_value="tqdm  pyzbar"), \
                mock.patch.object(self.run, "_start", side_effect=started.append):
            self.run.install_package()
        self.assertEqual(self.pip_part(started[0]), ["pip", "install", "tqdm", "pyzbar"])
        self.assertEqual(self.run.utility, "pip")          # a utility run: the simulator is not involved
        self.assertNotIn("disabled", self.bar.stop_button.state())  # but a hung install can be stopped
        self.assertIn("disabled", self.app.scripts.install_button.state())
        self.assertIn("installing tqdm pyzbar", self.text())
        self.run.set_idle("Ready")
        self.assertNotIn("disabled", self.app.scripts.install_button.state())

    def test_typing_remove_and_names_removes_packages(self):
        started = []
        with mock.patch.object(run_module.simpledialog, "askstring", return_value="remove opencv-python numpy"), \
                mock.patch.object(self.run, "_start", side_effect=started.append):
            self.run.install_package()
        self.assertEqual(self.pip_part(started[0]), ["pip", "remove", "opencv-python", "numpy"])
        self.assertEqual(self.run.utility, "pip-remove")
        self.assertIn("removing opencv-python numpy", self.text())
        self.app.show_output("Removed numpy 2.5.4 (1335 files)")
        self.app._finished(0)
        self.assertEqual(self.status(), "Packages removed")

    def test_install_package_does_nothing_when_canceled_or_the_name_is_bad(self):
        for answer in (None, "", "   "):
            with mock.patch.object(run_module.simpledialog, "askstring", return_value=answer), \
                    mock.patch.object(self.run, "_start") as start:
                self.run.install_package()
            start.assert_not_called()
        with mock.patch.object(run_module.simpledialog, "askstring", return_value="--index-url=http://x"), \
                mock.patch.object(self.run, "_start") as start, mock.patch.object(run_module.messagebox, "showerror") as error:
            self.run.install_package()
        start.assert_not_called()
        error.assert_called_once()

    def test_the_finished_install_reports_in_the_status_bar(self):
        self.run.utility = "pip"
        self.app.show_output("[WARN] import pyzbar.pyzbar fails: ImportError: Unable to find zbar shared library")
        self.app._finished(0)
        self.assertIn("does not import", self.status())

    def test_run_shows_output_and_returns_to_idle(self):
        self.run.set_running("Starting...")
        self.run._start([sys.executable, "-c", "print('hello from the launcher'); print('2026 ERROR bad')"])
        self.assertTrue(self.pump(lambda: not self.app.runner.running and "finished" in self.text()))
        self.assertIn("hello from the launcher", self.text())
        self.assertEqual(self.status(), "Finished")
        self.assertIn("disabled", self.bar.stop_button.state())
        self.assertNotIn("disabled", self.bar.run_button.state())
        self.assertIn("error", self.app.console.output.text.tag_names("2.0"))  # the "ERROR" line is colored

    def test_the_doctor_button_runs_doctor_and_reports_the_result(self):
        fake = [sys.executable, "-c", "print('[ OK ] Windows: build 1'); print('[FAIL] WSL networking: none'); "
                "print('2 checks: 1 failed, 0 warnings'); raise SystemExit(1)"]
        self.run.utility = "doctor"
        self.run.doctor_summary = None
        self.run.set_running("Running doctor...")
        self.run._start(fake)
        self.assertTrue(self.pump(lambda: not self.app.runner.running and "finished" in self.text()))
        self.assertEqual(self.status(), "Doctor: 1 of 2 checks failed. See the red lines in the output")
        self.assertIn("ok", self.app.console.output.text.tag_names("1.0"))
        self.assertIn("error", self.app.console.output.text.tag_names("2.0"))
        self.assertNotIn("disabled", self.bar.check_button.state())

    def test_pressing_the_button_starts_the_real_doctor_command(self):
        with mock.patch.object(self.run, "_start") as start:
            self.bar.check_button.invoke()
        command = start.call_args.args[0]
        self.assertEqual(command[command.index("-c") + 2], "doctor")
        self.assertIn("--stop-file", command)
        self.assertEqual(self.status(), "Running doctor...")
        self.run.set_idle("Ready")

    def test_failure_is_reported_with_the_exit_code(self):
        self.run.set_running("Starting...")
        self.run._start([sys.executable, "-c", "import sys; sys.exit(7)"])
        self.assertTrue(self.pump(lambda: "exit code 7" in self.text()))
        self.assertIn("code 7", self.status())

    def test_one_press_of_stop_asks_the_process_to_stop(self):
        child = (
            "import os, sys, time; p = os.path.join(os.environ['MRRSIM_DATA_DIR'], 'stop.request'); print('up', flush=True)\n"
            "while not os.path.exists(p): time.sleep(0.05)\n"
            "print('stopping', flush=True); sys.exit(130)"
        )
        self.run.utility = None
        self.run.set_running("Starting...")
        self.run._start([sys.executable, "-c", child])
        self.assertTrue(self.pump(lambda: "up" in self.text()))
        self.assertNotIn("disabled", self.bar.stop_button.state())
        with mock.patch.object(self.app.runner, "request_stop", wraps=self.app.runner.request_stop) as request:
            self.bar.stop_button.invoke()
        request.assert_called_once()
        self.assertEqual(self.status(), "Stopping...")
        self.assertTrue(self.pump(lambda: not self.app.runner.running and "finished" in self.text()))
        self.assertIn("stopping", self.text())
        self.assertEqual(self.status(), "Stopped")

    def test_stop_ends_a_doctor_run_too(self):
        child = (
            "import os, sys, time; p = os.path.join(os.environ['MRRSIM_DATA_DIR'], 'stop.request'); print('checking', flush=True)\n"
            "while not os.path.exists(p): time.sleep(0.05)\n"
            "sys.exit(130)"
        )
        self.run.utility = "doctor"
        self.run.set_running("Running doctor...")
        self.run._start([sys.executable, "-c", child])
        self.assertTrue(self.pump(lambda: "checking" in self.text()))
        self.run.stop()
        self.assertEqual(self.status(), "Stopping...")
        self.assertTrue(self.pump(lambda: not self.app.runner.running and "finished" in self.text()))
        self.assertEqual(self.status(), "Doctor stopped")

    def test_a_vehicle_count_that_is_not_a_number_or_out_of_range_is_refused(self):
        self.select("takeoff_land.py")
        for value in ("lots", "0", str(run_module.MAX_VEHICLES + 1)):
            self.settings.vehicles.set(value)
            with mock.patch.object(self.run, "_start") as start, mock.patch.object(run_module.messagebox, "showerror") as error:
                self.run.run()
            start.assert_not_called()
            self.assertIn("Vehicles must be a number", error.call_args.args[1], value)

    def iarc_project(self, mission=(1, 2, 3, 4)):
        """A project folder like IARC-10: a run.py and a mission_config.json flying `mission`. Returns run.py's info."""
        folder = Path(self._tmp.name) / "IARC-10"
        folder.mkdir()
        (folder / "run.py").write_text("print('flying')\n", encoding="utf-8")
        info = [{"id": n, "IP": f"127.0.0.{n}", "port": 5000 + n} for n in (1, 2, 3, 4)]
        doc = {"drones_in_mission": list(mission), "drone_info": info}
        (folder / "mission_config.json").write_text(json.dumps(doc), encoding="utf-8")
        return scripts.ScriptInfo("run.py", folder / "run.py", scripts.PROJECT, project=folder)

    def test_run_iarc_starts_one_drone_per_drone_in_the_mission(self):
        info = self.iarc_project(mission=(1, 2))
        started = []
        with mock.patch.object(self.app.scripts, "selected", return_value=info), \
                mock.patch.object(self.run, "_start", side_effect=started.append), \
                mock.patch.object(run_module, "iarc_ports_problem", return_value=None):
            self.run.run_iarc()
        self.assertEqual(started[0][started[0].index("--vehicles") + 1], "2")
        self.assertIn("in IARC mode: 2 drone(s)", self.text())
        self.run.set_idle("Ready")

    def test_run_iarc_flies_the_iarc_drone_at_the_drones_ips_whatever_the_vehicle_and_arguments_say(self):
        info = self.iarc_project()
        self.settings.vehicles.set(2)
        self.settings.script_args.set("-s")
        self.settings.cameras_off.set(True)                     # optional: passed on as for Run
        started = []
        with mock.patch.object(self.app.scripts, "selected", return_value=info), \
                mock.patch.object(self.run, "_start", side_effect=started.append), \
                mock.patch.object(run_module, "iarc_ports_problem", return_value=None):
            self.run.run_iarc()
        drones = run_module.iarc_drones(info.project)
        self.assertEqual(started, [run_module.iarc_command(self.cfg.source, info.path, drones, True,
                                                           self.settings.resolution.get(), project=info.project,
                                                           shown_here=True)])  # in the Simulator panel
        self.assertIn('in IARC mode: 4 drone(s) of the design "IARC Drone"', self.text())
        self.assertIn("127.0.0.4:5004", self.text())
        self.assertIn("IARC Drone", self.app.library.names())      # the shipped design was copied in
        self.assertIn("IARC Drone", self.settings.design_combo.cget("values"))
        self.assertIn("disabled", self.bar.iarc_button.state())
        self.run.set_idle("Ready")
        self.assertNotIn("disabled", self.bar.iarc_button.state())

    def test_run_iarc_refuses_a_file_outside_a_project_and_a_taken_port(self):
        self.select("takeoff_land.py")                               # an example: not in a project
        with mock.patch.object(self.run, "_start") as start, mock.patch.object(run_module.messagebox, "showerror") as error:
            self.run.run_iarc()
        start.assert_not_called()
        self.assertIn("project folder", error.call_args.args[1])
        info = self.iarc_project()
        with mock.patch.object(self.app.scripts, "selected", return_value=info), mock.patch.object(self.run, "_start") as start, \
                mock.patch.object(run_module.messagebox, "showerror") as error, \
                mock.patch.object(run_module, "iarc_ports_problem", return_value="In use: drone 2 (127.0.0.2:5002)"):
            self.run.run_iarc()
        start.assert_not_called()
        self.assertIn("drone 2 (127.0.0.2:5002)", error.call_args.args[1])

    def test_run_refuses_a_second_start_while_running(self):
        self.run.set_running("Starting...")
        self.run._start([sys.executable, "-c", "import time; time.sleep(30)"])
        self.root.update()
        self.select("takeoff_land.py")
        with mock.patch.object(self.app.runner, "start") as start:
            self.run.run()
        start.assert_not_called()
        self.app.runner.kill()
        self.pump(lambda: not self.app.runner.running, 10)


    def hardware(self, addresses):
        self.settings.hardware.set(True)
        self.settings._hardware_changed()
        self.settings.devices.set(addresses)

    def test_run_with_hardware_flies_the_devices_without_a_script_and_remembers_them(self):
        self.app.scripts.tree.selection_set(())  # no script needed
        self.root.update()
        self.hardware("192.168.4.30, 192.168.4.31")
        started = []
        with mock.patch.object(self.run, "_start", side_effect=started.append):
            self.run.run()
        command = started[0]
        self.assertEqual(command[command.index("-c") + 2], "up")
        self.assertEqual([command[i + 1] for i, word in enumerate(command) if word == "--device"],
                         ["192.168.4.30", "192.168.4.31"])
        self.assertIn("flying 2 vehicle(s) with the devices at 192.168.4.30, 192.168.4.31", self.text())
        self.assertEqual(hardware.load_devices(), "192.168.4.30, 192.168.4.31")
        self.run.set_idle("Ready")

    def test_bad_or_missing_device_addresses_are_refused_with_a_message(self):
        for typed, says in (("raspberrypi.local", "not an IPv4 address"), ("", "Type the address"),
                            ("192.168.4.30 192.168.4.30", "given twice")):
            self.hardware(typed)
            with mock.patch.object(self.run, "_start") as start, \
                    mock.patch.object(run_module.messagebox, "showerror") as error:
                self.run.run()
            start.assert_not_called()
            self.assertIn(says, error.call_args.args[1], typed)

    def test_the_doctor_with_hardware_checks_the_devices(self):
        self.hardware("192.168.4.30")
        with mock.patch.object(self.run, "_start") as start:
            self.bar.check_button.invoke()
        command = start.call_args.args[0]
        self.assertEqual(command[command.index("doctor") + 1:command.index("--stop-file")], ["--device", "192.168.4.30"])
        self.run.set_idle("Ready")


if __name__ == "__main__":
    unittest.main()
