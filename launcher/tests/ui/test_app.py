"""ui/app.py: the window shell: its toolbar, dock and status bar, what the panels share (one Console, one set of value
boxes), the layout file, and closing."""
import io
import json
import queue
import tkinter as tk
import unittest
from pathlib import Path
from tkinter import ttk
from unittest import mock

from mrrsim.core import config
from mrrsim.ui import app as window
from mrrsim.ui.common import menubar
from mrrsim.ui.common.values import NO_VALUE

from .window_fixture import GUI, NEEDS_GUI, WindowTest


class Main(unittest.TestCase):
    """Starting the window; no window is opened here."""

    def test_settings_that_cannot_be_read_give_an_error_box_and_code_2(self):
        for where, error in (("find_config", FileNotFoundError("mrrsim.toml not found")),
                             ("load", PermissionError("access is denied")), ("load", config.ConfigError("bad value"))):
            with mock.patch.object(window.os, "name", "posix"), \
                    mock.patch.object(window.paths, "find_config", return_value=Path("mrrsim.toml")), \
                    mock.patch.object(window.paths if where == "find_config" else window.config, where, side_effect=error), \
                    mock.patch.object(window, "_error_box") as box, mock.patch.object(window.tk, "Tk") as root:
                self.assertEqual(window.main(), 2, where)
            self.assertIn(str(error), box.call_args.args[0])
            root.assert_not_called()

    def test_a_window_closed_to_reopen_is_opened_again(self):
        windows = [mock.Mock(reopen=True), mock.Mock(reopen=False)]  # Preferences' Save closed the first one
        with mock.patch.object(window.os, "name", "posix"), mock.patch.object(window.tk, "Tk") as root, \
                mock.patch.object(window, "App", side_effect=windows) as app:
            self.assertEqual(window.main(mock.Mock()), 0)
        self.assertEqual(app.call_count, 2)
        self.assertEqual(root.return_value.mainloop.call_count, 2)


