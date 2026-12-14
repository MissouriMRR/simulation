"""ui/vehicles/model3d.py: the vehicle as a wireframe model, the camera that looks at it, picking and the tile icons
(no window)."""
import math
import unittest

from mrrsim.core import paths
from mrrsim.designs import vehicle_schema as vs
from mrrsim.scene import scenecheck
from mrrsim.ui.vehicles import model3d

QUAD = scenecheck.load_jsonc(paths.repo_root() / "sim_config" / "robot_ardu_quadrotor.jsonc")


def points(part):
    return [p for segment in part.segments for p in segment]


def middle(part):
    pts = points(part)
    return tuple(sum(p[i] for p in pts) / len(pts) for i in range(3))


class Model(unittest.TestCase):
    def setUp(self):
        self.parts = {part.key: part for part in model3d.parts(QUAD)}

    def test_every_link_joint_sensor_and_actuator_is_a_part(self):
        for section in ("links", "joints", "sensors", "actuators"):
            for index in range(len(QUAD[section])):
                self.assertIn((section, index), self.parts, (section, index))

    def test_a_rotor_is_where_its_origin_puts_it_and_a_link_is_its_physics_shape(self):
        rotor = self.parts[("actuators", 0)]                    # Prop_FL_actuator at 0.253 -0.253 -0.01
        for got, want in zip(middle(rotor), (0.253, -0.253, -0.01)):
            self.assertAlmostEqual(got, want, places=2)                # its blades sit a little above the motor
        frame = points(self.parts[("links", 0)])               # the Frame: a 0.180 x 0.110 x 0.040 box
        self.assertAlmostEqual(max(p[0] for p in frame) - min(p[0] for p in frame), 0.18)
        self.assertAlmostEqual(max(p[2] for p in frame) - min(p[2] for p in frame), 0.04)
        prop = points(self.parts[("links", 1)])                # Prop_FL: a cylinder of radius 0.1143
        self.assertAlmostEqual(max(p[1] for p in prop) - min(p[1] for p in prop), 2 * 0.1143, places=3)

    def test_a_joint_joins_its_two_links_and_a_sensor_sits_on_its_link(self):
        (a, b), = self.parts[("joints", 0)].segments           # Frame -> Prop_FL
        self.assertEqual(a, (0.0, 0.0, 0.0))
        self.assertEqual(b, (0.253, -0.253, -0.01))
        doc = {"links": [{"name": "Arm", "inertial": {"origin": {"xyz": "1 0 0"}}}],
               "sensors": [{"id": "G", "type": "gps", "parent-link": "Arm", "origin": {"xyz": "0 2 0"}}]}
        gps = model3d.parts(doc)[1]
        self.assertAlmostEqual(min(p[1] for p in points(gps)), 2 - 0.03)   # its link's place plus its own
        self.assertAlmostEqual(min(p[0] for p in points(gps)), 1 - 0.03)

    def test_rotation_turns_a_part(self):
        doc = {"sensors": [{"id": "C", "type": "camera", "origin": {"xyz": "0 0 0", "rpy-deg": "0 0 90"}}]}
        camera = model3d.parts(doc)[0]
        self.assertGreater(max(p[1] for p in points(camera)), max(p[0] for p in points(camera)))  # it looks right (+y)

    def test_every_part_of_the_parts_panel_has_a_shape_of_its_own(self):
        cube = model3d.box(0.02, 0.02, 0.02)
        for _group, types in vs.palette():
            for bt in types:
                if bt.section in ("sensors", "actuators"):
                    self.assertNotEqual(model3d.shape(bt.section, bt.type), cube, bt.title)

    def test_a_switched_off_part_is_marked_and_bad_values_do_not_break_the_model(self):
        doc = {"links": [{"name": "L", "inertial": {"origin": {"xyz": "one two"}}}], "sensors": [
            {"id": "I", "type": "imu", "enabled": False, "origin": "nowhere"}, "not a part"], "joints": "none"}
        found = model3d.parts(doc)
        self.assertEqual([p.key for p in found], [("links", 0), ("sensors", 0)])
        self.assertFalse(found[1].enabled)


