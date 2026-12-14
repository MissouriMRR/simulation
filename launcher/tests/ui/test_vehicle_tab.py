"""The Vehicle window (the vehicle designer) and its link to Run settings. These create real (hidden) Tk windows, so they only run when
MRRSIM_GUI_TESTS=1 and are meant to be started on a hidden desktop (see window_fixture.py)."""
import json
import os
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest
from pathlib import Path
from unittest import mock

from mrrsim.core import config, paths
from mrrsim.designs import vehicle_design as vd, vehicle_schema as vs
from mrrsim.scene import camerastream, scenecheck
from mrrsim.ui import app as window
from mrrsim.ui.common import colors
from mrrsim.ui.run.commands import PROVIDED_CHOICE
from mrrsim.ui.vehicles import model3d, vehicle_tab

GUI = os.environ.get("MRRSIM_GUI_TESTS") == "1"


def settle(root, times=5):
    for _ in range(times):
        root.update()


def descendants(widget):
    for child in widget.winfo_children():
        yield child
        yield from descendants(child)


@unittest.skipUnless(GUI, "set MRRSIM_GUI_TESTS=1 (and run on a hidden desktop) to test the real window")
class Tab(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.vehicles = self.tmp / "vehicles"
        patches = mock.patch.dict("os.environ", {
            "MRRSIM_USER_SCRIPTS": str(self.tmp / "mine"), "MRRSIM_DATA_DIR": str(self.tmp / "data"),
            "MRRSIM_VEHICLES_DIR": str(self.vehicles)})
        patches.start()
        self.addCleanup(patches.stop)
        self.addCleanup(self._tmp.cleanup)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.destroy)
        wd = mock.patch.object(paths, "work_dir", return_value=self.tmp / "work")
        wd.start()
        self.addCleanup(wd.stop)
        self.cfg = config.load(paths.repo_root() / "config" / "mrrsim.toml")
        # these tests start from an empty designs folder; the shipped designs (the IARC Drone) are tested in
        # test_vehicle_design.py and test_app.py
        shipped = mock.patch.object(vd.Library, "ensure_shipped", return_value=[])
        shipped.start()
        self.addCleanup(shipped.stop)
        self.app = window.App(self.root, self.cfg)
        self.tab = self.app.vehicles_tab
        self.root.deiconify()
        self.app.vehicle_window.show()
        settle(self.root)

    # helpers ---------------------------------------------------------------------------------------
    def destroy(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass  # the test closed the window itself

    def duplicate(self, name="My quad"):
        with mock.patch.object(vehicle_tab.simpledialog, "askstring", return_value=name):
            self.tab.duplicate_design()
        settle(self.root)
        return self.tab.design

    def item_of(self, ref):
        return self.tab._ref_items[ref]

    def quiet_dialogs(self):
        return mock.patch.multiple(vehicle_tab.messagebox, showwarning=mock.DEFAULT, showerror=mock.DEFAULT, showinfo=mock.DEFAULT)

    # the window ------------------------------------------------------------------------------------
    def test_the_designer_is_in_its_own_window_not_in_the_main_windows_dock(self):
        self.assertIs(self.tab.winfo_toplevel(), self.app.vehicle_window)
        self.assertNotIn("vehicles", self.app.dock.panels)

    def test_the_panels_are_laid_out_like_the_main_windows(self):
        view, tree, form, bottom = self.tab.view, self.tab.vehicle_tree, self.tab.form_canvas, self.tab.bottom
        self.assertLess(tree.winfo_rootx(), view.winfo_rootx())                       # Vehicle left of the 3D view
        self.assertGreater(form.winfo_rootx(), view.winfo_rootx() + view.winfo_width() - 1)  # Settings right of it
        self.assertGreater(bottom.winfo_rooty(), view.winfo_rooty())                    # Parts and Problems below
        self.assertEqual(list(bottom.tabs), ["Parts", "Problems"])
        self.assertEqual(list(self.tab.vehicle_panel.tabs), ["Vehicle"])
        self.assertEqual(list(self.tab.settings_panel.tabs), ["Settings"])
        bar = self.tab.design_combo.master                                               # floats over the 3D view's top
        self.assertEqual(bar.winfo_manager(), "place")
        self.assertLess(abs(bar.winfo_rooty() - view.winfo_rooty()), self.app.px(20))
        for button in (self.tab.new_button, self.tab.duplicate_button, self.tab.rename_button, self.tab.delete_button):
            self.assertIs(button.master.master, bar)
        for gone in ("preview", "json_editor", "apply_json", "apply_button", "use_button", "copy_json_button",
                     "open_folder_button", "use_for_runs", "copy_settings", "show_in_folder", "parts_hint",
                     "fix_button", "fix_hint", "fix_spellings"):
            self.assertFalse(hasattr(self.tab, gone), gone)

    def test_the_panel_tabs_are_drawn_like_the_main_windows(self):
        parts, problems = self.tab.bottom.tabs["Parts"], self.tab.bottom.tabs["Problems"]
        self.assertEqual(str(parts.mark.cget("background")), colors.TAB_MARK)          # the active one
        self.assertEqual(str(problems.title.cget("background")), colors.TAB_STRIP)
        problems.title.event_generate("<ButtonPress-1>")
        settle(self.root)
        self.assertEqual(self.tab.bottom.active, "Problems")
        self.assertTrue(self.tab.problems.winfo_ismapped())
        self.assertFalse(self.tab.parts_grid.winfo_ismapped())

    def test_it_starts_on_the_provided_vehicle_read_only(self):
        d = self.tab.design
        self.assertTrue(d.provided)
        self.assertIn("provided vehicle", self.tab.banner.cget("text"))
        self.assertIn("disabled", self.tab.save_button.state())
        self.assertIn("disabled", self.tab.rename_button.state())
        self.assertNotIn("disabled", self.tab.duplicate_button.state())
        self.tab.select_block(d.find("sensors", "DownCamera"))
        self.assertTrue(self.tab.fields)
        with self.quiet_dialogs():
            self.assertFalse(self.tab.commit_field(("capture-interval",), "0.5"))
        self.assertEqual(d.get(d.find("sensors", "DownCamera"))["capture-interval"], 0.02)

    def test_the_vehicle_tree_shows_parts_on_their_links(self):
        d = self.tab.design
        tree = self.tab.vehicle_tree
        link = self.item_of(d.find("links", "Frame"))
        kids = [self.tab._block_items[c] for c in tree.get_children(link)]
        names = [d.name_of(r) for r in kids]
        self.assertIn("IMU1", names)
        self.assertIn("Prop_FL_actuator", names)
        self.assertEqual(tree.item(self.item_of(vd.BlockRef("controller")), "text"), 'Controller "ArduPilot_Controller"')

    # making a design ---------------------------------------------------------------------------------
    def test_duplicating_a_provided_vehicle_makes_an_editable_saved_design(self):
        d = self.duplicate("My quad")
        self.assertFalse(d.provided)
        self.assertEqual(d.name, "My quad")
        self.assertTrue((self.vehicles / "My quad.jsonc").is_file())
        self.assertEqual(self.tab.design_combo.get(), "My quad")                     # just its name
        self.assertEqual(self.tab.banner.cget("text"), "")

    def test_a_bad_name_is_refused_and_asked_again(self):
        answers = iter(["bad/name", "Good name"])
        with mock.patch.object(vehicle_tab.simpledialog, "askstring", side_effect=lambda *a, **k: next(answers)), \
                mock.patch.object(vehicle_tab.messagebox, "showerror") as error:
            self.tab.duplicate_design()
        error.assert_called_once()
        self.assertEqual(self.tab.design.name, "Good name")

    def test_canceling_the_name_creates_nothing(self):
        with mock.patch.object(vehicle_tab.simpledialog, "askstring", return_value=None):
            self.tab.duplicate_design()
        self.assertEqual(self.tab.library.names(), [])

    def test_a_new_blank_design(self):
        with mock.patch.object(vehicle_tab.simpledialog, "askstring", return_value="Blank one"):
            self.tab.new_design()
        d = self.tab.design
        self.assertEqual(d.name, "Blank one")
        self.assertEqual([d.name_of(r) for r in d.blocks("sensors")], ["IMU", "GPS"])
        self.assertTrue((self.vehicles / "Blank one.jsonc").is_file())

    # building ----------------------------------------------------------------------------------------
    def test_adding_a_part_puts_it_on_the_selected_link(self):
        d = self.duplicate()
        self.tab.select_block(d.find("links", "Prop_FL"))
        ref = self.tab.add_part(vs.LIDAR)
        self.assertEqual(d.get(ref)["parent-link"], "Prop_FL")
        self.assertEqual(self.tab.current, ref)
        parent_item = self.tab.vehicle_tree.parent(self.item_of(ref))
        self.assertEqual(self.tab._block_items[parent_item], d.find("links", "Prop_FL"))
        self.assertTrue(d.dirty)
        self.assertIn("*", self.tab.vehicle_panel.tabs["Vehicle"].title.cget("text"))

    def test_dropping_a_part_on_a_link_attaches_it_there(self):
        d = self.duplicate()
        target = self.item_of(d.find("links", "Prop_RR"))
        ref = self.tab.drop_part(vs.GPS, target)
        self.assertEqual(d.get(ref)["parent-link"], "Prop_RR")
        loose = self.tab.drop_part(vs.BAROMETER, None)           # dropped on empty space: the default link
        self.assertEqual(d.get(loose)["parent-link"], "Frame")

    def test_dropping_on_a_part_uses_that_parts_link(self):
        d = self.duplicate()
        target = self.item_of(d.find("sensors", "IMU1"))
        ref = self.tab.drop_part(vs.AIRSPEED, target)
        self.assertEqual(d.get(ref)["parent-link"], "Frame")

    def test_there_is_a_tile_for_every_part_and_double_clicking_one_adds_it(self):
        self.tab.bottom.show("Parts")
        settle(self.root)
        grid = self.tab.parts_grid
        self.assertEqual(list(grid.tiles), [bt for _group, types in vs.palette() for bt in types])
        tile = grid.tiles[vs.RADAR]
        texts = [w.cget("text") for w in tile.winfo_children() if isinstance(w, tk.Label)]
        self.assertEqual(texts, ["Radar"])                                             # the name below the icon
        icon = next(w for w in tile.winfo_children() if isinstance(w, tk.Canvas))
        self.assertTrue(icon.find_all())                                                 # and an icon
        self.duplicate()
        before = len(self.tab.design.blocks("sensors"))
        for time in (1000, 1100):                                                     # a double click
            icon.event_generate("<ButtonPress-1>", time=time, x=5, y=5)
            icon.event_generate("<ButtonRelease-1>", time=time + 20, x=5, y=5)
        self.assertEqual(len(self.tab.design.blocks("sensors")), before + 1)
        self.assertEqual(self.tab.design.block_type(self.tab.current), vs.RADAR)

    def test_the_wheel_scrolls_the_parts_grid_only_when_its_tiles_do_not_fit(self):
        top = tk.Toplevel(self.root)
        self.addCleanup(top.destroy)
        grid = vehicle_tab.PartsGrid(top, self.tab.parts_grid.px, "TkDefaultFont", on_add=print, on_drag=print)
        grid.pack(fill="both", expand=True)
        tile = grid.tiles[vs.GPS]
        icon = next(w for w in tile.winfo_children() if isinstance(w, tk.Canvas))
        for size, scrolls in (("400x150", True), ("1600x1000", False)):
            top.geometry(size)
            settle(self.root)
            grid.canvas.yview_moveto(0.0)
            for widget in (grid.canvas, tile, icon):                            # over the gaps and over a tile
                widget.event_generate("<MouseWheel>", delta=-120)
            settle(self.root)
            self.assertEqual(grid.canvas.yview()[0] > 0, scrolls, size)

    def drag_tile(self, bt, widget, x, y):
        """Press a part's tile, drag it and let go over the point (x, y) of `widget`."""
        tile = self.tab.parts_grid.tiles[bt]
        root_x, root_y = widget.winfo_rootx() + x, widget.winfo_rooty() + y
        tile.event_generate("<ButtonPress-1>", rootx=tile.winfo_rootx() + 5, rooty=tile.winfo_rooty() + 5)
        tile.event_generate("<B1-Motion>", rootx=root_x, rooty=root_y)
        tile.event_generate("<ButtonRelease-1>", rootx=root_x, rooty=root_y)
        settle(self.root)

    def test_dragging_a_tile_onto_the_vehicle_tree_adds_the_part_to_that_link(self):
        d = self.duplicate()
        self.tab.bottom.show("Parts")
        settle(self.root)
        item = self.item_of(d.find("links", "Prop_RR"))
        self.tab.vehicle_tree.see(item)
        settle(self.root)
        _x, y, _w, h = self.tab.vehicle_tree.bbox(item)
        self.drag_tile(vs.GPS, self.tab.vehicle_tree, 30, y + h // 2)
        ref = self.tab.current
        self.assertEqual(self.tab.design.block_type(ref), vs.GPS)
        self.assertEqual(d.get(ref)["parent-link"], "Prop_RR")

    def test_dragging_a_tile_onto_the_3d_view_adds_the_part_where_it_is_dropped(self):
        d = self.duplicate()
        self.tab.bottom.show("Parts")
        settle(self.root)
        rotor = d.find("actuators", "Prop_RR_actuator")
        x, y = self.screen_point(rotor)
        self.drag_tile(vs.LIDAR, self.tab.view, x, y)                    # onto a rotor: on that rotor's link
        self.assertEqual(self.tab.design.block_type(self.tab.current), vs.LIDAR)
        self.assertEqual(d.get(self.tab.current)["parent-link"], d.get(rotor)["parent-link"])
        count = len(d.blocks("sensors"))
        self.drag_tile(vs.GPS, self.tab.view, 3, self.tab.view.winfo_height() - 3)   # onto empty space: the first link
        self.assertEqual(len(d.blocks("sensors")), count + 1)
        self.assertEqual(d.get(self.tab.current)["parent-link"], "Frame")

    def test_a_press_and_release_on_a_tile_adds_nothing(self):
        d = self.duplicate()
        self.tab.bottom.show("Parts")
        settle(self.root)
        tile = self.tab.parts_grid.tiles[vs.GPS]
        count = len(d.blocks("sensors"))
        tile.event_generate("<ButtonPress-1>", rootx=tile.winfo_rootx() + 5, rooty=tile.winfo_rooty() + 5)
        tile.event_generate("<ButtonRelease-1>", rootx=tile.winfo_rootx() + 5, rooty=tile.winfo_rooty() + 5)
        self.assertEqual(len(d.blocks("sensors")), count)
        self.assertIs(self.tab.parts_grid.selected, vs.GPS)                      # marked, though

    # the 3D view -------------------------------------------------------------------------------------
    def screen_point(self, ref):
        """Where on the 3D view a block's first line is drawn (its middle)."""
        view = self.tab.view
        part = next(p for p in view.parts if p.key == (ref.section, ref.index))
        a, b = part.segments[0]
        width, height = view.winfo_width(), view.winfo_height()
        pa, pb = view.camera.project(a, width, height), view.camera.project(b, width, height)
        return round((pa[0] + pb[0]) / 2), round((pa[1] + pb[1]) / 2)

    def selected_lines(self):
        view = self.tab.view
        return [i for i in view.find_withtag("part") if view.itemcget(i, "fill") == colors.SELECTION]

    def test_the_model_has_every_part_and_follows_each_change(self):
        d = self.duplicate()
        keys = {p.key for p in self.tab.view.parts}
        for ref in d.blocks("links") + d.blocks("joints") + d.blocks("sensors") + d.blocks("actuators"):
            self.assertIn((ref.section, ref.index), keys)
        lines = len(self.tab.view.find_withtag("part"))
        added_camera = self.tab.add_part(vs.CAMERA)                                    # added
        self.assertIn(("sensors", added_camera.index), {p.key for p in self.tab.view.parts})
        self.assertGreater(len(self.tab.view.find_withtag("part")), lines)
        before = next(p for p in self.tab.view.parts if p.key == ("sensors", added_camera.index)).segments
        self.assertTrue(self.tab.commit_field(("origin", "xyz"), "0.5 0 -0.2"))       # moved
        after = next(p for p in self.tab.view.parts if p.key == ("sensors", added_camera.index)).segments
        self.assertAlmostEqual(after[0][0][0] - before[0][0][0], 0.5)
        self.assertAlmostEqual(after[0][0][2] - before[0][0][2], -0.2)
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=True):
            self.tab.remove_selected()                                                 # removed
        self.assertNotIn(("sensors", added_camera.index), {p.key for p in self.tab.view.parts})
        self.tab.undo()                                                                # and back
        self.assertIn(("sensors", added_camera.index), {p.key for p in self.tab.view.parts})

    def test_a_switched_off_part_is_drawn_muted(self):
        d = self.duplicate()
        imu = d.find("sensors", "IMU1")
        self.tab.select_block(imu)
        self.tab.commit_field(("enabled",), "false")
        self.tab.select_block(vd.BlockRef("vehicle"))
        colors_of_imu = {self.tab.view.itemcget(i, "fill") for i in self.tab.view.find_withtag("part")}
        self.assertIn(colors.MUTED, colors_of_imu)

    def test_it_starts_in_front_of_the_drone_looking_back_at_it_slightly_down(self):
        camera = self.tab.view.camera
        eye, target = camera.position, camera.target
        self.assertGreater(eye[0], target[0])                    # in front (+x), facing the drone's front
        self.assertAlmostEqual(eye[1], target[1])
        self.assertLess(eye[2], target[2])                       # above it (NED: up is -z)
        self.assertLess(target[2] - eye[2], eye[0] - target[0])  # only slightly down

    def test_dragging_turns_the_model_and_the_wheel_zooms(self):
        view = self.tab.view
        yaw, elevation, distance = view.camera.yaw, view.camera.elevation, view.camera.distance
        before = [view.coords(i) for i in view.find_withtag("part")]
        view.event_generate("<ButtonPress-1>", x=100, y=100)
        view.event_generate("<B1-Motion>", x=160, y=120)
        view.event_generate("<ButtonRelease-1>", x=160, y=120)
        self.assertNotEqual(view.camera.yaw, yaw)
        self.assertGreater(view.camera.elevation, elevation)                            # dragged down
        self.assertNotEqual([view.coords(i) for i in view.find_withtag("part")], before)   # redrawn
        self.assertEqual(view._wheel(mock.Mock(delta=120)), "break")
        self.assertLess(view.camera.distance, distance)                                # closer
        view._wheel(mock.Mock(delta=-240))
        self.assertGreater(view.camera.distance, distance)                             # farther
        for _ in range(100):
            view._wheel(mock.Mock(delta=120))
        self.assertEqual(view.camera.distance, model3d.MIN_DISTANCE_M)                 # never inside the drone

    def test_dragging_does_not_pick_and_editing_keeps_the_view(self):
        d = self.duplicate()
        view = self.tab.view
        view.event_generate("<ButtonPress-1>", x=100, y=100)
        view.event_generate("<B1-Motion>", x=200, y=100)
        view.event_generate("<ButtonRelease-1>", x=200, y=100)
        yaw = view.camera.yaw
        self.tab.add_part(vs.GPS)                                                      # an edit: same view
        self.assertEqual(view.camera.yaw, yaw)
        self.tab.open_design(None, provided=self.tab.library.provided()[0])            # another design: framed anew
        self.assertNotEqual(view.camera.yaw, yaw)
        self.assertIsNot(self.tab.design, d)

    def test_clicking_a_part_in_the_3d_view_selects_it_in_the_tree(self):
        d = self.tab.design
        rotor = d.find("actuators", "Prop_RL_actuator")
        x, y = self.screen_point(rotor)
        self.tab.view.event_generate("<ButtonPress-1>", x=x, y=y)
        self.tab.view.event_generate("<ButtonRelease-1>", x=x, y=y)
        self.assertEqual(self.tab.current, rotor)
        self.assertEqual(self.tab.vehicle_tree.selection(), (self.item_of(rotor),))
        self.assertTrue(self.selected_lines())                                         # and it is highlighted
        self.assertTrue(self.tab.fields)                                               # its settings are shown

    def test_selecting_a_part_in_the_tree_highlights_it_in_the_3d_view(self):
        d = self.tab.design
        cam = d.find("sensors", "DownCamera")
        self.assertEqual(self.selected_lines(), [])                                    # the vehicle: nothing drawn
        self.tab.vehicle_tree.selection_set(self.item_of(cam))
        settle(self.root)
        part = next(p for p in self.tab.view.parts if p.key == ("sensors", cam.index))
        self.assertEqual(len(self.selected_lines()), len(part.segments))
        self.tab.vehicle_tree.selection_set(self.item_of(d.find("links", "Frame")))
        settle(self.root)
        frame = next(p for p in self.tab.view.parts if p.key == ("links", 0))
        self.assertEqual(len(self.selected_lines()), len(frame.segments))

    def test_a_click_on_empty_space_selects_nothing_new(self):
        before = self.tab.current
        view = self.tab.view
        view.event_generate("<ButtonPress-1>", x=2, y=view.winfo_height() - 2)
        view.event_generate("<ButtonRelease-1>", x=2, y=view.winfo_height() - 2)
        self.assertEqual(self.tab.current, before)

    def test_removing_a_part_asks_and_says_who_uses_it(self):
        d = self.duplicate()
        self.tab.select_block(d.find("links", "Prop_FL"))
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=False) as ask:
            self.tab.remove_selected()
        self.assertIn("Prop_FL_actuator", ask.call_args.args[1])            # what is attached to it is named
        self.assertIsNotNone(d.find("links", "Prop_FL"))
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=True):
            self.tab.remove_selected()
        self.assertIsNone(d.find("links", "Prop_FL"))

    def test_duplicate_and_move_buttons(self):
        d = self.duplicate()
        imu = d.find("sensors", "IMU1")
        self.tab.select_block(imu)
        self.tab.duplicate_selected()
        self.assertEqual(d.name_of(self.tab.current), "IMU1Copy")
        self.tab.move_selected(-1)
        self.assertEqual(self.tab.current.index, imu.index)

    def test_undo_and_redo_buttons_follow_the_history(self):
        d = self.duplicate()
        self.assertIn("disabled", self.tab.undo_button.state())
        self.tab.add_part(vs.LIDAR)
        self.assertNotIn("disabled", self.tab.undo_button.state())
        count = len(d.blocks("sensors"))
        self.tab.undo()
        self.assertEqual(len(d.blocks("sensors")), count - 1)
        self.assertNotIn("disabled", self.tab.redo_button.state())
        self.tab.redo()
        self.assertEqual(len(d.blocks("sensors")), count)

    # the form ----------------------------------------------------------------------------------------
    def test_the_form_has_a_field_for_every_setting_of_the_block(self):
        d = self.duplicate()
        ref = self.tab.add_part(vs.LIDAR)
        for s in vs.LIDAR.settings:
            if s.kind in (vs.GROUP, vs.TABLE, vs.MAP) or s.ignored or (s.when and not vd.sibling_in(s.when, d.get(ref), vs.LIDAR.settings)):
                continue
            self.assertIn((s.key,), self.tab.fields, s.key)

    def test_every_camera_capture_setting_is_in_the_form(self):
        d = self.duplicate()
        self.tab.select_block(d.find("sensors", "DownCamera"))
        for s in vs.CAMERA.setting("capture-settings").children:
            self.assertIn(("capture-settings", 0, s.key), self.tab.fields, s.key)

    def test_the_camera_form_streams_pictures_to_the_script(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        key = camerastream.STREAM_KEY
        for s in vs.CAMERA.setting(key).children:
            if not s.when:
                self.assertIn((key, s.key), self.tab.fields, s.key)
        self.assertTrue(self.tab.commit_field((key, "enabled"), "true"))
        self.assertTrue(self.tab.commit_field((key, "port"), "5700"))
        self.assertEqual(d.get(cam)[key], {"enabled": True, "port": 5700})
        self.assertEqual(camerastream.streams(d.doc, 1)[0]["port"], 5700)
        self.assertEqual([i for i in d.issues() if i.level == "error"], [])
        self.tab.commit_field((key, "image-type"), "Segmentation")      # the DownCamera has no such capture
        self.assertTrue([i for i in d.issues() if i.level == "error" and "Send images to scripts" in i.message])

    def test_another_part_shows_its_settings_from_the_top_and_an_edit_keeps_the_place(self):
        d = self.duplicate()
        canvas = self.tab.form_canvas
        self.tab.select_block(vd.BlockRef("controller"))                # a long form
        settle(self.root)
        canvas.yview_moveto(1.0)
        settle(self.root)
        scrolled = canvas.yview()[0]
        self.assertGreater(scrolled, 0.0)
        self.tab.select_block(d.find("sensors", "DownCamera"))           # another long one: from its top
        settle(self.root)
        self.assertEqual(canvas.yview()[0], 0.0)
        self.tab.select_block(vd.BlockRef("controller"))                # and back: from its top too
        settle(self.root)
        self.assertEqual(canvas.yview()[0], 0.0)
        canvas.yview_moveto(1.0)
        settle(self.root)
        self.tab._render_form()                                          # an edit redraws the same part
        settle(self.root)
        self.assertAlmostEqual(canvas.yview()[0], scrolled, places=2)

    def test_a_form_that_fits_has_no_scrollbar_and_the_wheel_does_not_move_it(self):
        d = self.tab.design
        canvas = self.tab.form_canvas
        self.tab.select_block(d.find("sensors", "GPS"))                   # short
        settle(self.root)
        self.assertLessEqual(self.tab.form_inner.winfo_reqheight(), canvas.winfo_height())
        self.assertFalse(self.tab.form_scroll.winfo_ismapped())
        for delta in (120, 120, -120, 120):
            self.tab._wheel(mock.Mock(delta=delta))
            settle(self.root)
            self.assertEqual(canvas.canvasy(0), 0.0)                       # its top stays at the panel's top
        self.tab.select_block(vd.BlockRef("controller"))                 # long: it scrolls
        settle(self.root)
        self.assertTrue(self.tab.form_scroll.winfo_ismapped())
        self.tab._wheel(mock.Mock(delta=-120))
        settle(self.root)
        self.assertGreater(canvas.canvasy(0), 0.0)

    def test_scrolling_over_a_dropdown_of_the_form_scrolls_and_changes_nothing(self):
        d = self.duplicate()
        self.tab.select_block(vd.BlockRef("controller"))
        settle(self.root)
        path = next(p for p, f in self.tab.fields.items()
                    if "actuator-order" in p and f.widget.winfo_class() == "TCombobox")
        before = json.dumps(d.doc)
        with mock.patch.object(self.tab.form_canvas, "yview_scroll") as scroll:
            for delta in (120, -120, 120):
                self.tab.fields[path].widget.event_generate("<MouseWheel>", delta=delta)
            settle(self.root)
        self.assertEqual(json.dumps(d.doc), before)                       # the rotor it names stays
        self.assertEqual(scroll.call_count, 3)                            # the form scrolled instead

    def test_settings_are_listed_under_headings_without_boxes(self):
        self.tab.select_block(self.tab.design.find("sensors", "DownCamera"))
        settle(self.root)

        def classes(widget):
            yield widget.winfo_class()
            for child in widget.winfo_children():
                yield from classes(child)

        self.assertNotIn("TLabelframe", set(classes(self.tab.form_inner)))

    def test_editing_a_field_changes_the_design(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        self.assertTrue(self.tab.commit_field(("capture-interval",), "0.5"))
        self.assertEqual(d.get(cam)["capture-interval"], 0.5)
        self.assertTrue(self.tab.commit_field(("capture-settings", 0, "width"), "320"))
        self.assertEqual(d.get(cam)["capture-settings"][0]["width"], 320)
        self.assertTrue(self.tab.commit_field(("origin", "xyz"), "1, 2, 3"))
        self.assertEqual(d.get(cam)["origin"]["xyz"], "1 2 3")
        self.assertTrue(d.dirty)

    def test_a_bad_value_is_refused_with_a_message_and_nothing_changes(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        with mock.patch.object(vehicle_tab.messagebox, "showwarning") as warn:
            self.assertFalse(self.tab.commit_field(("capture-interval",), "fast"))
            self.assertFalse(self.tab.commit_field(("origin", "xyz"), "1 2"))
        self.assertEqual(warn.call_count, 2)
        self.assertEqual(d.get(cam)["capture-interval"], 0.02)

    def test_an_emptied_field_removes_the_setting(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        self.tab.commit_field(("capture-interval",), "")
        self.assertNotIn("capture-interval", d.get(cam))

    def test_choosing_the_default_option_removes_a_setting(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        self.tab.commit_field(("capture-settings", 0, "target-gamma"), "2.2")
        self.assertEqual(d.get(cam)["capture-settings"][0]["target-gamma"], 2.2)
        field = self.tab.fields[("capture-settings", 0, "compress")]
        self.assertEqual(field.var.get(), "false")
        self.tab.commit_field(("capture-settings", 0, "compress"), "true")         # the default
        self.assertNotIn("compress", d.get(cam)["capture-settings"][0])
        self.assertTrue(field)

    def test_a_setting_left_out_shows_its_default_as_its_value(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        del d.get(cam)["capture-settings"][0]["target-gamma"]
        self.tab.select_block(cam)
        settle(self.root)
        gamma = self.tab.fields[("capture-settings", 0, "target-gamma")]
        self.assertEqual(gamma.var.get(), "2.5")
        self.assertEqual(gamma.widget.cget("foreground"), "")                        # the usual text color
        boxes = [f.widget for f in self.tab.fields.values()]
        texts = [f.var.get() for f in self.tab.fields.values()]
        texts += [w.cget("text") for b in boxes for w in b.winfo_children() if isinstance(w, tk.Label)]
        texts += [c for b in boxes if isinstance(b, ttk.Combobox) for c in b.cget("values")]
        self.assertFalse([x for x in texts if "default" in str(x)])
        for text in ("2.5", "2.6", "", "2.5"):                                          # typed, changed, emptied
            self.tab.commit_field(("capture-settings", 0, "target-gamma"), text)
            stored = d.get(cam)["capture-settings"][0].get("target-gamma")
            self.assertEqual(stored, 2.6 if text == "2.6" else None, text)
            self.assertEqual(gamma.var.get(), text or "2.5")

    def test_a_unit_is_in_parentheses_after_the_label_and_not_beside_the_box(self):
        self.tab.select_block(self.tab.design.find("sensors", "DownCamera"))
        settle(self.root)
        for path, text in ((("capture-settings", 0, "width"), "Width* (px)"),
                           (("capture-settings", 0, "fov-degrees"), "Field of view* (deg)"),
                           (("capture-settings", 0, "target-gamma"), "Target gamma")):
            field = self.tab.fields[path]
            self.assertEqual(field.label.cget("text"), text)
            row = field.widget.grid_info()["row"]
            self.assertEqual(field.widget.master.grid_slaves(row=row, column=2), [])

    def test_the_optional_hint_starts_where_typed_text_does(self):
        self.tab.select_block(self.tab.design.find("sensors", "DownCamera"))
        settle(self.root)
        entry = self.tab.fields[("capture-settings", 0, "auto-exposure-speed")].widget
        overlay = next(w for w in entry.winfo_children() if isinstance(w, tk.Label))
        self.assertEqual(overlay.cget("text"), "optional")
        self.assertEqual(int(overlay.place_info()["x"]), entry.bbox(0)[0])             # placed (the form may hide it)
        self.assertEqual((int(str(overlay.cget("borderwidth"))), int(str(overlay.cget("padx")))), (0, 0))

    def test_a_required_setting_has_its_asterisk_right_after_its_name(self):
        self.tab.select_block(self.tab.design.find("sensors", "DownCamera"))
        settle(self.root)
        self.assertEqual(self.tab.fields[("id",)].label.cget("text"), "Name*")
        headings = [w.cget("text") for w in descendants(self.tab.form_inner)
                    if isinstance(w, ttk.Label) and str(w.cget("font")) == str(self.app.font_bold)]
        self.assertIn("Captures*", headings)
        self.assertIn("Placement & labels", [h.winfo_children()[1].cget("text") for h in self.tab.categories.values()])
        self.assertFalse([h for h in headings if " *" in h])

    def test_a_default_written_in_the_file_stays_until_changed(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        self.tab.commit_field(("capture-settings", 0, "target-gamma"), "2.6")
        d.get(cam)["capture-settings"][0]["target-gamma"] = 2.5
        self.tab.commit_field(("capture-settings", 0, "target-gamma"), "2.5")         # left as it is
        self.assertEqual(d.get(cam)["capture-settings"][0]["target-gamma"], 2.5)

    def test_renaming_a_part_in_its_name_field_updates_references(self):
        d = self.duplicate()
        link = d.find("links", "Frame")
        self.tab.select_block(link)
        self.assertTrue(self.tab.commit_field(("name",), "Body"))
        self.assertEqual(d.get(d.find("sensors", "IMU1"))["parent-link"], "Body")
        self.assertEqual(d.get(d.find("actuators", "Prop_FL_actuator"))["parent-link"], "Body")
        self.assertIsNotNone(self.tab.current)
        self.assertEqual(d.name_of(self.tab.current), "Body")

    def test_a_clashing_name_is_refused(self):
        d = self.duplicate()
        self.tab.select_block(d.find("links", "Frame"))
        with mock.patch.object(vehicle_tab.messagebox, "showwarning") as warn:
            self.assertFalse(self.tab.commit_field(("name",), "Prop_FL"))
        warn.assert_called_once()

    def test_adding_and_removing_table_rows(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        before = len(d.get(cam)["capture-settings"])
        self.tab._add_row(vs.CAMERA.setting("capture-settings"), ("capture-settings",))
        self.assertEqual(len(d.get(cam)["capture-settings"]), before + 1)
        self.assertIn(("capture-settings", before, "width"), self.tab.fields)
        self.assertEqual(d.get(cam)["capture-settings"][before]["width"], 256)       # a required setting starts at its default
        self.tab._remove_row(("capture-settings",), before)
        self.assertEqual(len(d.get(cam)["capture-settings"]), before)
        self.assertNotIn(("capture-settings", before, "width"), self.tab.fields)

    def test_conditional_settings_appear_and_disappear(self):
        d = self.duplicate()
        battery = self.tab.add_part(vs.BATTERY)
        self.assertIn(("battery-drain-rate-on-start",), self.tab.fields)
        self.assertNotIn(("rotor-power-coefficient",), self.tab.fields)
        self.tab.commit_field(("battery-mode",), "rotor-power-discharge-mode")
        self.assertNotIn(("battery-drain-rate-on-start",), self.tab.fields)
        self.assertIn(("rotor-power-coefficient",), self.tab.fields)
        self.assertEqual(d.get(battery)["battery-mode"], "rotor-power-discharge-mode")

    def test_the_ardupilot_ports_cannot_be_edited(self):
        d = self.duplicate()
        self.tab.select_block(vd.BlockRef("controller"))
        port = self.tab.fields[("ardupilot-settings", "ardupilot-udp-port")]
        self.assertIn("disabled", str(port.widget.cget("state")))

    def test_changing_the_controller_type_swaps_its_settings(self):
        d = self.duplicate()
        self.tab.select_block(vd.BlockRef("controller"))
        self.assertIn(("ardupilot-settings", "ardupilot-ip"), self.tab.fields)
        self.tab.commit_field(("type",), "simple-flight-api")
        self.assertEqual(d.doc["controller"]["type"], "simple-flight-api")
        self.assertNotIn(("ardupilot-settings", "ardupilot-ip"), self.tab.fields)
        self.assertIn("cannot be flown", self.tab.banner.cget("text"))

    def test_a_parameter_table_can_be_edited_as_text(self):
        d = self.duplicate()
        self.tab.commit_field  # (the controller must be Simple Flight to have the parameters)
        d.set_controller_type("simple-flight-api")
        self.tab.select_block(vd.BlockRef("controller"))
        editor = self.tab.map_editors[("simple-flight-api-settings", "parameters")]
        editor.insert("end", "MC_ROLL_P = 0.3")
        editor.event_generate("<FocusOut>")
        settle(self.root)
        self.assertEqual(d.doc["controller"]["simple-flight-api-settings"]["parameters"], {"MC_ROLL_P": 0.3})

    def test_settings_the_catalog_does_not_know_are_listed_and_editable(self):
        d = self.duplicate()
        imu = d.find("sensors", "IMU1")
        d.get(imu)["made-up"] = 3
        self.tab._refresh_all()
        self.tab.select_block(imu)
        self.tab._commit_unknown("made-up", "[1, 2]")
        self.assertEqual(d.get(imu)["made-up"], [1, 2])

    # problems --------------------------------------------------------------------------------------
    def test_problems_are_listed_and_marked_on_the_tree(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        d.get(cam)["capture-interval"] = "fast"
        self.tab._refresh_all()
        texts = [self.tab.problems.item(i, "text") for i in self.tab.problems.get_children()]
        self.assertTrue(any(t.startswith("ERROR") and "capture-interval" in t for t in texts))
        self.assertIn("(!)", self.tab.vehicle_tree.item(self.item_of(cam), "text"))
        self.assertEqual(self.tab.bottom.tabs["Problems"].title.cget("text"), "Problems")  # no count

    def test_double_clicking_a_problem_goes_to_the_part(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        d.get(cam)["capture-interval"] = "fast"
        self.tab._refresh_all()
        item = next(i for i, issue in self.tab._issues.items() if issue.level == "error")
        self.tab.problems.selection_set(item)
        self.tab._goto_problem()
        self.assertEqual(self.tab.current, cam)

    def show_camera(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.tab.select_block(cam)
        settle(self.root)
        return d, cam

    def heading(self, title):
        """The arrow and the name of a category's heading."""
        arrow, name = self.tab.categories[title].winfo_children()[:2]
        return arrow.cget("text"), name.cget("text")

    def category_of(self, path):
        """The title of the category the field at `path` is drawn in (None above them)."""
        widget = self.tab.fields[path].widget
        for title, head in self.tab.categories.items():
            row = int(head.grid_info()["row"])
            body = self.tab.form_inner.grid_slaves(row=row + 1)
            if body and str(widget).startswith(str(body[0]) + "."):
                return title
        return None

    def test_a_camera_shows_what_it_is_on_top_then_its_categories(self):
        self.show_camera()
        self.assertEqual(list(self.tab.categories), ["Placement & labels", "Images", "Processing"])
        self.assertEqual([self.heading(t) for t in self.tab.categories],
                         [("\u25be", "Placement & labels"), ("\u25be", "Images"), ("\u25be", "Processing")])
        for path, title in ((("id",), None), (("enabled",), None), (("parent-link",), None),
                            (("origin", "xyz"), "Placement & labels"), (("gimbal", "lock-roll"), "Placement & labels"),
                            (("mrrsim-camera-stream", "enabled"), "Images"), (("capture-interval",), "Images"),
                            (("capture-settings", 0, "width"), "Images"),
                            (("post-process-model-settings", "enabled"), "Processing")):
            self.assertEqual(self.category_of(path), title, path)
        rows = {p: self.tab.fields[p].widget for p in (("mrrsim-camera-stream", "enabled"), ("capture-interval",))}
        stream, interval = (w.winfo_rooty() for w in rows.values())
        self.assertLess(stream, interval)                                             # streaming first
        sections = [w.cget("text") for w in descendants(self.tab.form_inner)
                    if isinstance(w, ttk.Label) and str(w.cget("font")) == str(self.app.font_bold)]
        self.assertEqual(sections[:2], ["Position/Rotation*", "Bounding-box annotations"])
        self.assertNotIn("Neural-network post processing", sections)                # the category stands for it

    def test_a_category_of_one_section_takes_its_place(self):
        d = self.duplicate()
        self.tab.select_block(d.find("actuators", "Prop_FL_actuator"))
        settle(self.root)
        self.assertEqual([self.heading(t)[1] for t in self.tab.categories], ["Placement", "Rotor*"])
        self.assertEqual(self.category_of(("origin", "xyz")), "Placement")
        sections = [w.cget("text") for w in descendants(self.tab.form_inner)
                    if isinstance(w, ttk.Label) and str(w.cget("font")) == str(self.app.font_bold)]
        self.assertNotIn("Position/Rotation", sections)

    def test_a_heading_looks_clickable_and_is_underlined_in_the_border_color(self):
        self.show_camera()
        head = self.tab.categories["Images"]
        self.assertEqual(str(head.cget("cursor")), "hand2")
        line = next(w for w in head.winfo_children() if isinstance(w, tk.Frame))
        self.assertEqual(line.cget("background"), vehicle_tab.colors.BORDER)
        self.assertEqual(str(head.winfo_children()[1].cget("font")), str(self.app.font_category))

    def test_clicking_a_heading_collapses_it_until_another_part_is_shown(self):
        d, cam = self.show_camera()
        self.tab.categories["Images"].winfo_children()[1].event_generate("<Button-1>")
        settle(self.root)
        self.assertEqual(self.heading("Images")[0], "\u25b8")
        self.assertNotIn(("capture-interval",), self.tab.fields)
        self.assertIn(("origin", "xyz"), self.tab.fields)                              # the others stay open
        self.tab.commit_field(("gimbal", "lock-roll"), "true")                         # an edit redraws the form
        self.tab._render_form()
        settle(self.root)
        self.assertEqual(self.heading("Images")[0], "\u25b8")
        self.tab.select_block(d.find("sensors", "Chase"))
        self.tab.select_block(cam)
        settle(self.root)
        self.assertEqual(self.heading("Images")[0], "\u25be")
        self.assertIn(("capture-interval",), self.tab.fields)
        self.tab.categories["Images"].event_generate("<Button-1>")
        self.tab.categories["Images"].event_generate("<Button-1>")                     # and open again
        settle(self.root)
        self.assertIn(("capture-interval",), self.tab.fields)

    def test_going_to_a_problem_opens_its_collapsed_category(self):
        d, cam = self.show_camera()
        d.get(cam)["capture-interval"] = "fast"
        self.tab._refresh_all()
        self.tab.categories["Images"].event_generate("<Button-1>")
        settle(self.root)
        item = next(i for i, issue in self.tab._issues.items() if issue.level == "error")
        self.tab.problems.selection_set(item)
        self.tab._goto_problem()
        settle(self.root)
        self.assertEqual(self.heading("Images")[0], "\u25be")
        self.assertIs(self.root.focus_get(), self.tab.fields[("capture-interval",)].widget)

    def test_a_part_with_little_to_group_has_no_categories(self):
        d = self.duplicate()
        self.tab.select_block(d.find("sensors", "IMU1"))
        settle(self.root)
        self.assertEqual(self.tab.categories, {})

    def test_the_chooser_shows_names_and_not_which_design_runs_use(self):
        self.duplicate("Racer")
        self.use_for_runs("Racer")
        self.tab.refresh_designs()
        texts = list(self.tab.design_combo.cget("values"))
        self.assertIn("Racer", texts)
        self.assertFalse([t for t in texts if "used when running" in t])
        provided = self.tab.library.provided()[0].stem
        self.assertIn(f"{provided}   (provided, read-only)", texts)

    def test_the_dividers_move_the_panes_on_release(self):
        outer = next(w for w in self.tab.winfo_children() if isinstance(w, ttk.Panedwindow))
        middle = next(w for w in outer.winfo_children() if isinstance(w, ttk.Panedwindow))
        for split, horizontal in ((outer, True), (middle, False)):
            start = split.sashpos(0)
            at = {"x": start + 1, "y": 50} if horizontal else {"x": 50, "y": start + 1}
            to = {"x": start - 59, "y": 50} if horizontal else {"x": 50, "y": start - 59}
            split.event_generate("<ButtonPress-1>", **at)
            split.event_generate("<B1-Motion>", **to)
            settle(self.root)
            self.assertEqual(split.sashpos(0), start)
            split.event_generate("<ButtonRelease-1>", **to)
            settle(self.root)
            self.assertEqual(split.sashpos(0), start - 60)

    def test_the_parts_grid_fills_its_panel(self):
        self.tab.bottom.show("Parts")
        settle(self.root)
        page = self.tab.parts_grid.nametowidget(self.tab.parts_grid.winfo_parent())
        self.assertEqual(page.grid_slaves(), [self.tab.parts_grid])                 # nothing below the tiles
        pad = int(str(page.cget("padding")[0]))
        self.assertEqual(self.tab.parts_grid.winfo_height(), page.winfo_height() - 2 * pad)

    # saving, switching, renaming, deleting -------------------------------------------------------------
    def test_saving_writes_the_file(self):
        d = self.duplicate()
        self.tab.add_part(vs.LIDAR)
        self.assertIn("normal", [str(self.tab.save_button.cget("state")), "normal"])
        self.assertNotIn("disabled", self.tab.save_button.state())
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=True):
            self.assertTrue(self.tab.save())
        on_disk = scenecheck.load_jsonc(self.vehicles / "My quad.jsonc")
        self.assertIn("lidar", [s["type"] for s in on_disk["sensors"]])
        self.assertFalse(d.dirty)
        self.assertIn("disabled", self.tab.save_button.state())

    def test_saving_a_design_with_errors_asks_first(self):
        d = self.duplicate()
        d.get(d.find("sensors", "DownCamera"))["capture-interval"] = "fast"
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=False) as ask:
            self.assertFalse(self.tab.save())
        ask.assert_called_once()
        on_disk = scenecheck.load_jsonc(self.vehicles / "My quad.jsonc")
        self.assertEqual(on_disk["sensors"][1]["capture-interval"], 0.02)

    def test_switching_designs_with_unsaved_changes_offers_to_save(self):
        self.duplicate("First")
        self.tab.add_part(vs.LIDAR)
        self.tab.library.create("Second", vd.blank_document())
        self.tab.refresh_designs()
        index = next(i for i, c in enumerate(self.tab._design_choices) if c[2] == "Second")
        self.tab.design_combo.current(index)
        with mock.patch.object(vehicle_tab.messagebox, "askyesnocancel", return_value=None):   # Cancel: stay
            self.tab._on_design_selected()
        self.assertEqual(self.tab.design.name, "First")
        self.assertEqual(self.tab.design_combo.get(), "First")
        with mock.patch.object(vehicle_tab.messagebox, "askyesnocancel", return_value=False):  # No: discard
            self.tab.design_combo.current(next(i for i, c in enumerate(self.tab._design_choices) if c[2] == "Second"))
            self.tab._on_design_selected()
        self.assertEqual(self.tab.design.name, "Second")
        self.assertNotIn("lidar", [s["type"] for s in scenecheck.load_jsonc(self.vehicles / "First.jsonc")["sensors"]])

    def test_switching_and_saving(self):
        self.duplicate("First")
        self.tab.add_part(vs.LIDAR)
        self.tab.library.create("Second", vd.blank_document())
        self.tab.refresh_designs()
        self.tab.design_combo.current(next(i for i, c in enumerate(self.tab._design_choices) if c[2] == "Second"))
        with mock.patch.object(vehicle_tab.messagebox, "askyesnocancel", return_value=True), \
                mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=True):          # Yes: save
            self.tab._on_design_selected()
        self.assertEqual(self.tab.design.name, "Second")
        self.assertIn("lidar", [s["type"] for s in scenecheck.load_jsonc(self.vehicles / "First.jsonc")["sensors"]])

    def test_revert_discards_unsaved_changes(self):
        d = self.duplicate()
        self.tab.add_part(vs.LIDAR)
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=True):
            self.tab.revert()
        self.assertNotIn("lidar", [d2["type"] for d2 in self.tab.design.doc["sensors"]])
        self.assertFalse(self.tab.design.dirty)

    def test_renaming_a_design(self):
        self.duplicate("Old name")
        self.use_for_runs("Old name")
        with mock.patch.object(vehicle_tab.simpledialog, "askstring", return_value="New name"):
            self.tab.rename_design()
        self.assertEqual(self.tab.design.name, "New name")
        self.assertEqual(self.tab.library.names(), ["New name"])
        self.assertEqual(self.tab.library.selected(), "New name")          # still the one used when running
        self.assertEqual(self.app.run_settings.design_var.get(), "New name")

    def test_renaming_to_a_name_that_exists_is_refused(self):
        self.duplicate("One")
        self.tab.library.create("Two", vd.blank_document())
        self.tab.open_design("One")
        answers = iter(["Two", "Three"])
        with mock.patch.object(vehicle_tab.simpledialog, "askstring", side_effect=lambda *a, **k: next(answers)), \
                mock.patch.object(vehicle_tab.messagebox, "showerror") as error:
            self.tab.rename_design()
        error.assert_called_once()
        self.assertEqual(self.tab.library.names(), ["Three", "Two"])

    def test_deleting_a_design(self):
        self.duplicate("Doomed")
        self.use_for_runs("Doomed")
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=False):
            self.tab.delete_design()
        self.assertTrue((self.vehicles / "Doomed.jsonc").exists())
        with mock.patch.object(vehicle_tab.messagebox, "askyesno", return_value=True):
            self.tab.delete_design()
        self.assertFalse((self.vehicles / "Doomed.jsonc").exists())
        self.assertIsNone(self.tab.design)
        self.assertIsNone(self.tab.library.selected())
        self.assertEqual(self.app.run_settings.design_var.get(), PROVIDED_CHOICE)

    def test_provided_vehicles_cannot_be_deleted_or_renamed(self):
        self.assertTrue(self.tab.design.provided)
        with mock.patch.object(vehicle_tab.messagebox, "askyesno") as ask:
            self.tab.delete_design()
        ask.assert_not_called()
        self.assertEqual(len(self.tab.library.provided()), 1)

    # the link to Run settings ---------------------------------------------------------------------------
    def use_for_runs(self, name):
        """Choose the design runs fly, in Run settings."""
        self.app.run_settings.refresh_design_choices()
        self.app.run_settings.design_var.set(name)
        self.app.run_settings._design_chosen()

    def test_the_design_chosen_in_run_settings_is_the_one_runs_fly(self):
        self.duplicate("Racer")
        self.use_for_runs("Racer")
        self.assertEqual(self.tab.library.selected(), "Racer")
        self.assertEqual(self.app.run_settings.design_var.get(), "Racer")
        self.assertIn("Racer", self.app.run_settings.design_combo.cget("values"))
        started = []
        item = next(i for i, info in self.app.scripts.infos.items() if info.name == "takeoff_land.py")
        self.app.scripts.tree.selection_set(item)
        with mock.patch.object(self.app.controller, "_start", side_effect=started.append):
            self.app.controller.run()
        command = started[0]
        self.assertEqual(command[command.index("--design") + 1], "Racer")
        self.assertIn('of the design "Racer"', self.app.console.output.contents())

    def test_without_a_chosen_design_the_run_command_has_no_design_flag(self):
        started = []
        item = next(i for i, info in self.app.scripts.infos.items() if info.name == "takeoff_land.py")
        self.app.scripts.tree.selection_set(item)
        with mock.patch.object(self.app.controller, "_start", side_effect=started.append):
            self.app.controller.run()
        self.assertNotIn("--design", started[0])

    def test_run_settings_can_choose_the_design_too(self):
        self.duplicate("Racer")
        self.app.run_settings.refresh_design_choices()
        self.app.run_settings.design_var.set("Racer")
        self.app.run_settings._design_chosen()
        self.assertEqual(self.tab.library.selected(), "Racer")
        self.app.run_settings.design_var.set(PROVIDED_CHOICE)
        self.app.run_settings._design_chosen()
        self.assertIsNone(self.tab.library.selected())

    def test_run_settings_only_lists_designs_that_can_fly_here(self):
        self.duplicate("Flyer")
        d = self.tab.library.create("Other controller", vd.blank_document())
        d.set_controller_type("simple-flight-api")
        self.tab.library.save(d)
        self.app.run_settings.refresh_design_choices()
        values = list(self.app.run_settings.design_combo.cget("values"))
        self.assertIn("Flyer", values)
        self.assertNotIn("Other controller", values)
        self.assertEqual(values[0], PROVIDED_CHOICE)

    def test_closing_the_window_asks_about_unsaved_designs(self):
        self.duplicate()
        self.tab.add_part(vs.LIDAR)
        closed = []
        with mock.patch.object(self.root, "destroy", side_effect=lambda: closed.append(1)), \
                mock.patch.object(vehicle_tab.messagebox, "askyesnocancel", return_value=None):
            self.app.on_close()
        self.assertEqual(closed, [])                      # canceled: the window stays
        with mock.patch.object(self.root, "destroy", side_effect=lambda: closed.append(1)), \
                mock.patch.object(vehicle_tab.messagebox, "askyesnocancel", return_value=False):
            self.app.on_close()
        self.assertEqual(closed, [1])

    def test_the_window_is_still_never_smaller_than_its_contents(self):
        settle(self.root)
        min_w, min_h = self.root.minsize()
        # the window may not be taller or wider than the screen less room for the taskbar (see App._room)
        room_w = self.root.winfo_screenwidth() - self.app.px(40)
        room_h = self.root.winfo_screenheight() - self.app.px(90)
        self.assertGreaterEqual(min_w, min(self.root.winfo_reqwidth(), room_w) - 1)
        self.assertGreaterEqual(min_h, min(self.root.winfo_reqheight(), room_h) - 1)

    def test_closing_the_window_hides_it_and_keeps_unsaved_changes(self):
        d = self.duplicate()
        self.tab.add_part(vs.GPS)
        self.app.vehicle_window.withdraw()
        settle(self.root)
        self.assertFalse(self.tab.winfo_ismapped())
        self.assertIs(self.tab.design, d)
        self.assertTrue(d.dirty)
        with mock.patch.object(vehicle_tab.messagebox, "askyesnocancel", return_value=None) as ask:
            self.app.on_close()                                                   # the main window still asks
        ask.assert_called_once()
        self.assertTrue(self.app._alive)

    def test_ctrl_z_undoes_in_the_vehicle_window(self):
        d = self.duplicate()
        self.tab.add_part(vs.GPS)
        count = len(d.blocks("sensors"))
        self.tab.vehicle_tree.focus_set()
        self.tab.vehicle_tree.event_generate("<Control-z>")
        self.assertEqual(len(d.blocks("sensors")), count - 1)

    # fixes of the walkthrough ------------------------------------------------------------------------
    def count_validations(self, action):
        real, calls = vd.Design.issues, []

        def counting(design):
            calls.append(1)
            return real(design)

        with mock.patch.object(vd.Design, "issues", counting):
            action()
        return len(calls)

    def test_selecting_a_part_does_not_validate_and_an_edit_validates_once(self):
        d = self.duplicate()
        cam = d.find("sensors", "DownCamera")
        self.assertEqual(self.count_validations(lambda: self.tab.select_block(cam)), 0)
        self.assertGreater(len(self.tab.fields), 100)  # the camera has a big form, which used to mean a validation per field
        self.assertEqual(self.count_validations(lambda: self.tab.commit_field(("capture-interval",), "0.1")), 1)

    def test_a_field_with_an_error_is_marked_red_and_unmarked_when_fixed(self):
        d = self.duplicate()
        self.tab.select_block(d.find("sensors", "DownCamera"))
        self.tab.commit_field(("capture-interval",), "")  # required: emptying it is an error
        self.assertEqual(str(self.tab.fields[("capture-interval",)].label.cget("foreground")), colors.ERROR)
        self.tab.commit_field(("capture-interval",), "0.1")
        self.assertEqual(str(self.tab.fields[("capture-interval",)].label.cget("foreground")), "")

    def test_a_design_named_like_the_open_provided_vehicle_can_be_opened(self):
        provided = self.tab.library.provided()[0]
        self.tab.library.create(provided.stem, vd.blank_document())
        self.tab.open_design(None, provided=provided)
        self.tab.refresh_designs()
        mine = next(i for i, c in enumerate(self.tab._design_choices) if c[1] == "mine" and c[2] == provided.stem)
        self.tab.design_combo.current(mine)
        self.tab._on_design_selected()
        self.assertFalse(self.tab.design.provided)
        self.assertEqual(self.tab.design.name, provided.stem)



if __name__ == "__main__":
    unittest.main()
