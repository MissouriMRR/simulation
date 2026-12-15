"""A hardware run (`mrrsim up --device ...`): the command-line options, and what the session
tells and watches while the devices fly."""
import argparse
import io
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest import mock

from mrrsim import cli
from mrrsim.core import config, paths
from mrrsim.runtime import doctor, session

from .test_hardware import PROC_NET_TCP


def default_config() -> config.Config:
    return config.load(paths.repo_root() / "config" / "mrrsim.toml")


def options(**kw) -> argparse.Namespace:
    base = dict(device=None, script=None, project=None, vehicles=None, script_args=None, per_vehicle=False,
                copy_env=None, no_script=False)
    base.update(kw)
    return argparse.Namespace(**base)


class Options(unittest.TestCase):
    def apply(self, args, networks=None):
        out = io.StringIO()
        with mock.patch.object(cli.hardware, "local_networks", return_value=networks), redirect_stdout(out):
            devices = cli._apply_devices(args)
        return devices, out.getvalue()

    def test_one_vehicle_per_device_and_no_script(self):
        args = options(device=["192.168.4.30", "192.168.4.31"])
        devices, _said = self.apply(args)
        self.assertEqual(devices, ["192.168.4.30", "192.168.4.31"])
        self.assertEqual((args.vehicles, args.no_script), (2, True))

    def test_without_devices_nothing_changes(self):
        args = options(vehicles=3)
        self.assertEqual(self.apply(args)[0], [])
        self.assertEqual((args.vehicles, args.no_script), (3, False))

    def test_a_vehicle_count_that_disagrees_is_an_error(self):
        with self.assertRaisesRegex(config.ConfigError, "--vehicles 3 with 2 device"):
            self.apply(options(device=["192.168.4.30", "192.168.4.31"], vehicles=3))
        self.assertEqual(self.apply(options(device=["192.168.4.30"], vehicles=1))[0], ["192.168.4.30"])

    def test_the_script_options_are_refused(self):
        with self.assertRaises(config.ConfigError) as caught:
            self.apply(options(device=["192.168.4.30"], script="a.py", script_args="-x", per_vehicle=True))
        self.assertIn("--script, --script-args, --per-vehicle cannot be used", str(caught.exception))

    def test_a_bad_address_is_an_error_of_the_command_line(self):
        with mock.patch.object(cli.config, "load", return_value=default_config()), \
                mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(cli.main(["up", "--device", "raspberrypi.local"]), 2)
        self.assertIn("'raspberrypi.local' is not an IPv4 address", err.getvalue())

    def test_a_device_off_this_computers_networks_gets_a_warning(self):
        import ipaddress

        networks = [ipaddress.IPv4Network("192.168.4.0/24")]
        _devices, said = self.apply(options(device=["192.168.4.30", "10.0.0.7"]), networks)
        self.assertIn("warning: 10.0.0.7 is on none of this computer's networks", said)
        self.assertNotIn("192.168.4.30 is on none", said)
        self.assertNotIn("warning", self.apply(options(device=["10.0.0.7"]), None)[1])  # Windows did not answer

    def test_run_has_no_device_option(self):
        with mock.patch("sys.stderr", new_callable=io.StringIO), self.assertRaises(SystemExit):
            cli.build_parser().parse_args(["run", "a.py", "--device", "192.168.4.30"])
        args = cli.build_parser().parse_args(["up", "--device", "192.168.4.30", "--device", "192.168.4.31"])
        self.assertEqual(args.device, ["192.168.4.30", "192.168.4.31"])


class Watching(unittest.TestCase):
    def setUp(self):
        cfg = default_config()
        cfg.sitl.vehicles = 2
        cfg.scene.camera_streams = [{"vehicle": 0, "camera": "Down", "host": "192.168.4.30", "port": 5600},
                                    {"vehicle": 1, "camera": "Down", "host": "192.168.4.31", "port": 5600}]
        self.sess = session.Session(cfg, dry_run=True, devices=["192.168.4.30", "192.168.4.31"])

    def test_each_device_is_told_where_to_connect_and_where_its_pictures_go(self):
        with mock.patch.object(session.hardware, "pc_address_for", return_value="192.168.4.20"), \
                self.assertLogs(session.LOG, "INFO") as logs:
            self.sess._say_device_addresses()
        self.assertEqual([r.getMessage() for r in logs.records], [
            "vehicle 0: MAVLink tcp:192.168.4.20:5762; pictures of Down to 192.168.4.30:5600",
            "vehicle 1: MAVLink tcp:192.168.4.20:5772; pictures of Down to 192.168.4.31:5600"])

    def watch(self, text, before):
        result = subprocess.CompletedProcess([], 0, text, "")
        with mock.patch.object(session.wsl, "run", return_value=result) as run, \
                self.assertLogs(session.LOG, "INFO") as logs:
            session.LOG.info("start")
            now = self.sess._report_connections(before)
        self.assertEqual(run.call_args.args[1][-1], "cat /proc/net/tcp /proc/net/tcp6 2>/dev/null")
        return now, [r.getMessage() for r in logs.records][1:]

    def test_devices_that_connect_and_leave_are_reported(self):
        nobody = {0: set(), 1: set()}
        now, said = self.watch(PROC_NET_TCP, nobody)
        self.assertEqual(now, {0: {"127.0.0.1"}, 1: {"127.0.0.1"}})
        self.assertEqual(said, ["vehicle 0: 127.0.0.1 connected", "vehicle 1: 127.0.0.1 connected"])
        header = PROC_NET_TCP.splitlines()[0]
        now, said = self.watch(header, now)
        self.assertEqual(said, ["vehicle 0: 127.0.0.1 disconnected", "vehicle 1: 127.0.0.1 disconnected"])

    def test_no_answer_from_wsl_changes_nothing(self):
        before = {0: {"192.168.4.30"}, 1: set()}
        now, said = self.watch("", before)
        self.assertEqual((now, said), (before, []))

    def test_the_idle_run_watches_the_devices_until_unreal_exits(self):
        self.sess.dry = False
        self.sess.unreal = mock.Mock(alive=mock.Mock(side_effect=[True, True, False]))
        clock = iter(range(1000, 2000, 3))  # seconds since boot, as monotonic() counts
        with mock.patch.object(session.time, "sleep"), \
                mock.patch.object(session.time, "monotonic", side_effect=lambda: next(clock)), \
                mock.patch.object(self.sess, "_say_device_addresses") as told, \
                mock.patch.object(self.sess, "_report_connections", side_effect=lambda before: before) as watched, \
                mock.patch.object(self.sess.podman, "is_running", return_value=True), \
                self.assertLogs(session.LOG, "INFO"):
            self.sess._idle()
        told.assert_called_once()
        self.assertEqual(watched.call_count, 2)

    def test_a_script_run_does_not_watch(self):
        self.sess.devices, self.sess.dry = [], False
        self.sess.unreal = mock.Mock(alive=mock.Mock(side_effect=[True, False]))
        with mock.patch.object(session.time, "sleep"), \
                mock.patch.object(self.sess, "_report_connections") as watched, \
                mock.patch.object(self.sess.podman, "is_running", return_value=True), \
                self.assertLogs(session.LOG, "INFO"):
            self.sess._idle()
        watched.assert_not_called()


