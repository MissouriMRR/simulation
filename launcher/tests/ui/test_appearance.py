"""ui/preferences/appearance.py and ui/common/theme.py: which colors can be changed, the themes, the files that keep
them, and applying them (no window)."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mrrsim.ui.common import colors, theme
from mrrsim.ui.preferences import appearance


class Appearance(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.file = Path(self._tmp.name) / "sub" / "colors.json"
        self.themes_file = Path(self._tmp.name) / "sub" / "themes.json"
        patch = mock.patch.dict(os.environ, {"MRRSIM_COLORS_FILE": str(self.file), "MRRSIM_THEMES_FILE": str(self.themes_file)})
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(appearance.apply, {})  # the next test starts from colors.py's own colors

    def write(self, data, path=None):
        path = path or self.file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def test_every_color_of_colors_py_can_be_changed_except_the_see_through_key(self):
        palette = [n for n in vars(colors) if n.isupper() and n not in ("OVERLAY_KEY", "DARK_THEME")]
        self.assertEqual(sorted(appearance.NAMES), sorted(palette))
        self.assertEqual(len(appearance.NAMES), len(set(appearance.NAMES)))  # each once
        self.assertEqual(appearance.DEFAULTS["ERROR"], "#c01c28")

    def test_no_file_gives_colors_py_own_colors(self):
        self.assertEqual(appearance.load(), {})
        self.assertEqual(appearance.saved_colors(), appearance.DEFAULTS)

    def test_saved_colors_are_applied_and_the_others_stay(self):
        self.write({"version": 1, "colors": {"ERROR": "#FF0000", "STATUS_BAR": "#202020"}})
        appearance.apply(appearance.load())
        self.assertEqual((colors.ERROR, colors.STATUS_BAR), ("#ff0000", "#202020"))
        self.assertEqual(colors.MUTED, appearance.DEFAULTS["MUTED"])

    def test_values_that_are_not_colors_and_unknown_names_are_left_out(self):
        self.write({"version": 1, "colors": {"ERROR": "red", "OK": "#12345", "SCRIPT": 7, "OVERLAY_KEY": "#000000",
                                             "RETIRED": "#000000", "WARNING": " #aabbcc "}})
        self.assertEqual(appearance.load(), {"WARNING": "#aabbcc"})

    def test_damaged_or_other_version_files_give_the_defaults(self):
        for data in ("{damaged", "ÿþ", {"version": 2, "colors": {"ERROR": "#ff0000"}}, [], {"version": 1}):
            self.write(data)
            self.assertEqual(appearance.load(), {}, data)

    def test_save_writes_only_what_differs_in_one_step(self):
        values = dict(appearance.DEFAULTS, ERROR="#FF0000", MUTED=appearance.DEFAULTS["MUTED"].upper())
        appearance.save(values)
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"version": 1, "colors": {"ERROR": "#ff0000"}})
        self.assertEqual(list(self.file.parent.iterdir()), [self.file])  # no temp file left behind
        self.assertEqual(appearance.saved_colors()["ERROR"], "#ff0000")

    def test_applying_nothing_puts_every_default_back(self):
        appearance.apply({name: "#010203" for name in appearance.NAMES})
        self.assertEqual(colors.TAB_MARK, "#010203")
        appearance.apply({})
        self.assertEqual({n: getattr(colors, n) for n in appearance.NAMES}, appearance.DEFAULTS)

    def test_is_color_and_is_dark(self):
        for text in ("#1a5fb4", "#ABCDEF", " #abcdef "):
            self.assertTrue(appearance.is_color(text), text)
        for text in ("1a5fb4", "#abc", "#abcdeg", "blue", ""):
            self.assertFalse(appearance.is_color(text), text)
        self.assertTrue(appearance.is_dark(colors.DARK_THEME["WINDOW"]))
        self.assertFalse(appearance.is_dark(appearance.DEFAULTS["WINDOW"]))

    # themes ------------------------------------------------------------------------------------------
    def test_light_and_dark_come_first_and_each_has_every_color(self):
        themes = appearance.themes()
        self.assertEqual(list(themes), [appearance.LIGHT, appearance.DARK])
        self.assertEqual(themes[appearance.LIGHT], appearance.DEFAULTS)
        self.assertEqual(themes[appearance.DARK], colors.DARK_THEME)
        self.assertTrue(appearance.is_dark(themes[appearance.DARK]["SURFACE"]))
        self.assertFalse(appearance.is_dark(themes[appearance.DARK]["TEXT"]))  # light text on the dark fields

    def test_a_created_theme_is_kept_and_listed_after_the_others(self):
        appearance.save_theme("Night", dict(colors.DARK_THEME, TAB_MARK="#FF8800"))
        appearance.save_theme("Paper", appearance.DEFAULTS)
        themes = appearance.themes()
        self.assertEqual(list(themes), [appearance.LIGHT, appearance.DARK, "Night", "Paper"])
        self.assertEqual(themes["Night"]["TAB_MARK"], "#ff8800")
        appearance.save_theme("Night", colors.DARK_THEME)  # replaced
        self.assertEqual(appearance.themes()["Night"], colors.DARK_THEME)

    def test_light_and_dark_cannot_be_replaced(self):
        for name in (appearance.LIGHT, appearance.DARK):
            with self.assertRaises(ValueError):
                appearance.save_theme(name, appearance.DEFAULTS)
        self.assertFalse(self.themes_file.exists())

    def test_a_saved_theme_missing_colors_gets_lights_and_bad_entries_are_left_out(self):
        self.write({"version": 1, "themes": {"Old": {"ERROR": "#ff0000", "RETIRED": "#000000"}, "Dark": {"ERROR": "#000000"},
                                             "": {}, "Broken": "not a theme"}}, self.themes_file)
        themes = appearance.themes()
        self.assertEqual(list(themes), [appearance.LIGHT, appearance.DARK, "Old"])
        self.assertEqual(themes["Old"], dict(appearance.DEFAULTS, ERROR="#ff0000"))
        self.assertEqual(themes[appearance.DARK], colors.DARK_THEME)  # the file cannot change Dark
        self.write("{damaged", self.themes_file)
        self.assertEqual(list(appearance.themes()), [appearance.LIGHT, appearance.DARK])

    def test_theme_of_names_the_theme_with_these_colors(self):
        themes = appearance.themes()
        self.assertEqual(appearance.theme_of(dict(colors.DARK_THEME, ERROR="#FF7B72"), themes), appearance.DARK)
        self.assertIsNone(appearance.theme_of(dict(appearance.DEFAULTS, ERROR="#000001"), themes))

    def test_the_widgets_keep_the_windows_look_until_a_window_color_changes(self):
        self.assertTrue(appearance.native())
        appearance.apply({"ERROR": "#ff0000", "TEXT": "#000000"})  # not Window colors
        self.assertTrue(appearance.native())
        appearance.apply(colors.DARK_THEME)
        self.assertFalse(appearance.native())
        appearance.apply({"BUTTON": "#d0d0d0"})
        self.assertFalse(appearance.native())

    def test_mix_moves_a_color_toward_another(self):
        self.assertEqual(theme.mix("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(theme.mix("#102030", "#102030", 0.7), "#102030")
        self.assertEqual(theme.mix("#3c3c3c", "#e3e3e3", 0.0), "#3c3c3c")


if __name__ == "__main__":
    unittest.main()
