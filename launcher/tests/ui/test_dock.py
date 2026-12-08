"""ui/dock/dock.py in the real window: moving, closing and reopening panels, the View menu, empty areas, and dragging
tabs."""
import os
import unittest
from unittest import mock

from .window_fixture import GUI, NEEDS_GUI, WindowTest


@unittest.skipUnless(GUI, NEEDS_GUI)
class Dock(WindowTest):
    def setUp(self):
        super().setUp()
        self.dock = self.app.dock
        self.root.geometry("1300x850+40+40")
        self.root.deiconify()
        self.settle()

    def settle(self):
        for _ in range(6):
            self.root.update()

    def shown_in(self, panel):
        """The area body the panel is packed into ("" when it is hidden)."""
        widget = self.dock.panels[panel]
        return str(widget.pack_info()["in"]) if widget.winfo_manager() == "pack" else ""

    def test_moving_a_panel_keeps_the_same_widget_and_native_window(self):
        widget, handle = self.app.run_settings, self.app.run_settings.winfo_id()
        for area in ("left", "right", "bottom", "center"):
            self.dock.move("run_settings", area)
            self.settle()
            self.assertEqual(self.shown_in("run_settings"), str(self.dock.areas[area].body), area)
            self.assertIs(self.dock.panels["run_settings"], widget)
            self.assertEqual(widget.winfo_id(), handle)
            self.assertTrue(widget.winfo_ismapped(), area)

    @unittest.skipUnless(os.name == "nt", "a native child window is a Windows window")
    def test_a_native_window_inside_the_simulator_panel_goes_with_it_and_is_only_hidden_when_closed(self):
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                           ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                           wintypes.HINSTANCE, wintypes.LPVOID]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.GetParent.argtypes = [wintypes.HWND]
        user32.GetParent.restype = wintypes.HWND
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        frame = self.app.simulator.view
        self.dock.activate("simulator")
        self.settle()
        child = user32.CreateWindowExW(0, "STATIC", "stand-in for Unreal", 0x40000000 | 0x10000000, 0, 0, 200, 100,
                                       frame.winfo_id(), None, None, None)  # WS_CHILD | WS_VISIBLE
        self.assertTrue(child)
        self.addCleanup(user32.DestroyWindow, child)
        for area in ("left", "right", "center"):
            self.dock.move("simulator", area)
            self.settle()
            self.assertEqual(user32.GetParent(child), frame.winfo_id(), area)
            self.assertTrue(user32.IsWindowVisible(child), area)
        self.dock.close("simulator")
        self.settle()
        self.assertEqual(user32.GetParent(child), frame.winfo_id())  # still inside, only hidden
        self.assertFalse(user32.IsWindowVisible(child))
        self.dock.show("simulator")
        self.settle()
        self.assertTrue(user32.IsWindowVisible(child))

    def test_closing_hides_a_panel_and_the_view_menu_reopens_it(self):
        self.dock.close("console")
        self.settle()
        self.assertEqual(self.shown_in("console"), "")
        self.assertNotIn("console", self.dock.bottom.tabs)
        self.assertFalse(self.dock.view_vars["console"].get())
        menu = self.root.nametowidget(self.root["menu"])
        view = self.root.nametowidget(menu.entrycget("View", "menu"))
        titles = [view.entrycget(i, "label") for i in range(view.index("end") + 1) if view.type(i) != "separator"]
        self.assertEqual(titles, ["Vehicle", "Scripts", "Simulator", "Run settings", "Console", "Values", "Reset layout"])
        view.invoke("Console")
        self.settle()
        self.assertEqual(self.shown_in("console"), str(self.dock.bottom.body))
        self.assertTrue(self.dock.view_vars["console"].get())
        view.invoke("Console")  # unchecking it closes it again
        self.assertEqual(self.dock.layout.area_of("console"), None)

    def test_the_close_mark_on_a_tab_closes_it(self):
        tab = self.dock.center.tabs["simulator"]
        tab.close.event_generate("<ButtonRelease-1>")
        self.settle()
        self.assertEqual(self.dock.layout.closed, {"simulator": "center"})
        self.assertEqual(list(self.dock.center.tabs), ["run_settings"])

    def test_reset_layout_puts_every_panel_back(self):
        start = {n: list(a.panels) for n, a in self.dock.layout.areas.items()}
        self.dock.move("scripts", "right")
        self.dock.close("console")
        self.dock.reset()
        self.settle()
        self.assertEqual({n: list(a.panels) for n, a in self.dock.layout.areas.items()}, start)
        self.assertEqual(self.shown_in("console"), str(self.dock.bottom.body))

    def test_an_emptied_area_leaves_its_split_and_comes_back(self):
        self.dock.move("values", "left")
        self.settle()
        self.assertNotIn(str(self.dock.right), [str(p) for p in self.dock.outer.panes()])
        height = self.app.run_settings.winfo_height()
        self.dock.close("console")
        self.settle()
        self.assertEqual([str(p) for p in self.dock.middle.panes()], [str(self.dock.center)])
        self.assertGreater(self.app.run_settings.winfo_height(), height)   # the center took the room
        self.dock.move("values", "right")
        self.dock.show("console")
        self.settle()
        self.assertEqual([str(p) for p in self.dock.outer.panes()],
                         [str(self.dock.left), str(self.dock.middle), str(self.dock.right)])
        self.assertEqual(self.dock.right.winfo_width(), self.dock.layout.areas["right"].size)  # at its saved size

    def test_a_dragged_sash_is_remembered(self):
        x = self.dock.left.winfo_width()
        self.dock.outer.sashpos(0, x + 40)
        self.settle()
        self.dock._record_sizes()
        self.assertEqual(self.dock.layout.areas["left"].size, self.dock.left.winfo_width())
        self.assertGreater(self.dock.layout.areas["left"].size, x + 30)

    def test_a_sash_dragged_with_the_mouse_moves_on_release_and_is_remembered(self):
        split, x = self.dock.outer, self.dock.outer.sashpos(0)
        y = split.winfo_height() // 2
        split.event_generate("<ButtonPress-1>", x=x + 1, y=y)
        split.event_generate("<B1-Motion>", x=x + 61, y=y)
        self.settle()
        self.assertEqual(split.sashpos(0), x)
        split.event_generate("<ButtonRelease-1>", x=x + 61, y=y)
        self.settle()
        self.assertEqual(split.sashpos(0), x + 60)
        self.assertEqual(self.dock.layout.areas["left"].size, self.dock.left.winfo_width())

    def drag(self, panel, to_x, to_y, release=True):
        """Press a tab, pull it past the threshold, move it to the screen point (to_x, to_y) and let go there."""
        tab = next(a.tabs[panel] for a in self.dock.areas.values() if panel in a.tabs).title
        x, y = tab.winfo_rootx() + 5, tab.winfo_rooty() + 5
        tab.event_generate("<ButtonPress-1>", x=5, y=5, rootx=x, rooty=y)
        tab.event_generate("<B1-Motion>", x=25, y=25, rootx=x + 20, rooty=y + 20)
        tab.event_generate("<B1-Motion>", rootx=to_x, rooty=to_y)
        self.root.update()
        if release:
            tab.event_generate("<ButtonRelease-1>", rootx=to_x, rooty=to_y)
            self.settle()

    def test_dragging_a_tab_to_another_areas_strip_puts_it_between_the_tabs_there(self):
        first = self.dock.center.tabs["simulator"]
        self.drag("console", first.winfo_rootx() + first.winfo_width() - 3, first.winfo_rooty() + 5)  # right half of the first
        self.assertEqual(self.dock.layout.areas["center"].panels, ["simulator", "console", "run_settings"])
        self.assertTrue(self.dock.is_showing("console"))
        self.assertEqual([str(p) for p in self.dock.middle.panes()], [str(self.dock.center)])  # the bottom emptied and left

    def test_dragging_a_tab_onto_an_area_body_adds_it_last(self):
        body = self.dock.right.body
        self.drag("scripts", body.winfo_rootx() + 20, body.winfo_rooty() + 60)
        self.assertEqual(self.dock.layout.areas["right"].panels, ["values", "scripts"])

    def test_dragging_to_the_edge_of_an_empty_area_brings_it_back(self):
        self.dock.move("values", "bottom")
        self.settle()
        outer = self.dock.outer
        edge_x, mid_y = outer.winfo_rootx() + outer.winfo_width() - 5, outer.winfo_rooty() + outer.winfo_height() // 2
        self.drag("console", edge_x, mid_y, release=False)
        self.assertEqual(len(self.dock._hints), 1)          # the empty right area is shown faintly while dragging
        self.dock.release()
        self.settle()
        self.assertEqual(self.dock.layout.areas["right"].panels, ["console"])
        self.assertEqual(self.dock._hints, [])

    def test_a_short_pull_is_a_click_and_esc_cancels_a_drag(self):
        tab = self.dock.center.tabs["simulator"].title
        x, y = tab.winfo_rootx() + 5, tab.winfo_rooty() + 5
        tab.event_generate("<ButtonPress-1>", rootx=x, rooty=y)
        tab.event_generate("<B1-Motion>", rootx=x + 2, rooty=y + 1)
        tab.event_generate("<ButtonRelease-1>", rootx=x + 2, rooty=y + 1)
        self.settle()
        self.assertTrue(self.dock.is_showing("simulator"))     # pressed: shown, and not moved
        self.assertEqual(self.dock.layout.areas["center"].panels, ["simulator", "run_settings"])
        body = self.dock.left.body
        self.drag("simulator", body.winfo_rootx() + 20, body.winfo_rooty() + 60, release=False)
        self.assertIsNotNone(self.dock._indicator)
        self.dock.cancel_drag()                                 # what Esc does
        self.dock.release()
        self.settle()
        self.assertIsNone(self.dock._indicator)
        self.assertEqual(self.dock.layout.areas["left"].panels, ["scripts"])

    def test_esc_is_bound_only_while_dragging(self):
        body = self.dock.left.body
        self.drag("simulator", body.winfo_rootx() + 20, body.winfo_rooty() + 60, release=False)
        self.assertTrue(self.root.bind("<Escape>"))
        with mock.patch.object(self.dock, "move") as move:
            self.dock.cancel_drag()
            self.dock.release()
        move.assert_not_called()
        self.assertFalse(self.root.bind("<Escape>"))


if __name__ == "__main__":
    unittest.main()
