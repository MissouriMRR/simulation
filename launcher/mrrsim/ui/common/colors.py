"""Every color the window uses, named by what it is for. The tabs and widgets take their colors from here and nowhere
else (test_colors.py checks that no other file of the window writes a color of its own).

The values below are the Light theme; DARK_THEME at the end is the Dark one. Edit > Preferences changes them
(ui/preferences/appearance.py sets these names before the window is built)."""

# ---------------------------------------------------------------------------------------------------- text
TEXT = "#1a1a1a"            # text in fields, lists, the Console and the value boxes (all text, in a drawn theme)
MUTED = "#5e5c64"           # hints, notes and other secondary text
PLACEHOLDER = "#8a8a8a"     # the gray hint inside an empty field, and disabled text in a drawn theme
SCRIPT = "#1a5fb4"          # lines the script printed (blue)
ERROR = "#c01c28"           # errors, the Kill Unreal button, a setting with an error (red)
WARNING = "#b25000"         # warnings (amber)
OK = "#26a269"              # checks that passed (green)

# ------------------------------------------------------------------------------------------------- the window
# With these at their Light values the widgets keep the Windows look; any other value draws them in these colors
WINDOW = "#f0f0f0"          # behind the panels and the toolbar (Windows' own panel color)
SURFACE = "#ffffff"         # fields, lists, the Console and the value boxes (white)
BORDER = "#c4c4c4"          # the thin frame around fields, the output and the value boxes
BUTTON = "#e1e1e1"          # buttons, scrollbars and the arrows of lists
SELECTION = "#0078d7"       # the selected row of a list, and selected text (blue)
SELECTION_TEXT = "#ffffff"  # text on the selection

# ------------------------------------------------------------------------------------------------- surfaces
DRAG_GHOST = "#fff8c5"      # the label that follows the pointer while a part is dragged (pale yellow)
STATUS_BAR = "#e6e6e6"      # the status bar along the bottom of the window

# ------------------------------------------------------------------------------------------------ the dock
TAB_STRIP = "#e6e6e6"       # the strip of tabs above each area, and the tabs that are not active
TAB_MARK = "#3584e4"        # the line along the top of an area's active tab (blue)
DROP_INDICATOR = "#3584e4"  # where a dragged tab will land (shown see-through)

# --------------------------------------------------------------------------------------------- Simulator panel
SIM_BACKGROUND = "#202020"  # behind the simulator shown inside the window
SIM_NOTE = "#b0b0b0"        # the note shown there before the simulator appears

# ------------------------------------------------------------------------------- Vehicle window: kinds of parts
# The 3D model and the Parts tiles draw each kind of part in its own color
PART_FRAME = "#3d3846"      # links and the joints between them (dark gray)
PART_ROTOR = "#c64600"      # rotors (orange)
PART_CAMERA = "#c4207a"     # cameras (magenta)
PART_RANGING = "#7d3fbf"    # LiDAR, radar and distance sensors (purple)
PART_NAVIGATION = "#26803d" # IMU, GPS, barometer, magnetometer and airspeed (green)
PART_POWER = "#a87200"      # the battery (amber)
PART_MOVING = "#0b7a75"     # wheels, control surfaces, tilts, gimbals and Unreal vehicle inputs (teal)

# ---------------------------------------------------------------------------------------------- Dark theme
# The same names in the Dark theme of Edit > Preferences
DARK_THEME = {
    "TEXT": "#e3e3e3", "MUTED": "#a2a2aa", "PLACEHOLDER": "#7a7a80", "SCRIPT": "#78aeed", "ERROR": "#ff7b72",
    "WARNING": "#ffa348", "OK": "#57e389",
    "WINDOW": "#2b2b2b", "SURFACE": "#1e1e1e", "BORDER": "#474747", "BUTTON": "#3c3c3c", "SELECTION": "#2f65ca",
    "SELECTION_TEXT": "#ffffff",
    "DRAG_GHOST": "#4d4420", "STATUS_BAR": "#232323",
    "TAB_STRIP": "#252525", "TAB_MARK": "#3584e4", "DROP_INDICATOR": "#3584e4",
    "SIM_BACKGROUND": "#141414", "SIM_NOTE": "#9a9a9a",
    "PART_FRAME": "#c0bfbc", "PART_ROTOR": "#ff8c3a", "PART_CAMERA": "#ff7ec0", "PART_RANGING": "#c09cf5",
    "PART_NAVIGATION": "#6ce39a", "PART_POWER": "#f6d32d", "PART_MOVING": "#5bd8c8",
}