class Camera(unittest.TestCase):
    def setUp(self):
        self.parts = model3d.parts(QUAD)
        self.camera = model3d.Camera()
        self.camera.fit(self.parts)

    def test_it_frames_the_body_from_in_front_and_above(self):
        for v in self.camera.target:                           # the chase camera sensor 10 m behind is left out
            self.assertAlmostEqual(v, 0.0, places=2)
        eye = self.camera.position
        self.assertGreater(eye[0], 0)
        self.assertLess(eye[2], 0)
        target = self.camera.target
        self.assertAlmostEqual(math.degrees(math.atan2(target[2] - eye[2], eye[0] - target[0])), model3d.START_ELEVATION)

    def test_the_target_is_in_the_middle_of_the_view_and_the_drones_left_is_on_the_right(self):
        x, y = self.camera.project(self.camera.target, 800, 600)
        self.assertAlmostEqual(x, 400.0)
        self.assertAlmostEqual(y, 300.0)
        left = self.camera.project((0.0, -0.2, 0.0), 800, 600)      # NED: -y is the drone's left
        above = self.camera.project((0.0, 0.0, -0.2), 800, 600)
        self.assertGreater(left[0], 400)                            # seen from the front
        self.assertLess(above[1], 300)

    def test_turning_and_zooming_stay_in_their_limits(self):
        self.camera.turn(100, 0)
        self.assertAlmostEqual(self.camera.yaw, (model3d.START_YAW + 100 * model3d.TURN_DEG_PER_PX) % 360)
        self.camera.turn(0, 10_000)                                    # dragging down: over the vehicle
        self.assertEqual(self.camera.elevation, 89.0)
        self.camera.turn(0, -100_000)                                  # dragging up: under it
        self.assertEqual(self.camera.elevation, -89.0)
        distance = self.camera.distance
        self.camera.zoom(1)
        self.assertAlmostEqual(self.camera.distance, distance * model3d.ZOOM_STEP)
        self.camera.zoom(-1000)
        self.assertEqual(self.camera.distance, model3d.MAX_DISTANCE_M)
        self.camera.zoom(1000)
        self.assertEqual(self.camera.distance, model3d.MIN_DISTANCE_M)

    def test_a_point_behind_the_camera_is_not_drawn(self):
        eye = self.camera.position
        behind = tuple(2 * e - t for e, t in zip(eye, self.camera.target))
        self.assertIsNone(self.camera.project(behind, 800, 600))

    def test_picking_finds_the_part_nearest_the_point_within_reach(self):
        rotor = next(p for p in self.parts if p.key == ("actuators", 2))
        a, b = rotor.segments[0]
        pa, pb = self.camera.project(a, 800, 600), self.camera.project(b, 800, 600)
        x, y = (pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2
        self.assertEqual(model3d.pick(self.parts, self.camera, 800, 600, x, y, 6), ("actuators", 2))
        self.assertIsNone(model3d.pick(self.parts, self.camera, 800, 600, 2, 598, 6))

    def test_an_empty_design_is_framed_at_the_origin(self):
        camera = model3d.Camera()
        camera.fit([])
        self.assertEqual((camera.target, camera.distance), ((0.0, 0.0, 0.0), 1.0))


class Icons(unittest.TestCase):
    def test_every_tile_has_an_icon_inside_its_square(self):
        for _group, types in vs.palette():
            for bt in types:
                lines = model3d.icon(bt.section, bt.type, 40)
                self.assertTrue(lines, bt.title)
                for line in lines:
                    for v in line:
                        self.assertTrue(-0.01 <= v <= 40.01, (bt.title, line))


if __name__ == "__main__":
    unittest.main()