@unittest.skipUnless(GUI, NEEDS_GUI)
class Shared(WindowTest):
    def labels(self):
        return {k: v.cget("text") for k, v in self.app.values.labels.items()}

    def poll_now(self):
        """Run the window's poll at once, in place of its pending timer."""
        self.root.after_cancel(self.app._poll_id)
        self.app._poll()

    def fake_run(self) -> mock.Mock:
        runner = self.app.runner = mock.Mock(events=queue.Queue(), running=True)
        return runner

    def close_during_the_run(self):
        with mock.patch.object(window.messagebox, "askyesno", return_value=True), \
                mock.patch.object(self.app.vehicles_tab, "confirm_discard", return_value=True), \
                mock.patch.object(self.app.controller, "stop") as stop:
            self.app.on_close()
        stop.assert_called_once()
        self.assertTrue(self.app.closing)

    def submenu(self, label):
        menu = self.root.nametowidget(self.root["menu"])
        return self.root.nametowidget(menu.entrycget(label, "menu"))

    def test_the_menu_bar_is_file_edit_view_help(self):
        menu = self.root.nametowidget(self.root["menu"])
        labels = [menu.entrycget(i, "label") for i in range(menu.index("end") + 1)]
        self.assertEqual(labels, ["File", "Edit", "View", "Help"])
        self.assertIsNone(self.submenu("File").index("end"))  # empty
        self.assertEqual(self.submenu("Edit").entrycget(0, "label"), "Preferences...")
        self.assertIsNotNone(self.submenu("View").index("end"))
        self.assertEqual(self.submenu("Help").entrycget(0, "label"), "Documentation")

    def test_view_vehicle_opens_the_vehicle_window_or_brings_it_to_the_front(self):
        self.root.deiconify()                                               # it is shown over the main window
        vehicle_window = self.app.vehicle_window
        self.assertFalse(vehicle_window.winfo_ismapped())                   # made with the main window, hidden
        self.assertEqual(self.submenu("View").entrycget(0, "label"), "Vehicle")
        self.submenu("View").invoke("Vehicle")
        self.root.update()
        self.assertTrue(vehicle_window.winfo_ismapped())
        self.assertEqual(vehicle_window.title(), "Vehicle")
        with mock.patch.object(vehicle_window, "lift") as lift:
            self.submenu("View").invoke("Vehicle")                           # open: to the front
        lift.assert_called_once()
        self.root.tk.call(vehicle_window.protocol("WM_DELETE_WINDOW"))     # its close button only hides it
        self.root.update()
        self.assertFalse(vehicle_window.winfo_ismapped())
        self.assertTrue(vehicle_window.winfo_exists())

    def test_the_vehicle_window_stays_in_front_when_the_main_window_takes_the_front(self):
        """It opened behind the main window: the main window was made active again as the View menu closed."""
        self.root.deiconify()
        self.app.vehicle_window.show()
        self.root.update()
        self.root.lift()                                                   # what the menu closing did
        self.root.focus_force()
        for _ in range(8):
            self.root.update()
        above = self.root.tk.call("wm", "stackorder", str(self.app.vehicle_window), "isabove", str(self.root))
        self.assertTrue(int(above))

    def test_the_vehicle_window_can_be_minimized_and_maximized_and_has_its_own_taskbar_button(self):
        import ctypes

        self.root.deiconify()
        self.app.vehicle_window.show()
        self.root.update()
        hwnd = int(self.app.vehicle_window.wm_frame(), 16)
        user32 = ctypes.windll.user32
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        style, ex_style = user32.GetWindowLongPtrW(hwnd, -16), user32.GetWindowLongPtrW(hwnd, -20)
        self.assertTrue(style & 0x00020000 and style & 0x00010000)          # WS_MINIMIZEBOX, WS_MAXIMIZEBOX
        self.assertTrue(ex_style & 0x00040000)                               # WS_EX_APPWINDOW
        self.app.vehicle_window.state("zoomed")
        self.root.update()
        self.assertEqual(self.app.vehicle_window.state(), "zoomed")
        self.app.vehicle_window.iconify()
        self.root.update()
        self.assertEqual(self.app.vehicle_window.state(), "iconic")
        self.app.vehicle_window.show()                                       # View > Vehicle brings it back
        self.root.update()
        self.assertTrue(self.app.vehicle_window.winfo_ismapped())

    def test_the_vehicle_window_opens_at_85_percent_with_the_main_windows_panel_sizes(self):
        self.root.deiconify()
        self.app.vehicle_window.show()
        for _ in range(8):
            self.root.update()
        room = self.app._room()
        want = [min(int(self.app.px(n) * 0.85), r) for n, r in zip(window.START_SIZE, room)]
        got = [self.app.vehicle_window.winfo_width(), self.app.vehicle_window.winfo_height()]
        self.assertEqual(got, want)
        sizes = window.model.default_sizes(self.app.scale)
        designer = self.app.vehicles_tab
        left, right = designer.vehicle_panel.master, designer.settings_panel.master
        self.assertEqual((left.winfo_width(), right.winfo_width()), (sizes["left"], sizes["right"]))
        self.assertEqual(designer.bottom.master.winfo_height(), sizes["bottom"])

    def test_a_saved_layout_with_the_old_vehicles_panel_loses_it(self):
        self.root.destroy()
        self.workdir.mkdir(parents=True, exist_ok=True)
        layout = window.model.default_layout(window.PANELS)
        layout.areas["center"].panels.insert(1, "vehicles")
        (self.workdir / "layout.json").write_text(json.dumps(window.model.to_json(layout)), encoding="utf-8")
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = window.App(self.root, self.cfg)
        self.assertEqual(self.app.dock.layout.areas["center"].panels, ["simulator", "run_settings"])
        self.assertNotIn("vehicles", self.app.dock.view_vars)

    def test_help_documentation_opens_the_docs_in_the_browser(self):
        with mock.patch.object(window.webbrowser, "open") as browser:
            self.submenu("Help").invoke("Documentation")
        browser.assert_called_once_with("https://missourimrr.github.io/simulation/")

    def test_edit_preferences_opens_the_preferences_window(self):
        self.submenu("Edit").invoke("Preferences...")
        self.assertEqual(self.app._preferences.title(), "Preferences")

    def reopen_with(self, saved_colors):
        """A new window, after these colors were saved."""
        self.root.destroy()
        self.workdir.mkdir(parents=True, exist_ok=True)
        (self.workdir / "colors.json").write_text(json.dumps({"version": 1, "colors": saved_colors}), encoding="utf-8")
        self.addCleanup(window.appearance.apply, {})
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = window.App(self.root, self.cfg)

    def test_a_new_window_uses_the_saved_colors_and_keeps_the_windows_look(self):
        self.reopen_with({"STATUS_BAR": "#202020"})
        self.assertEqual(self.app.status.cget("background"), "#202020")
        self.assertEqual(self.app.dock.center.tabs["simulator"].title.cget("background"), window.colors.TAB_STRIP)
        self.assertFalse(self.app.painted)
        self.assertNotEqual(ttk.Style(self.root).theme_use(), window.theme.THEME)
        self.assertIsNone(self.app.menubar)  # Windows' own menu bar
        self.assertTrue(str(self.root["menu"]))

    def test_the_dark_theme_draws_the_whole_window_dark(self):
        dark = window.colors.DARK_THEME
        self.reopen_with(dark)
        style = ttk.Style(self.root)
        self.assertTrue(self.app.painted)
        self.assertEqual(style.theme_use(), window.theme.THEME)
        self.assertEqual(str(self.root.cget("background")), dark["WINDOW"])
        self.assertEqual(style.lookup("TButton", "background"), dark["BUTTON"])
        self.assertEqual(style.lookup("Treeview", "fieldbackground"), dark["SURFACE"])
        self.assertEqual(str(self.app.console.output.text.cget("background")), dark["SURFACE"])  # the Console
        self.assertEqual(str(self.app.console.output.text.cget("foreground")), dark["TEXT"])
        self.assertEqual(str(self.app.run_settings.details.cget("background")), dark["WINDOW"])  # plain tk labels
        self.assertEqual(self.app.dock.center.tabs["run_settings"].title.cget("background"), dark["SURFACE"])  # active tab
        self.assertEqual(int(style.lookup("Treeview", "rowheight")),  # the sizes are set for the drawn style too
                         self.app.font.metrics("linespace") + self.app.px(18))

    def test_in_the_dark_theme_a_list_shows_its_selection_in_the_selection_colors(self):
        dark = window.colors.DARK_THEME
        self.reopen_with(dark)
        listbox = tk.Listbox(self.root)  # as in a combobox's list
        self.assertEqual((str(listbox.cget("background")), str(listbox.cget("foreground"))), (dark["SURFACE"], dark["TEXT"]))
        self.assertEqual(str(listbox.cget("selectforeground")), dark["SELECTION_TEXT"])
        self.assertEqual(str(listbox.cget("selectbackground")), dark["SELECTION"])
        self.assertEqual(str(self.app.console.output.text.cget("selectforeground")), dark["SELECTION_TEXT"])

    def test_in_the_dark_theme_a_combobox_list_opens_with_no_frame_line(self):
        self.reopen_with(window.colors.DARK_THEME)
        style = ttk.Style(self.root)
        self.assertEqual(int(style.lookup("ComboboxPopdownFrame", "borderwidth")), 0)
        with mock.patch.object(window.theme.embed, "no_border") as no_border:
            self.root.tk.call("ttk::combobox::Post", str(self.app.run_settings.design_combo))
            self.root.update()
        no_border.assert_called()  # the list's own window, as it opens
        self.root.tk.call("ttk::combobox::Unpost", str(self.app.run_settings.design_combo))

    def test_the_dark_theme_draws_its_own_menu_bar(self):
        dark = window.colors.DARK_THEME
        self.reopen_with(dark)
        bar = self.app.menubar
        self.assertEqual(str(self.root["menu"]), "")  # not Windows' own, which stays light
        self.assertEqual(list(bar.titles), ["File", "Edit", "View", "Help"])
        self.assertEqual((str(bar.cget("background")), bar.titles["View"].cget("foreground")), (dark["WINDOW"], dark["TEXT"]))
        self.assertLess(int(bar.grid_info()["row"]), int(self.app.toolbar.grid_info()["row"]))  # above the toolbar
        bar.open("File")
        self.assertIsNone(bar.popup)  # empty: nothing opens
        with mock.patch.object(menubar.embed, "no_border") as no_border:
            bar.open("View")
        no_border.assert_called_once()  # its window has no frame line
        rows = [r for r in bar.popup.winfo_children() if r.winfo_children()]
        self.assertEqual({int(r.cget("highlightthickness")) for r in rows}, {0})  # no outline: only right-click menus have one
        self.assertEqual([r.winfo_children()[1].cget("text") for r in rows],
                         ["Vehicle", "Scripts", "Simulator", "Run settings", "Console", "Values", "Reset layout"])
        self.assertEqual([r.winfo_children()[0].cget("text") for r in rows], [""] + [menubar.CHECK] * 5 + [""])
        self.assertEqual(str(bar.popup.cget("background")), dark["SURFACE"])
        console = next(e for e in bar.menus["View"].entries if e.get("label") == "Console")
        bar.choose(console)  # closes the menu, then the panel
        self.assertIsNone(bar.popup)
        self.assertIsNone(self.app.dock.layout.area_of("console"))
        bar.menus["View"].invoke("Console")
        self.assertEqual(self.app.dock.layout.area_of("console"), "bottom")
        bar.open("Help")
        bar._pressed(mock.Mock(x_root=-30000, y_root=-30000))  # a press outside the menu
        self.assertIsNone(bar.popup)
        with mock.patch.object(window.webbrowser, "open") as browser:
            bar.menus["Help"].invoke("Documentation")
        browser.assert_called_once_with(window.DOCS_URL)
        bar.menus["Edit"].invoke("Preferences...")
        self.assertEqual(self.app._preferences.title(), "Preferences")

    def test_the_dark_theme_draws_the_right_click_menus_too(self):
        dark = window.colors.DARK_THEME
        self.reopen_with(dark)
        panel = self.app.scripts
        examples = next(i for i in panel.tree.get_children() if panel.tree.item(i, "text") == "Examples")
        with mock.patch.object(panel, "rename") as rename:
            menu = panel.menu_for(examples)
        self.assertIsInstance(menu, menubar.PopupMenu)
        with mock.patch.object(menubar.embed, "no_border") as no_border:
            menu.tk_popup(-30000, -30000)
        no_border.assert_called_once()
        self.assertEqual((menu.popup.winfo_rootx(), menu.popup.winfo_rooty()), (0, 0))  # moved onto the screen
        rows = [r for r in menu.popup.winfo_children() if r.winfo_children()]
        self.assertEqual([r.winfo_children()[1].cget("text") for r in rows], ["Rename", "Edit", "Remove"])
        self.assertEqual({str(r.winfo_children()[1].cget("foreground")) for r in rows}, {dark["MUTED"]})  # grayed out
        rows[0].winfo_children()[1].event_generate("<ButtonRelease-1>")
        rename.assert_not_called()  # a grayed-out entry does nothing
        menu._pressed(mock.Mock(x_root=-30000, y_root=-30000))  # a press outside the menu
        self.assertIsNone(menu.popup)
        with mock.patch.object(panel, "refresh") as panel_refresh:
            menu = panel.menu_for("")
            menu.tk_popup(0, 0)
            row = next(r for r in menu.popup.winfo_children() if r.winfo_children())
            outline = window.theme.mix(dark["SELECTION"], dark["SELECTION_TEXT"], 0.45)
            self.root.update()  # shown, so it gets the pointer's events
            row.event_generate("<Enter>")
            self.assertEqual((str(row.cget("highlightbackground")), int(row.cget("highlightthickness"))), (outline, 1))
            row.event_generate("<Leave>")
            self.assertEqual(str(row.cget("highlightbackground")), dark["SURFACE"])  # no outline
            menu.choose(next(e for e in menu.entries if e.get("label") == "Refresh"))
        panel_refresh.assert_called_once()
        self.assertIsNone(menu.popup)

    def test_the_default_layout_puts_scripts_left_the_work_in_the_center_console_below_and_values_right(self):
        areas = {name: (area.panels, area.active) for name, area in self.app.dock.layout.areas.items()}
        self.assertEqual(areas, {"left": (["scripts"], "scripts"),
                                 "center": (["simulator", "run_settings"], "run_settings"),
                                 "right": (["values"], "values"), "bottom": (["console"], "console")})
        self.assertEqual([t.title.cget("text") for t in self.app.dock.center.tabs.values()],
                         ["Simulator", "Run settings"])

    def test_the_toolbar_is_above_the_dock_and_the_status_bar_below(self):
        self.root.deiconify()
        for _ in range(8):
            self.root.update()
        toolbar, dock, status = self.app.toolbar, self.app.dock.outer, self.app.status
        self.assertLess(toolbar.winfo_rooty() + toolbar.winfo_height(), dock.winfo_rooty() + 1)
        self.assertLessEqual(dock.winfo_rooty() + dock.winfo_height(), status.winfo_rooty())
        self.assertGreater(self.app.run_settings.winfo_rootx(), self.app.scripts.winfo_rootx())       # center right of left
        self.assertGreater(self.app.values.winfo_rootx(), self.app.run_settings.winfo_rootx())        # right of center
        self.assertGreater(self.app.console.winfo_rooty(), self.app.run_settings.winfo_rooty())       # bottom below center

    def test_the_shipped_iarc_drone_is_in_both_vehicle_lists_from_the_start(self):
        self.assertIn("IARC Drone", self.app.library.names())
        self.assertIn("IARC Drone", self.app.run_settings.design_combo.cget("values"))  # any script may fly it

    def test_the_window_starts_ready(self):
        self.assertEqual(self.app.status.cget("text"), "Ready")

    def test_the_boxes_start_empty(self):
        self.assertEqual(self.labels(), {"altitude": NO_VALUE, "throttle": NO_VALUE})

    def test_values_go_to_the_boxes_and_not_to_the_console(self):
        for line in ("[script] taking off", "[script]  Altitude:  12.3456", "[script] Throttle %: 53", "[script] Altitude: 19.9"):
            self.app.controller.handle_line(line)
        self.assertEqual(self.labels(), {"altitude": "19.90", "throttle": "53"})
        self.assertIn("taking off", self.text())
        self.assertNotIn("Altitude", self.text())
        self.assertNotIn("Throttle", self.text())

    def test_closed_console_and_values_still_take_every_line_and_value(self):
        self.app.dock.close("console")
        self.app.dock.close("values")
        for line in ("[script] taking off", "[script] Altitude: 7.5", "21:00:00 ERROR something"):
            self.app.controller.handle_line(line)
        self.app.dock.show("console")
        self.app.dock.show("values")
        self.assertIn("taking off", self.text())
        self.assertIn("error", self.app.console.output.text.tag_names("end - 2 lines"))   # colored as ever
        self.assertEqual(self.labels()["altitude"], "7.50")
        self.app.clear_output()
        self.assertEqual(self.text().strip(), "")

    def test_a_new_run_clears_the_boxes(self):
        self.app.controller.handle_line("[script] Altitude: 4")
        self.app.reset_values()
        self.assertEqual(self.labels()["altitude"], NO_VALUE)

    def test_a_finished_run_gives_the_simulator_window_back(self):
        embedder = mock.Mock()
        self.app.simulator.view.embedder = embedder
        self.app._finished(0)
        embedder.release.assert_called_once()
        self.assertIsNone(self.app.simulator.view.embedder)

    def test_the_window_is_never_smaller_than_its_contents(self):
        self.root.update()
        min_w, min_h = self.root.minsize()
        room_w, room_h = self.app._room()  # never taller or wider than the screen less room for the taskbar
        self.assertGreaterEqual(min_w, min(self.root.winfo_reqwidth(), room_w) - 1)
        self.assertGreaterEqual(min_h, min(self.root.winfo_reqheight(), room_h) - 1)

    def test_the_vehicle_window_and_run_settings_share_the_design_library(self):
        self.assertIs(self.app.vehicles_tab.library, self.app.library)
        self.assertIs(self.app.run_settings.library, self.app.library)

    def test_the_layout_and_the_window_place_are_saved_and_a_new_window_opens_with_them(self):
        self.app.dock.move("console", "right", 0)
        self.app.dock.close("simulator")
        self.root.geometry("1000x700+30+40")
        self.root.deiconify()
        for _ in range(8):
            self.root.update()
        self.app.save_layout()
        saved = json.loads((self.workdir / "layout.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["areas"]["right"]["panels"], ["console", "values"])
        self.assertEqual(saved["closed"], {"simulator": "center"})
        self.assertTrue(saved["geometry"].startswith("1000x700"))
        self.root.destroy()
        self.root = tk.Tk()
        self.root.withdraw()
        with mock.patch.object(window.embed, "on_a_monitor", return_value=True):
            self.app = window.App(self.root, self.cfg)
        self.assertEqual(self.app.dock.layout.areas["right"].panels, ["console", "values"])
        self.assertFalse(self.app.dock.view_vars["simulator"].get())  # unchecked in the View menu
        self.root.deiconify()
        for _ in range(8):
            self.root.update()
        self.assertEqual(self.root.geometry(), saved["geometry"])

    def test_changes_are_saved_after_a_moment_and_on_close(self):
        layout_file = self.workdir / "layout.json"
        self.app.dock.close("values")
        self.assertIsNotNone(self.app._save_id)                         # pending, not written at once
        self.assertTrue(self.pump(layout_file.is_file, 3))
        self.assertEqual(json.loads(layout_file.read_text(encoding="utf-8"))["closed"], {"values": "right"})
        self.app.dock.show("values")
        with mock.patch.object(self.app.vehicles_tab, "confirm_discard", return_value=True):
            self.app.on_close()
        self.assertEqual(json.loads(layout_file.read_text(encoding="utf-8"))["closed"], {})

    def test_a_damaged_layout_file_gives_the_starting_layout(self):
        self.root.destroy()
        self.workdir.mkdir(parents=True, exist_ok=True)
        (self.workdir / "layout.json").write_text("{damaged", encoding="utf-8")
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = window.App(self.root, self.cfg)
        self.assertEqual(self.app.dock.layout.areas["center"].active, "run_settings")

    def test_destroying_the_window_stops_its_timers(self):
        self.app.dock.close("values")  # a save is pending too
        pending = [self.app._poll_id, self.app._save_id]
        self.assertNotIn(None, pending)
        self.root.destroy()
        self.assertEqual((self.app._poll_id, self.app._save_id), (None, None))
        left = self.root.tk.splitlist(self.root.tk.call("after", "info"))
        self.assertFalse(set(pending) & set(left))

    def test_closing_during_a_run_stops_it_and_the_end_of_the_run_closes_the_window(self):
        runner = self.fake_run()
        self.close_during_the_run()
        self.poll_now()
        self.assertTrue(self.app._alive)  # the launcher is still shutting down
        runner.running = False
        runner.events.put(("exit", 0))
        self.poll_now()
        self.assertFalse(self.app._alive)
        self.assertIsNone(self.app._poll_id)  # and nothing is left to fire
        runner.kill.assert_not_called()

    def test_a_run_that_will_not_stop_is_killed_after_the_wait(self):
        runner = self.fake_run()
        self.close_during_the_run()
        self.assertEqual(self.app._closing_left_s, window.CLOSE_WAIT_S)
        self.app._closing_left_s = window.POLL_MS / 1000 / 2
        self.poll_now()
        runner.kill.assert_called_once()

    def test_a_failing_button_is_shown_in_a_box(self):
        button = ttk.Button(self.root, command=lambda: 1 / 0)
        with mock.patch.object(window.messagebox, "showerror") as error, mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            button.invoke()
        self.assertIn("ZeroDivisionError", error.call_args.args[1])
        self.assertIn("Traceback", err.getvalue())


if __name__ == "__main__":
    unittest.main()
