"""Drawing the widgets in the palette's colors, for a theme whose Window colors are not Light's (Dark, or a theme of
one's own; see ui/preferences/appearance.native). With Light's, nothing here is used and the widgets keep the Windows
look, which cannot take other colors. ttk's 'clam' style can, so it is used instead (THEME).

The window switches to THEME first (sizes and fonts set afterwards are set for it), then calls `paint`; plain tk widgets
take their colors from the option database, so `paint` must run before they are made.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ..simulator import embed
from . import colors

THEME = "clam"  # the ttk style that takes any color


def mix(color: str, other: str, share: float) -> str:
    """`color` moved `share` (0 to 1) of the way to `other`: a shade for hovering and pressing."""
    a = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * share):02x}" for x, y in zip(a, b))


def paint(root: tk.Tk, style: ttk.Style) -> None:
    """Every ttk style and the plain tk widgets made from now on in the palette's colors."""
    window, text, field, border = colors.WINDOW, colors.TEXT, colors.SURFACE, colors.BORDER
    button, selection, on_selection, disabled = colors.BUTTON, colors.SELECTION, colors.SELECTION_TEXT, colors.PLACEHOLDER
    hover, pressed = mix(button, text, 0.12), mix(button, text, 0.25)
    style.configure(".", background=window, foreground=text, fieldbackground=field, bordercolor=border,
                    lightcolor=window, darkcolor=window, troughcolor=window, focuscolor=selection,
                    selectbackground=selection, selectforeground=on_selection, insertcolor=text, arrowcolor=text)
    style.map(".", foreground=[("disabled", disabled)], background=[("disabled", window)])
    style.configure("TButton", background=button, lightcolor=button, darkcolor=button, bordercolor=border)
    style.map("TButton", background=[("disabled", window), ("pressed", pressed), ("active", hover)],
              lightcolor=[("pressed", pressed), ("active", hover)], darkcolor=[("pressed", pressed), ("active", hover)])
    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(name, fieldbackground=field, foreground=text, background=button, lightcolor=field,
                        darkcolor=field, insertcolor=text)
        style.map(name, fieldbackground=[("readonly", field), ("disabled", window)], foreground=[("disabled", disabled)],
                  background=[("active", hover), ("pressed", pressed)], selectbackground=[("focus", selection)],
                  selectforeground=[("focus", on_selection)])
    # clam keeps a spinbox's field at its own height, which leaves a bar of the widget under it when it is made taller
    style.layout("TSpinbox", [("Spinbox.field", {"sticky": "nswe", "children": style.layout("TSpinbox")[0][1]["children"]})])
    style.configure("Treeview", background=field, fieldbackground=field, foreground=text, bordercolor=border)
    style.map("Treeview", background=[("selected", selection)], foreground=[("selected", on_selection)])
    style.configure("Treeview.Heading", background=button, foreground=text)
    style.configure("TNotebook", background=window, bordercolor=border, lightcolor=window, darkcolor=window)
    style.configure("TNotebook.Tab", background=button, foreground=text, bordercolor=border, lightcolor=button)
    style.map("TNotebook.Tab", background=[("selected", field), ("active", hover)], lightcolor=[("selected", field)])
    style.configure("TScrollbar", background=button, troughcolor=window, arrowcolor=text, bordercolor=border,
                    lightcolor=button, darkcolor=button)
    style.map("TScrollbar", background=[("pressed", pressed), ("active", hover)])
    style.configure("TCheckbutton", indicatorbackground=field, indicatorforeground=text)
    style.map("TCheckbutton", background=[("active", window)], indicatorbackground=[("pressed", hover)])
    style.configure("TLabelframe", background=window, bordercolor=border, lightcolor=window, darkcolor=window)
    style.configure("TLabelframe.Label", background=window, foreground=text)
    style.configure("Sash", background=window, bordercolor=window, lightcolor=window, darkcolor=window)
    style.configure("TSeparator", background=border)
    # a combobox's list opens with no frame line around it: neither the style's nor the one Windows 11 adds
    style.configure("ComboboxPopdownFrame", borderwidth=0, relief="flat", background=field)
    root.bind_class("ComboboxPopdown", "<Map>",
                    lambda e: embed.no_border(int(root.tk.call("wm", "frame", str(e.widget)), 16)), add="+")
    # the plain tk widgets: labels, frames, the Console and the other text boxes, a combobox's list. (The background of
    # a Text or Listbox is given by its name, "background": its class, "Background", is also selectForeground's.)
    root.configure(background=window)
    for pattern, value in (("*Background", window), ("*Foreground", text), ("*highlightBackground", window),
                           ("*activeBackground", hover), ("*activeForeground", text), ("*disabledForeground", disabled),
                           ("*insertBackground", text), ("*selectBackground", selection),
                           ("*selectForeground", on_selection), ("*Text.background", field), ("*Listbox.background", field),
                           ("*TCombobox*Listbox.background", field), ("*TCombobox*Listbox.foreground", text)):
        root.option_add(pattern, value)
