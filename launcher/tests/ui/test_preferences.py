"""Edit > Preferences (ui/preferences/preferences_window.py): changing the window's colors, saving them, reopening."""
import json
import unittest
from unittest import mock

from mrrsim.ui.common import colors
from mrrsim.ui.preferences import appearance
from mrrsim.ui.preferences import preferences_window as prefs_module

from .window_fixture import GUI, NEEDS_GUI, WindowTest


@unittest.skipUnless(GUI, NEEDS_GUI)
class Preferences(WindowTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(appearance.apply, {})  # the next test starts from colors.py's own colors
        self.app.open_preferences()
        self.prefs = self.app._preferences
        self.file = self.workdir / "colors.json"

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8"))["colors"]

    def test_there_is_a_row_for_every_color_filled_with_the_colors_in_use(self):
        self.assertEqual(list(self.prefs.vars), appearance.NAMES)
        self.assertEqual({n: v.get() for n, v in self.prefs.vars.items()}, appearance.DEFAULTS)
        self.assertEqual(self.prefs.swatches["ERROR"].cget("background"), colors.ERROR)

    def test_opening_it_twice_gives_one_window(self):
        self.app.open_preferences()
        self.assertIs(self.app._preferences, self.prefs)

    # the theme list ----------------------------------------------------------------------------------
    def shown(self):
        return {n: v.get() for n, v in self.prefs.vars.items()}

    def pick(self, choice):
        self.prefs.theme_var.set(choice)
        self.prefs._theme_chosen()

    def label_texts(self, widget):
        texts = [widget.cget("text")] if widget.winfo_class() in ("TLabel", "Label") else []
        return texts + [t for child in widget.winfo_children() for t in self.label_texts(child)]

    def test_the_theme_list_sits_between_appearance_and_the_first_group(self):
        body = self.prefs.theme_combo.master.master
        cells = {(int(w.grid_info()["row"]), int(w.grid_info()["column"])): w for w in body.grid_slaves()}
        self.assertEqual(cells[0, 0].cget("text"), "Appearance")
        self.assertIs(cells[1, 0], self.prefs.theme_combo.master)
        self.assertEqual(self.label_texts(cells[2, 0])[0], "Text")  # the first group comes next
        self.assertFalse([t for t in self.label_texts(self.prefs) if t.startswith("The colors of this window")])

    def test_the_list_is_light_dark_then_create_theme_and_shows_the_theme_in_use(self):
        self.assertEqual(list(self.prefs.theme_combo.cget("values")), ["Light", "Dark", prefs_module.CREATE_THEME])
        self.assertEqual(self.prefs.theme_var.get(), "Light")

    def test_choosing_a_theme_fills_every_row_and_editing_one_makes_it_custom(self):
        self.pick("Dark")
        self.assertEqual(self.shown(), colors.DARK_THEME)
        self.assertEqual(self.prefs.swatches["WINDOW"].cget("background"), colors.DARK_THEME["WINDOW"])
        self.prefs.vars["ERROR"].set("#000001")
        self.assertEqual(self.prefs.theme_var.get(), prefs_module.CUSTOM)
        self.pick("Light")
        self.assertEqual(self.shown(), appearance.DEFAULTS)

    def test_saving_dark_writes_its_colors(self):
        self.pick("Dark")
        with mock.patch.object(self.app, "reopen_window", return_value=True):
            self.prefs.save()
        self.assertEqual(appearance.saved_colors(), colors.DARK_THEME)

    def test_create_theme_keeps_the_colors_shown_under_a_name_and_lists_it(self):
        self.pick("Dark")
        self.prefs.vars["TAB_MARK"].set("#ff8800")
        with mock.patch.object(prefs_module.simpledialog, "askstring", return_value="  Night  "):
            self.pick(prefs_module.CREATE_THEME)
        self.assertEqual(appearance.themes()["Night"], dict(colors.DARK_THEME, TAB_MARK="#ff8800"))
        self.assertEqual(list(self.prefs.theme_combo.cget("values")), ["Light", "Dark", "Night", prefs_module.CREATE_THEME])
        self.assertEqual(self.prefs.theme_var.get(), "Night")
        self.pick("Light")
        self.pick("Night")
        self.assertEqual(self.shown()["TAB_MARK"], "#ff8800")
        self.assertFalse(self.file.exists())  # a theme is not the colors in use until Save

    def test_create_theme_refuses_taken_names_and_asks_before_replacing_one(self):
        for name in ("Light", "Dark", prefs_module.CREATE_THEME, prefs_module.CUSTOM):
            with mock.patch.object(prefs_module.simpledialog, "askstring", return_value=name), \
                    mock.patch.object(prefs_module.messagebox, "showerror") as error:
                self.pick(prefs_module.CREATE_THEME)
            self.assertIn("taken", error.call_args.args[1], name)
        self.assertEqual(list(appearance.themes()), ["Light", "Dark"])
        self.assertEqual(self.prefs.theme_var.get(), "Light")  # back to the theme shown
        appearance.save_theme("Mine", appearance.DEFAULTS)
        self.prefs.themes = appearance.themes()
        self.prefs.vars["ERROR"].set("#000001")
        with mock.patch.object(prefs_module.simpledialog, "askstring", return_value="Mine"), \
                mock.patch.object(prefs_module.messagebox, "askyesno", return_value=False) as ask:
            self.pick(prefs_module.CREATE_THEME)
        ask.assert_called_once()
        self.assertEqual(appearance.themes()["Mine"]["ERROR"], appearance.DEFAULTS["ERROR"])  # kept as it was
        self.assertEqual(self.prefs.theme_var.get(), prefs_module.CUSTOM)

    def test_create_theme_does_nothing_when_canceled_and_refuses_bad_colors(self):
        with mock.patch.object(prefs_module.simpledialog, "askstring", return_value=None):
            self.pick(prefs_module.CREATE_THEME)
        self.assertEqual((list(appearance.themes()), self.prefs.theme_var.get()), (["Light", "Dark"], "Light"))
        self.prefs.vars["OK"].set("green")
        with mock.patch.object(prefs_module.simpledialog, "askstring") as ask, \
                mock.patch.object(prefs_module.messagebox, "showerror") as error:
            self.pick(prefs_module.CREATE_THEME)
        ask.assert_not_called()
        self.assertIn("Checks that passed", error.call_args.args[1])

    def test_a_typed_color_shows_in_its_swatch_and_a_bad_one_is_marked_and_refused(self):
        self.prefs.vars["SCRIPT"].set("#123456")
        self.assertEqual(self.prefs.swatches["SCRIPT"].cget("background"), "#123456")
        self.prefs.vars["OK"].set("green")
        self.assertEqual(str(self.prefs.labels["OK"].cget("foreground")), colors.ERROR)
        with mock.patch.object(prefs_module.messagebox, "showerror") as error, \
                mock.patch.object(self.app, "reopen_window") as reopen:
            self.prefs.save()
        self.assertIn("Checks that passed", error.call_args.args[1])
        reopen.assert_not_called()
        self.assertFalse(self.file.exists())
        self.assertTrue(self.prefs.winfo_exists())  # still open, to fix it

    def test_choose_uses_the_color_picker(self):
        with mock.patch.object(prefs_module.colorchooser, "askcolor", return_value=((255, 0, 0), "#FF0000")) as ask:
            self.prefs.choose("TAB_MARK")
        self.assertEqual(ask.call_args.kwargs["initialcolor"], appearance.DEFAULTS["TAB_MARK"])
        self.assertEqual(self.prefs.vars["TAB_MARK"].get(), "#ff0000")
        with mock.patch.object(prefs_module.colorchooser, "askcolor", return_value=(None, None)):
            self.prefs.choose("TAB_MARK")  # canceled
        self.assertEqual(self.prefs.vars["TAB_MARK"].get(), "#ff0000")

    def test_default_and_reset_all(self):
        self.prefs.vars["ERROR"].set("#000001")
        self.prefs.vars["OK"].set("#000002")
        self.prefs.reset("ERROR")
        self.assertEqual(self.prefs.vars["ERROR"].get(), appearance.DEFAULTS["ERROR"])
        self.prefs.reset_all()
        self.assertEqual({n: v.get() for n, v in self.prefs.vars.items()}, appearance.DEFAULTS)

    def test_cancel_and_an_unchanged_save_write_nothing(self):
        with mock.patch.object(self.app, "reopen_window") as reopen:
            self.prefs.save()
        reopen.assert_not_called()
        self.assertFalse(self.prefs.winfo_exists())
        self.app.open_preferences()
        self.app._preferences.vars["ERROR"].set("#000001")
        self.app._preferences.destroy()  # Cancel
        self.assertFalse(self.file.exists())

    def test_save_writes_the_colors_and_reopens_the_window(self):
        self.prefs.vars["STATUS_BAR"].set("#202020")
        with mock.patch.object(self.app.vehicles_tab, "confirm_discard", return_value=True):
            self.prefs.save()
        self.assertEqual(self.saved(), {"STATUS_BAR": "#202020"})
        self.assertTrue(self.app.reopen)
        self.assertFalse(self.app._alive)  # closed, for main() to open a new one
        self.assertTrue((self.workdir / "layout.json").is_file())  # with the layout kept

    def test_during_a_run_the_colors_are_saved_for_the_next_start(self):
        self.app.runner = mock.Mock(running=True)
        self.prefs.vars["ERROR"].set("#ff0000")
        with mock.patch.object(prefs_module.messagebox, "showinfo") as info:
            self.prefs.save()
        self.assertEqual(self.saved(), {"ERROR": "#ff0000"})
        self.assertFalse(self.app.reopen)
        self.assertTrue(self.app._alive)
        self.assertIn("cannot reopen during a run", info.call_args.args[1])
        self.app.runner = mock.Mock(running=False)

    def test_unsaved_design_changes_that_are_kept_stop_the_reopen(self):
        self.prefs.vars["ERROR"].set("#ff0000")
        with mock.patch.object(self.app.vehicles_tab, "confirm_discard", return_value=False), \
                mock.patch.object(prefs_module.messagebox, "showinfo") as info:
            self.prefs.save()
        self.assertFalse(self.app.reopen)
        self.assertTrue(self.app._alive)
        self.assertIn("next time this window opens", info.call_args.args[1])
        self.assertEqual(self.saved(), {"ERROR": "#ff0000"})


if __name__ == "__main__":
    unittest.main()