class Doctor(unittest.TestCase):
    def firewall(self, stdout, code=0, stderr=""):
        result = subprocess.CompletedProcess([], code, stdout, stderr)
        with mock.patch.object(doctor.subprocess, "run", return_value=result) as run:
            checks = doctor._firewall(["192.168.4.30", "192.168.4.31"])
        command = run.call_args.args[0]
        self.assertEqual(command[-3:], ["check", "192.168.4.30", "192.168.4.31"])
        self.assertEqual(command[command.index("-File") + 1], str(paths.hil_firewall_script()))
        return [(c.name, c.status, c.detail) for c in checks], checks

    def test_both_rules_and_private_networks_pass(self):
        found, _ = self.firewall("windows=yes\nwsl=yes\nnetwork 192.168.4.30=Private\nnetwork 192.168.4.31=unknown\n")
        self.assertEqual([(n, s) for n, s, _d in found], [("firewall", doctor.OK)])

    def test_a_missing_rule_fails_and_says_how_to_add_it(self):
        found, checks = self.firewall("windows=yes\nwsl=no\n")
        self.assertEqual(found[0][:2], ("firewall", doctor.FAIL))
        self.assertIn("WSL's Hyper-V firewall", found[0][2])
        self.assertNotIn("Windows Defender", found[0][2])
        self.assertIn("hil_firewall.ps1\" add", checks[0].hint)

    def test_a_public_network_is_a_warning(self):
        found, checks = self.firewall("windows=yes\nwsl=yes\nnetwork 192.168.4.30=Public\n")
        self.assertEqual(found[1], ("device network", doctor.WARN,
                                    "192.168.4.30 is reached through a Public network: the firewall rules are for "
                                    "Private networks only"))
        self.assertIn("Private", checks[1].hint)

    def test_a_check_that_cannot_run_is_a_warning(self):
        found, _ = self.firewall("", code=1, stderr="Find-NetRoute: no\nboom")
        self.assertEqual(found, [("firewall", doctor.WARN, "could not check the firewall rules: boom")])

    def test_the_doctor_checks_a_hardware_run_without_a_script(self):
        args = cli.build_parser().parse_args(["doctor", "--device", "192.168.4.30", "--device", "192.168.4.31"])
        cfg = default_config()
        with mock.patch.object(cli.doctor, "run_checks", return_value=[]) as run, redirect_stdout(io.StringIO()):
            self.assertEqual(cli.cmd_doctor(cfg, args), 0)
        self.assertEqual(run.call_args.kwargs, {"script": False, "devices": ["192.168.4.30", "192.168.4.31"]})
        self.assertEqual(cfg.sitl.vehicles, 2)

    def test_run_checks_adds_the_firewall_only_for_devices(self):
        quick = dict(_windows=None, _ram=None, _gpu=None, _disk=None, _ports=None)
        with mock.patch.multiple(doctor, **{name: mock.Mock(return_value=doctor.Check(name, doctor.OK, ""))
                                            for name in quick}), \
                mock.patch.object(doctor, "_wsl", return_value=([], False)), \
                mock.patch.object(doctor, "_firewall", return_value=[doctor.Check("firewall", doctor.OK, "")]) as wall:
            plain = doctor.run_checks(default_config(), unreal=False, scene=False, script=False)
            hardware_run = doctor.run_checks(default_config(), unreal=False, scene=False, script=False,
                                             devices=["192.168.4.30"])
        self.assertNotIn("firewall", [c.name for c in plain])
        self.assertEqual(hardware_run[-1].name, "firewall")
        wall.assert_called_once_with(["192.168.4.30"])


if __name__ == "__main__":
    unittest.main()
