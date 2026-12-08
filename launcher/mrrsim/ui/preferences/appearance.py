"""The window's colors as preferences: which colors of ui/common/colors.py can be changed, the themes, and the files
that keep them.

Every module of the window reads its colors from colors.py when it builds a widget, so `apply` sets them before the
window is built. The colors in use are kept in Documents\\MRRSimulator\\colors.json (MRRSIM_COLORS_FILE changes it);
without the file, or for a color it does not name, the color is colors.py's own (the Light theme). The themes are
Light, Dark (colors.DARK_THEME) and the ones made with "Create theme...", kept in themes.json (MRRSIM_THEMES_FILE).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from ...core import paths
from ..common import colors

FORMAT = 1  # the version written in the files; another version is not read
HEX = re.compile(r"#[0-9a-fA-F]{6}")
LIGHT, DARK = "Light", "Dark"
# the colors that can be changed, as the Preferences window groups them: (group, [(name in colors.py, what it colors)])
SECTIONS = [
    ("Text", [
        ("TEXT", "Text in fields, lists, the Console and the value boxes"),
        ("MUTED", "Hints, notes and other secondary text"),
        ("PLACEHOLDER", "The hint inside an empty field, and disabled text"),
        ("SCRIPT", "Lines the script printed"),
        ("ERROR", "Errors, the Kill Unreal button, a setting with an error"),
        ("WARNING", "Warnings"),
        ("OK", "Checks that passed"),
    ]),
    ("Window", [
        ("WINDOW", "Behind the panels and the toolbar"),
        ("SURFACE", "Fields, lists, the Console and the value boxes"),
        ("BORDER", "The thin frame around fields and boxes"),
        ("BUTTON", "Buttons and scrollbars"),
        ("SELECTION", "The selected row of a list, and selected text"),
        ("SELECTION_TEXT", "Text on the selection"),
    ]),
    ("Bars and tabs", [
        ("STATUS_BAR", "The status bar along the bottom of the window"),
        ("TAB_STRIP", "The strip of tabs above each area, and its other tabs"),
        ("TAB_MARK", "The line along the top of an area's active tab"),
        ("DROP_INDICATOR", "Where a dragged tab will land"),
        ("DRAG_GHOST", "The label that follows a dragged vehicle part"),
    ]),
    ("Simulator panel", [
        ("SIM_BACKGROUND", "Behind the simulator shown inside the window"),
        ("SIM_NOTE", "The note shown there before the simulator appears"),
    ]),
    ("Vehicle parts", [
        ("PART_FRAME", "Links and the joints between them"),
        ("PART_ROTOR", "Rotors"),
        ("PART_CAMERA", "Cameras"),
        ("PART_RANGING", "LiDAR, radar and distance sensors"),
        ("PART_NAVIGATION", "IMU, GPS, barometer, magnetometer, airspeed"),
        ("PART_POWER", "The battery"),
        ("PART_MOVING", "Wheels, control surfaces, tilts, gimbals"),
    ]),
]
NAMES = [name for _group, rows in SECTIONS for name, _label in rows]
DEFAULTS = {name: getattr(colors, name) for name in NAMES}  # colors.py's own (Light): only `apply` ever changes those
WINDOW_COLORS = [name for name, _label in dict(SECTIONS)["Window"]]  # all at Light's: the widgets keep the Windows look


def is_color(text: str) -> bool:
    """Is `text` a color written as #rrggbb?"""
    return bool(HEX.fullmatch(text.strip()))


def is_dark(color: str) -> bool:
    """Is this #rrggbb color closer to black than to white (by how bright it looks)?"""
    r, g, b = (int(color.strip()[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b < 128


def colors_file() -> Path:
    override = os.environ.get("MRRSIM_COLORS_FILE")
    return Path(override) if override else paths.work_dir() / "colors.json"


def themes_file() -> Path:
    override = os.environ.get("MRRSIM_THEMES_FILE")
    return Path(override) if override else paths.work_dir() / "themes.json"


def _read(path: Path, key: str) -> dict:
    """The `key` part of one of the files; nothing when the file is missing, damaged or of another version."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    part = data.get(key) if isinstance(data, dict) and data.get("version") == FORMAT else None
    return part if isinstance(part, dict) else {}


def _write(path: Path, key: str, value: dict) -> None:
    """Write one of the files in one step (a half-written file never replaces a good one). Raises OSError."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"version": FORMAT, key: value}, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _valid(saved: object) -> dict[str, str]:
    """The colors of a saved set that are colors of the window, written as #rrggbb (the others are left out)."""
    if not isinstance(saved, dict):
        return {}
    return {name: value.strip().lower() for name, value in saved.items()
            if name in DEFAULTS and isinstance(value, str) and is_color(value)}


# ------------------------------------------------------------------------------------------------ the colors in use
def load() -> dict[str, str]:
    """The saved changes, {name: "#rrggbb"}: the colors the next window shows where they differ from colors.py's."""
    return _valid(_read(colors_file(), "colors"))


def saved_colors() -> dict[str, str]:
    """Every color as the next window will show it: the saved ones, and colors.py's for the rest."""
    return {**DEFAULTS, **load()}


def save(values: dict[str, str]) -> None:
    """Keep these as the colors in use. Only those that differ from colors.py's are written, so a later change to
    colors.py still reaches the others. Raises OSError when the file cannot be written."""
    _write(colors_file(), "colors", {name: value for name, value in _valid(values).items()
                                     if value != DEFAULTS[name].lower()})


def apply(changes: dict[str, str]) -> None:
    """Set every color of colors.py: the changed ones to their saved value, the others back to colors.py's own."""
    for name in NAMES:
        setattr(colors, name, changes.get(name, DEFAULTS[name]))


def native() -> bool:
    """Are the Window colors in use Light's? Then the widgets keep the Windows look; otherwise they are drawn in the
    colors of the palette (see ui/common/theme.py)."""
    return all(getattr(colors, name).lower() == DEFAULTS[name].lower() for name in WINDOW_COLORS)


# ------------------------------------------------------------------------------------------------------ themes
def themes() -> dict[str, dict[str, str]]:
    """Every theme by name, each with every color: Light, Dark, then the ones made with "Create theme..." (a color a
    saved theme does not name is Light's)."""
    found = {LIGHT: {n: v.lower() for n, v in DEFAULTS.items()}, DARK: {**DEFAULTS, **_valid(colors.DARK_THEME)}}
    for name, saved in _read(themes_file(), "themes").items():
        if isinstance(name, str) and name.strip() and name not in (LIGHT, DARK) and isinstance(saved, dict):
            found[name] = {**found[LIGHT], **_valid(saved)}
    return found


def save_theme(name: str, values: dict[str, str]) -> None:
    """Keep these colors as the theme `name` (replacing a theme of that name). Light and Dark cannot be replaced.
    Raises ValueError for those names, OSError when the file cannot be written."""
    if name in (LIGHT, DARK):
        raise ValueError(f"{name} is one of MRRSimulator's themes: choose another name.")
    kept = {n: t for n, t in _read(themes_file(), "themes").items() if isinstance(n, str)}
    kept[name] = _valid(values)
    _write(themes_file(), "themes", kept)


def theme_of(values: dict[str, str], known: dict[str, dict[str, str]]) -> str | None:
    """The name of the first theme of `known` with exactly these colors; None when there is none."""
    wanted = {name: values.get(name, "").strip().lower() for name in NAMES}
    return next((name for name, theme in known.items() if theme == wanted), None)
