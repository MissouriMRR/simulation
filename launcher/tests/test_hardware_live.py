"""Hardware in the loop end to end, with this PC standing in for the device: the whole
simulator, a MAVLink connection to this PC's network address, the launcher's connected and disconnected lines, and a
picture at the camera's port. Off by default: MRRSIM_HIL_TESTS=1 turns it on. It needs WSL with the images, the
Unreal build and the firewall rules (tools/hil_firewall.ps1 add)."""
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from mrrsim.core import hardware, paths
from mrrsim.scene import camerastream, scenecheck

PICTURE_PORT = 5601


@unittest.skipUnless(os.environ.get("MRRSIM_HIL_TESTS") == "1", "set MRRSIM_HIL_TESTS=1 to fly the simulator with this PC as the device")
class ThisPcAsTheDevice(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        doc = scenecheck.load_jsonc(paths.repo_root() / "sim_config" / "robot_ardu_quadrotor.jsonc")
        camera = next(s for s in doc["sensors"] if s["id"] == "DownCamera")
        camera[camerastream.STREAM_KEY] = {"enabled": True, "port": PICTURE_PORT, "fps": 2}
        (tmp / "vehicles").mkdir()
        (tmp / "vehicles" / "HIL Test.jsonc").write_text(json.dumps(doc), encoding="utf-8")
        self.stop_file = tmp / "stop.request"
        self.pc = hardware.pc_address_for("8.8.8.8")  # this PC's network address (no packet is sent)
        env = dict(os.environ, MRRSIM_VEHICLES_DIR=str(tmp / "vehicles"))
        self.launcher = subprocess.Popen(
            [sys.executable, "-m", "mrrsim", "up", "--device", self.pc, "--design", "HIL Test",
             "--stop-file", str(self.stop_file)],
            cwd=paths.repo_root() / "launcher", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(self.stop)
        self.lines: queue.Queue[str] = queue.Queue()
        self.said: list[str] = []
        threading.Thread(target=lambda: [self.lines.put(line) for line in self.launcher.stdout], daemon=True).start()

    def stop(self):
        self.stop_file.touch()
        try:
            self.launcher.wait(timeout=120)
        except subprocess.TimeoutExpired:
            self.launcher.kill()

    def wait_for(self, text, seconds):
        """Wait until the launcher has said `text`; fails with everything it said if it does not in time."""
        end = time.monotonic() + seconds
        while not any(text in line for line in self.said):
            try:
                self.said.append(self.lines.get(timeout=max(0.1, end - time.monotonic())))
            except queue.Empty:
                self.fail(f"the launcher did not say {text!r} in {seconds} s:\n" + "".join(self.said))

    def test_a_device_flies_its_vehicle_and_gets_its_pictures(self):
        from pymavlink import mavutil

        sys.path.insert(0, str(paths.repo_root() / "containers" / "script"))
        import mrrsim_camera

        self.wait_for(f"vehicle 0: MAVLink tcp:{self.pc}:5762; pictures of DownCamera to {self.pc}:{PICTURE_PORT}", 600)
        link = mavutil.mavlink_connection(f"tcp:{self.pc}:5762")
        self.assertIsNotNone(link.wait_heartbeat(timeout=60), "no heartbeat")
        self.wait_for(" connected", 10)
        receiver = mrrsim_camera.CameraReceiver(PICTURE_PORT)
        try:
            self.assertIsNotNone(receiver.get(timeout=30), "no picture")
        finally:
            receiver.close()
        link.close()
        self.wait_for(" disconnected", 10)


if __name__ == "__main__":
    unittest.main()
