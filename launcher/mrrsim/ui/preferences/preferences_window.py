"""Edit > Preferences: the window that changes the colors of the main window (Appearance).

The theme list fills every color at once: Light, Dark, the themes made here, and last "Create theme...", which keeps the
colors shown as a new theme. Each color also has a row: what it colors, a swatch, its #rrggbb value, Choose... (the
system color picker) and Default. Save writes the colors file (appearance.py) and reopens the main window, so every
widget is made again in the new colors; the panels, their sizes and the window's place are kept. During a run the
window cannot reopen, so the colors apply the next time it opens.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser, messagebox, simpledialog, ttk

from ..common import colors
from . import appearance

CREATE_THEME = "Create theme..."  # the last choice of the theme list
CUSTOM = "Custom"                 # what the theme list shows when the colors are no theme's


class PreferencesWindow(tk.Toplevel):
    """`vars` holds each color's value as typed, by its name in colors.py; `themes` every theme by name."""

    def __init__(self, app) -> None:
        super().__init__(app.root)
        self.app = app
        px = app.px
        self.title("Preferences")
        self.transient(app.root)
        self.resizable(False, False)
        self.vars: dict[str, tk.StringVar] = {}
        self.labels: dict[str, ttk.Label] = {}
        self.swatches: dict[str, tk.Label] = {}
        body = ttk.Frame(self, padding=px(16))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Appearance", font=app.font_title).grid(row=0, column=0, columnspan=2, sticky="w")
        chooser = ttk.Frame(body)
        chooser.grid(row=1, column=0, columnspan=2, sticky="w", pady=(px(10), px(14)))
        ttk.Label(chooser, text="Theme").pack(side="left")
        self.themes = appearance.themes()
        self.theme_var = tk.StringVar(self)
        self.theme_combo = ttk.Combobox(chooser, textvariable=self.theme_var, state="readonly", width=28)
        self.theme_combo.pack(side="left", padx=(px(10), 0), ipady=px(2))
        self.theme_combo.bind("<<ComboboxSelected>>", lambda _e: self._theme_chosen())
        self._list_themes()
        half = len(appearance.SECTIONS) // 2  # two columns of groups, so the window fits a short screen
        for column, groups in enumerate((appearance.SECTIONS[:half], appearance.SECTIONS[half:])):
            frame = ttk.Frame(body)
            frame.grid(row=2, column=column, sticky="n", padx=(0, px(24)) if column == 0 else 0)
            row = 0
            for group, rows in groups:
                ttk.Label(frame, text=group, font=app.font_bold).grid(
                    row=row, column=0, columnspan=5, sticky="w", pady=(px(12) if row else 0, px(4)))
                row += 1
                for name, label in rows:
                    self._row(frame, row, name, label)
                    row += 1
        buttons = ttk.Frame(body)
        buttons.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(px(16), 0))
        ttk.Button(buttons, text="Reset all to defaults", command=self.reset_all).pack(side="left")
        ttk.Button(buttons, text="Save", command=self.save, style="Accent.TButton").pack(side="right")
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right", padx=(0, px(8)))
        for name, value in appearance.saved_colors().items():
            self.vars[name].set(value)
        self.bind("<Escape>", lambda _e: self.destroy())
        try:
            self.grab_set()  # the main window waits until this one closes
        except tk.TclError:
            pass  # (the main window is hidden) it works without the grab
        app.dark_title_bar(self)  # last: it must come after the window's other settings

    def _row(self, parent: tk.Misc, row: int, name: str, label: str) -> None:
        px = self.app.px
        var = self.vars[name] = tk.StringVar(self)
        self.labels[name] = ttk.Label(parent, text=label)
        self.labels[name].grid(row=row, column=0, sticky="w", pady=px(2))
        self.swatches[name] = tk.Label(parent, width=3, relief="solid", borderwidth=1)
        self.swatches[name].grid(row=row, column=1, sticky="ns", padx=(px(10), px(6)), pady=px(2))
        ttk.Entry(parent, textvariable=var, width=9).grid(row=row, column=2, pady=px(2))
        ttk.Button(parent, text="Choose...", style="Small.TButton", command=lambda: self.choose(name)).grid(
            row=row, column=3, padx=(px(6), 0), pady=px(2))
        ttk.Button(parent, text="Default", style="Small.TButton", command=lambda: self.reset(name)).grid(
            row=row, column=4, padx=(px(4), 0), pady=px(2))
        var.trace_add("write", lambda *_a: self._show(name))

    def _show(self, name: str) -> None:
        """The swatch shows the color typed; a value that is not a color turns the row's label red."""
        value = self.vars[name].get().strip()
        valid = appearance.is_color(value)
        self.swatches[name].configure(background=value if valid else colors.SURFACE, text="" if valid else "?")
        self.labels[name].configure(foreground="" if valid else colors.ERROR)
        self._show_theme()

    # ------------------------------------------------------------------------------------------------ themes
    def _values(self) -> dict[str, str]:
        return {name: var.get().strip().lower() for name, var in self.vars.items()}

    def _bad_rows(self) -> list[str]:
        """What the rows whose value is not a color are for."""
        labels = dict(row for _group, rows in appearance.SECTIONS for row in rows)
        return [labels[n] for n, var in self.vars.items() if not appearance.is_color(var.get())]

    def _list_themes(self) -> None:
        self.theme_combo.configure(values=[*self.themes, CREATE_THEME])

    def _show_theme(self) -> None:
        """The theme list names the theme with the colors shown (Custom when they are no theme's)."""
        self.theme_var.set(appearance.theme_of(self._values(), self.themes) or CUSTOM)

    def _theme_chosen(self) -> None:
        name = self.theme_var.get()
        if name == CREATE_THEME:
            self.create_theme()
        else:
            self.use_theme(name)

    def use_theme(self, name: str) -> None:
        """Every row gets the theme's color (Save still applies them)."""
        for color, value in self.themes[name].items():
            self.vars[color].set(value)
        self.theme_var.set(name)  # its own name, even when an earlier theme has the same colors

    def create_theme(self) -> None:
        """Keep the colors shown as a theme, under a name asked for; it is listed after the others."""
        bad = self._bad_rows()
        if bad:
            messagebox.showerror("MRRSimulator", "Fix these colors first (written like #1a5fb4):\n\n" + "\n".join(bad),
                                 parent=self)
            self._show_theme()
            return
        name = (simpledialog.askstring("Create theme", "Name of the new theme (it keeps the colors shown now):",
                                       parent=self) or "").strip()
        if not name:
            self._show_theme()
            return
        if name in (appearance.LIGHT, appearance.DARK, CREATE_THEME, CUSTOM):
            messagebox.showerror("MRRSimulator", f"\"{name}\" is taken: choose another name.", parent=self)
            self._show_theme()
            return
        if name in self.themes and not messagebox.askyesno(
                "MRRSimulator", f"Replace the theme \"{name}\" with the colors shown now?", parent=self):
            self._show_theme()
            return
        try:
            appearance.save_theme(name, self._values())
        except OSError as exc:
            messagebox.showerror("MRRSimulator", f"Could not save the theme:\n{exc}", parent=self)
            self._show_theme()
            return
        self.themes = appearance.themes()
        self._list_themes()
        self.theme_var.set(name)

    def choose(self, name: str) -> None:
        """The system color picker, starting at the row's color."""
        current = self.vars[name].get().strip()
        _rgb, picked = colorchooser.askcolor(initialcolor=current if appearance.is_color(current) else None, parent=self,
                                             title="Choose a color")
        if picked:
            self.vars[name].set(picked.lower())

    def reset(self, name: str) -> None:
        self.vars[name].set(appearance.DEFAULTS[name])

    def reset_all(self) -> None:
        """Every color back to colors.py's own (Save still applies it)."""
        for name in self.vars:
            self.reset(name)

    def save(self) -> None:
        """Write the colors and reopen the main window in them; a value that is not a color is refused first."""
        bad = self._bad_rows()
        if bad:
            messagebox.showerror("MRRSimulator", "These are not colors written like #1a5fb4:\n\n" + "\n".join(bad),
                                 parent=self)
            return
        values = self._values()
        if values == appearance.saved_colors():
            self.destroy()  # nothing changed
            return
        try:
            appearance.save(values)
        except OSError as exc:
            messagebox.showerror("MRRSimulator", f"Could not save the colors:\n{exc}", parent=self)
            return
        self.destroy()
        if not self.app.reopen_window():
            why = "It cannot reopen during a run, so they" if self.app.runner.running else "They"
            messagebox.showinfo("MRRSimulator", f"The colors are saved. {why} apply the next time this window opens.")
