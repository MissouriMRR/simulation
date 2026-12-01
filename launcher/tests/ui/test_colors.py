"""ui/common/colors.py is the one place the window's colors are written: no other file of the window has a color of
its own, and every color it names is used."""
import re
import unittest

from mrrsim.core import paths
from mrrsim.ui.common import colors

UI = paths.repo_root() / "launcher" / "mrrsim" / "ui"
PALETTE = UI / "common" / "colors.py"
# a color written as text: "#rgb" / "#rrggbb", or a color name given to an option that takes a color
HEX = re.compile(r"""["']#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?["']""")
NAMED = re.compile(r"""\b(?:fg|bg|foreground|background|highlightbackground|highlightcolor|insertbackground|selectbackground|"""
                   r"""selectforeground|disabledforeground|activebackground|activeforeground|troughcolor|fill|outline)"""
                   r"""\s*=\s*["'](?!["'])(?!nsew|both|x|y|none)[A-Za-z]""")


def ui_files():
    return [p for p in sorted(UI.rglob("*.py")) if p != PALETTE]


def palette():
    """The colors of colors.py by name (DARK_THEME is the Dark theme's table of them, not a color)."""
    return {n: v for n, v in vars(colors).items() if n.isupper() and n != "DARK_THEME"}


class Palette(unittest.TestCase):
    def test_no_window_file_writes_a_color_of_its_own(self):
        found = []
        for path in ui_files():
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if HEX.search(line) or NAMED.search(line):
                    found.append(f"{path.relative_to(UI)}:{number}: {line.strip()}")
        self.assertEqual(found, [], "use a color of ui/common/colors.py instead")

    def test_every_color_of_the_palette_is_used(self):
        text = "\n".join(p.read_text(encoding="utf-8") for p in ui_files())
        unused = [n for n in palette() if f"colors.{n}" not in text]
        self.assertEqual(unused, [], "colors nothing uses")

    def test_every_color_is_a_hex_color(self):
        for name, value in palette().items():
            self.assertRegex(value, r"^#[0-9a-f]{6}$", name)

    def test_the_dark_theme_has_every_color_but_the_see_through_key(self):
        self.assertEqual(sorted(colors.DARK_THEME), sorted(n for n in palette() if n != "OVERLAY_KEY"))
        for name, value in colors.DARK_THEME.items():
            self.assertRegex(value, r"^#[0-9a-f]{6}$", name)


if __name__ == "__main__":
    unittest.main()
