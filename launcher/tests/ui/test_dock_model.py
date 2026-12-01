"""ui/dock/model.py and store.py: the layout as data and its file (no window)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mrrsim.ui.dock import model, store

SPECS = [model.PanelSpec("scripts", "Scripts", "left"), model.PanelSpec("simulator", "Simulator", "center"),
         model.PanelSpec("vehicles", "Vehicles", "center"), model.PanelSpec("run_settings", "Run settings", "center"),
         model.PanelSpec("console", "Console", "bottom"), model.PanelSpec("values", "Values", "right")]


def panels(layout):
    return {name: area.panels for name, area in layout.areas.items()}


class Model(unittest.TestCase):
    def setUp(self):
        self.layout = model.default_layout(SPECS, active={"center": "run_settings"})

    def test_the_default_puts_each_panel_in_its_area_in_order(self):
        self.assertEqual(panels(self.layout), {"left": ["scripts"], "center": ["simulator", "vehicles", "run_settings"],
                                               "right": ["values"], "bottom": ["console"]})
        self.assertEqual(self.layout.areas["center"].active, "run_settings")
        self.assertEqual(self.layout.areas["left"].active, "scripts")
        self.assertEqual(self.layout.closed, {})

    def test_sizes_grow_with_the_screens_scaling(self):
        small, big = model.default_layout(SPECS, 1.0), model.default_layout(SPECS, 1.5)
        self.assertEqual(big.areas["left"].size, round(small.areas["left"].size * 1.5))

    def test_moving_a_panel_to_another_area_makes_it_active_there(self):
        moved = model.move(self.layout, "console", "right", 0)
        self.assertEqual(moved.areas["right"].panels, ["console", "values"])
        self.assertEqual(moved.areas["right"].active, "console")
        self.assertEqual(moved.areas["bottom"].panels, [])
        self.assertIsNone(moved.areas["bottom"].active)
        self.assertEqual(self.layout.areas["bottom"].panels, ["console"])  # the old layout is left as it was

    def test_reordering_inside_an_area(self):
        to_end = model.move(self.layout, "simulator", "center", 3)
        self.assertEqual(to_end.areas["center"].panels, ["vehicles", "run_settings", "simulator"])
        to_front = model.move(self.layout, "run_settings", "center", 0)
        self.assertEqual(to_front.areas["center"].panels, ["run_settings", "simulator", "vehicles"])
        same_place = model.move(self.layout, "vehicles", "center", 2)  # dropped just after itself
        self.assertEqual(same_place.areas["center"].panels, ["simulator", "vehicles", "run_settings"])

    def test_closing_the_active_tab_activates_its_neighbor_and_remembers_the_area(self):
        closed = model.close(self.layout, "run_settings")
        self.assertEqual(closed.areas["center"].panels, ["simulator", "vehicles"])
        self.assertEqual(closed.areas["center"].active, "vehicles")
        self.assertEqual(closed.closed, {"run_settings": "center"})
        self.assertFalse(model.is_showing(closed, "run_settings"))
        first = model.close(model.activate(self.layout, "simulator"), "simulator")
        self.assertEqual(first.areas["center"].active, "vehicles")

    def test_reopening_goes_back_to_the_area_it_was_closed_in(self):
        moved = model.close(model.move(self.layout, "values", "left"), "values")
        reopened = model.reopen(moved, "values", SPECS)
        self.assertEqual(reopened.areas["left"].panels, ["scripts", "values"])
        self.assertTrue(model.is_showing(reopened, "values"))
        self.assertEqual(reopened.closed, {})

    def test_reopening_an_open_panel_only_activates_it(self):
        reopened = model.reopen(self.layout, "simulator", SPECS)
        self.assertEqual(panels(reopened), panels(self.layout))
        self.assertEqual(reopened.areas["center"].active, "simulator")

    def test_moving_a_closed_panel_opens_it(self):
        moved = model.move(model.close(self.layout, "values"), "values", "bottom")
        self.assertEqual(moved.areas["bottom"].panels, ["console", "values"])
        self.assertEqual(moved.closed, {})

    def test_reconcile_drops_unknown_and_repeated_panels_and_adds_missing_ones(self):
        layout = model.Layout({"left": model.AreaState(["scripts", "old_panel", "scripts"], "old_panel", 300),
                               "center": model.AreaState(["simulator"], "simulator", 0),
                               "bottom": model.AreaState(["console"], "console", -5),
                               "floating": model.AreaState(["values"], "values", 10)},
                              closed={"vehicles": "center", "gone": "left", "values": "nowhere"})
        fixed = model.reconcile(layout, SPECS)
        self.assertEqual(panels(fixed), {"left": ["scripts"], "center": ["simulator", "run_settings"],
                                         "right": ["values"], "bottom": ["console"]})
        self.assertEqual(fixed.areas["left"].active, "scripts")
        self.assertEqual(fixed.closed, {"vehicles": "center"})
        self.assertGreater(fixed.areas["bottom"].size, 0)
        self.assertGreater(fixed.areas["right"].size, 0)

    def test_reconcile_keeps_side_areas_inside_the_screen(self):
        layout = self.layout
        layout.areas["left"].size, layout.areas["bottom"].size = 5000, 5000
        fixed = model.reconcile(layout, SPECS, room=(1000, 800))
        self.assertEqual(fixed.areas["left"].size, int(1000 * model.MAX_SHARE))
        self.assertEqual(fixed.areas["bottom"].size, int(800 * model.MAX_SHARE))

    def test_json_round_trip_with_the_window_geometry(self):
        layout = model.close(self.layout, "values")
        layout.geometry, layout.zoomed = "1400x900+-8+20", True
        again = model.from_json(json.loads(json.dumps(model.to_json(layout))))
        self.assertEqual(again, layout)

    def test_files_that_are_not_layouts_are_refused(self):
        good = model.to_json(self.layout)
        for bad in (None, [], {**good, "version": 99}, {**good, "areas": []}, {**good, "zoomed": "yes"},
                    {**good, "areas": {"left": {"panels": "scripts"}}}, {**good, "closed": {"values": 3}},
                    {**good, "areas": {"left": {"panels": [], "size": True}}}):
            with self.assertRaises(ValueError, msg=bad):
                model.from_json(bad)


class Store(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.file = Path(self._tmp.name) / "sub" / "layout.json"
        patch = mock.patch.dict(os.environ, {"MRRSIM_LAYOUT_FILE": str(self.file)})
        patch.start()
        self.addCleanup(patch.stop)

    def test_no_file_gives_the_starting_layout(self):
        self.assertEqual(store.load(SPECS, active={"center": "vehicles"}),
                         model.default_layout(SPECS, active={"center": "vehicles"}))

    def test_a_saved_layout_is_loaded_back(self):
        layout = model.move(model.default_layout(SPECS), "console", "left")
        layout.geometry = "1200x800+10+10"
        store.save(layout)
        self.assertEqual(store.load(SPECS), layout)
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])  # no temp file left behind

    def test_damaged_outdated_or_other_version_files_give_the_starting_layout(self):
        self.file.parent.mkdir(parents=True)
        for text in ("{not json", json.dumps({"version": 0, "areas": {}}), "ÿþ"):
            self.file.write_text(text, encoding="utf-8")
            self.assertEqual(store.load(SPECS), model.default_layout(SPECS), text)

    def test_a_file_with_an_old_panel_is_fitted_to_todays_panels(self):
        data = model.to_json(model.default_layout(SPECS))
        data["areas"]["left"]["panels"] = ["scripts", "retired"]
        self.file.parent.mkdir(parents=True)
        self.file.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(store.load(SPECS).areas["left"].panels, ["scripts"])

    def test_a_file_that_cannot_be_written_is_left_alone(self):
        with mock.patch.object(Path, "write_text", side_effect=PermissionError("denied")):
            store.save(model.default_layout(SPECS))  # no error
        self.assertFalse(self.file.exists())

    def test_the_window_opens_where_it_was_unless_that_monitor_is_gone(self):
        self.assertEqual(store.window_geometry("1400x900+-8+20", 1900, 1000, lambda *r: True), "1400x900+-8+20")
        self.assertEqual(store.window_geometry("1400x900+3000+20", 1900, 1000, lambda *r: False), "1400x900")
        self.assertEqual(store.window_geometry("2400x1300+0+0", 1900, 1000, lambda *r: True), "1900x1000+0+0")
        for bad in ("", "big", "1400x900", "0x900+0+0"):
            self.assertIsNone(store.window_geometry(bad, 1900, 1000, lambda *r: True), bad)


if __name__ == "__main__":
    unittest.main()
