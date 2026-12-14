"""freecam_server.py with a fake simulator: the angle math, the camera cycle, and the UDP messages."""
import json
import socket
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import freecam_server as fs  # noqa: E402


def camera(name, streaming=True):
    return {"id": name, "type": "camera", "capture-settings": [{"image-type": 0, "streaming-enabled": streaming}]}


SCENE = {"actors": [
    {"type": "robot", "name": "Drone1", "robot-config": {"sensors": [camera("Chase"), camera("DownCamera", False)]}},
    {"type": "robot", "name": "Drone2", "robot-config": {"sensors": [camera("Chase")]}},
    {"type": "robot", "name": "FreeCam", "robot-config": {"sensors": [camera("FreeCamCamera")]}},
    {"type": "env_actor", "name": "Tree"},
]}


class Angles(unittest.TestCase):
    def test_a_rotation_comes_back_as_the_same_angles(self):
        for angles in ((0, 0, 0), (0, -20, 0), (0, -45, -90), (5, 30, 170)):
            back = fs.euler(fs.quaternion(*angles))
            for got, want in zip(back, angles):
                self.assertAlmostEqual(got, want, places=6)


class Controller(unittest.TestCase):
    def setUp(self):
        self.world = mock.Mock(get_configuration=mock.Mock(return_value=SCENE))
        self.robot, self.drone = mock.Mock(), mock.Mock()
        self.drone.get_ground_truth_pose.return_value = {"translation": {"x": 10, "y": 0, "z": -15},
                                                         "rotation": fs.quaternion(0, 0, 90)}       # heading east
        self.c = fs.Controller(self.robot, self.drone, "Drone1", self.world, lambda x, y, z, q: (x, y, z, q))

    def cycle(self, step=1):
        return self.c.handle({"cmd": "cycle", "step": step})

    def test_the_streamed_cameras_in_scene_order(self):
        self.assertEqual(fs.streaming_cameras(SCENE), [("Drone1", "Chase"), ("Drone2", "Chase"), ("FreeCam", "FreeCamCamera")])

    def test_it_starts_on_chase_camera_following_the_first_drone_from_behind_and_above(self):
        self.c.start()
        self.assertEqual(self.world.switch_streaming_view.call_count, 2)                 # Drone1 -> Drone2 -> FreeCam
        self.c.tick()
        (x, y, z, q), _reset = self.robot.set_pose.call_args.args
        self.assertAlmostEqual(x, 10)
        self.assertAlmostEqual(y, -fs.CHASE_BEHIND_M)                                     # behind it: to the west
        self.assertAlmostEqual(z, -15 - fs.CHASE_ABOVE_M)
        self.assertAlmostEqual(fs.euler(q)[2], 90)

    def test_tab_goes_chase_drone_free_and_shift_tab_back(self):
        self.c.start()
        self.assertEqual(self.cycle(), {"mode": "drone"})
        self.assertEqual(self.world.switch_streaming_view.call_count, 3)                 # FreeCam -> Drone1
        free = self.cycle()
        self.assertEqual(free["mode"], "free")
        self.assertEqual(self.world.switch_streaming_view.call_count, 5)                 # Drone1 -> Drone2 -> FreeCam
        self.assertEqual(self.cycle(), {"mode": "chase"})
        self.assertEqual(self.world.switch_streaming_view.call_count, 5)                 # FreeCam already
        self.assertEqual(self.cycle(-1)["mode"], "free")
        self.assertEqual(self.cycle(-1), {"mode": "drone"})

    def test_free_camera_starts_where_chase_camera_is_and_only_it_is_flown(self):
        self.c.start()
        free = self.cycle(-1)
        for got, want in zip(free["pose"], [10, -fs.CHASE_BEHIND_M, -15 - fs.CHASE_ABOVE_M, 0, fs.CHASE_PITCH_DEG, 90]):
            self.assertAlmostEqual(got, want)
        self.robot.set_pose.reset_mock()
        self.c.tick()
        self.robot.set_pose.assert_not_called()                                            # it no longer follows
        self.assertIsNone(self.c.handle({"cmd": "pose", "pose": [1, 2, -3, 0, -20, 90]}))
        (x, y, z, q), reset = self.robot.set_pose.call_args.args
        self.assertEqual((x, y, z, reset), (1, 2, -3, True))
        self.assertAlmostEqual(fs.euler(q)[2], 90)
        self.cycle()                                                                       # Chase camera
        self.robot.set_pose.reset_mock()
        self.c.handle({"cmd": "pose", "pose": [1, 2, -3, 0, 0, 0]})
        self.robot.set_pose.assert_not_called()

    def test_without_a_shown_drone_camera_tab_skips_drone_camera(self):
        scene = {"actors": [SCENE["actors"][0] | {"robot-config": {"sensors": [camera("DownCamera", False)]}},
                            SCENE["actors"][2]]}
        world = mock.Mock(get_configuration=mock.Mock(return_value=scene))
        c = fs.Controller(self.robot, self.drone, "Drone1", world, lambda x, y, z, q: (x, y, z, q))
        c.start()
        self.assertEqual([c.handle({"cmd": "cycle", "step": 1})["mode"] for _ in range(3)], ["free", "chase", "free"])

    def test_an_unknown_command_is_answered_with_an_error(self):
        self.assertIn("unknown command", self.c.handle({"cmd": "dance"})["error"])


class OverUdp(unittest.TestCase):
    def test_a_cycle_is_answered_and_a_bad_message_does_not_stop_it(self):
        controller = mock.Mock()
        controller.handle.side_effect = [ValueError("bad"), {"mode": "chase"}]
        controller.tick.side_effect = RuntimeError("drone gone")                    # a failed chase is logged too
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        server.bind(("127.0.0.1", 0))
        stop, logged = threading.Event(), []
        thread = threading.Thread(target=fs.serve, args=(controller, server, stop, logged.append), daemon=True)
        thread.start()
        client = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        client.settimeout(3)
        try:
            client.sendto(b'{"cmd": "x"}', server.getsockname())
            self.assertIn("ValueError", json.loads(client.recv(4096))["error"])
            client.sendto(b'{"cmd": "cycle"}', server.getsockname())
            self.assertEqual(json.loads(client.recv(4096)), {"mode": "chase"})
        finally:
            stop.set()
            thread.join(3)
            client.close()
            server.close()
        self.assertTrue(logged)

    def test_without_a_free_camera_in_the_scene_nothing_is_started(self):
        world = mock.Mock(get_configuration=mock.Mock(return_value={"actors": SCENE["actors"][:2]}))
        logged = []
        self.assertIsNone(fs.start(mock.Mock(), world, 0, logged.append))
        self.assertIn("has none", logged[0])


if __name__ == "__main__":
    unittest.main()
