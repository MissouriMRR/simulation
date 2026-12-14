"""The Scripts panel: the scripts that can be run (the ones picked from project folders, by group, then the examples)
and what to do with them.

Selecting a script shows it in Run settings; the toolbar runs the selected script whichever panel is showing.
"""
from __future__ import annotations

import dataclasses
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from ...userscripts import projects, scripts
from ..common import colors
from ..common.menubar import PopupMenu
from .script_picker import ScriptPicker

REFRESH = "\ue72c"  # Segoe MDL2 Assets' Refresh


class ScriptsPanel(ttk.Frame):
    """The buttons over the script list, which has a right-click menu. `infos` maps a tree item to a script that can be
    run; `groups` a group's heading to its group; `picks` a picked script's item (found or not) to its group and entry."""

    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent, padding=app.px(8))
        self.app, self.cfg = app, app.cfg
        self.list: list[projects.Group] = []
        self.infos: dict[str, scripts.ScriptInfo] = {}
        self.groups: dict[str, projects.Group] = {}
        self.picks: dict[str, tuple[projects.Group, projects.Picked]] = {}
        px = app.px
        self.columnconfigure(0, weight=1)
        self.rowconfigure(1, weight=1)
        self.button_row = ttk.Frame(self)
        self.button_row.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, px(8)))
        self.button_row.columnconfigure(1, weight=1)
        small = "Small.TButton"
        self.add_button = ttk.Button(self.button_row, text="Add Script", command=self.add_from_project, style=small)
        self.install_button = ttk.Button(self.button_row, text="Install", command=app.controller.install_package,
                                         style=small)
        side = self.install_button.winfo_reqheight()
        self.refresh_box = ttk.Frame(self.button_row, width=side, height=side)  # keeps the refresh button square
        self.refresh_box.pack_propagate(False)
        self.refresh_button = ttk.Button(self.refresh_box, text=REFRESH, command=self.refresh, style="Icon.TButton")
        self.refresh_button.pack(fill="both", expand=True)
        self.button_row.bind("<Configure>", lambda e: self.fit_buttons(e.width))
        self.fit_buttons(self.winfo_screenwidth())  # all of them, until the row has a width
        self.tree = ttk.Treeview(self, show="tree", selectmode="browse", height=6)
        self.tree.grid(row=1, column=0, sticky="nsew")
        self.scrollbar = ttk.Scrollbar(self, command=self.tree.yview)
        self.scrollbar.grid(row=1, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=self._scrolled)
        self.tree.tag_configure("group", font=app.font_bold)
        self.tree.tag_configure("hint", foreground=colors.MUTED)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.on_select())
        self.tree.bind("<Double-1>", lambda _e: app.controller.run())
        self.tree.bind("<F2>", lambda _e: self.rename())
        self.tree.bind("<Delete>", lambda _e: self.remove())
        self.tree.bind("<Button-3>", self._right_click)

    def fit_buttons(self, width: int) -> None:
        """Show the buttons that fit in `width`: the refresh button is the first to go, then Install, then Add Script."""
        gap = self.app.px(6)
        shown = [(self.add_button, 0, 0), (self.install_button, 2, (0, gap)), (self.refresh_box, 3, 0)]
        while shown and sum(w.winfo_reqwidth() for w, _c, _p in shown) + gap * (len(shown) - 1) > width:
            shown.pop()[0].grid_remove()
        for widget, column, padx in shown:
            widget.grid(row=0, column=column, sticky="w" if column == 0 else "e", padx=padx)

    def _scrolled(self, first: str, last: str) -> None:
        """The list moved or changed: the scroll bar follows it, and shows only while the list does not fit."""
        if float(first) <= 0 and float(last) >= 1:
            self.scrollbar.grid_remove()
        else:
            self.scrollbar.grid()
        self.scrollbar.set(first, last)

    def refresh(self, select: Path | None = None) -> None:
        """Re-read the list and the examples. `select` is a file (or a group's root folder) to pick afterwards; by
        default the current choice is kept."""
        current = self.selected()
        keep = select or (current.path if current else self.selected_project())
        self.tree.delete(*self.tree.get_children())
        self.infos.clear()
        self.groups.clear()
        self.picks.clear()
        self.list = projects.load()
        for group in self.list:
            self._add_group(group)
        node = self.tree.insert("", "end", text="Examples", open=True, tags=("group",))
        for info in scripts.discover(self.cfg.scripts.dir):
            item = self.tree.insert(node, "end", text="  " + info.name)  # a little air left of the name
            self.infos[item] = info
        target = (next((i for i, info in self.infos.items() if info.path == keep), None)
                  or next((i for i, g in self.groups.items() if keep and projects.same_folder(g.root, keep)), None)
                  or next(iter(self.infos), None))
        if target:
            self.tree.selection_set(target)
            self.tree.see(target)
        self.on_select()

    def _add_group(self, group: projects.Group) -> None:
        """The group's heading, with its scripts under the names given to them."""
        found = group.root.is_dir()
        node = self.tree.insert("", "end", text=group.name + ("" if found else " (folder not found)"), open=True,
                                tags=("group",) if found else ("group", "hint"))
        self.groups[node] = group
        needs_airsim = found and projects.scan(group.root).needs_airsim  # one file of the project importing it is enough
        for picked in group.scripts:
            path = group.root / picked.file
            if not path.is_file():
                item = self.tree.insert(node, "end", text=f"  {picked.name} (file not found)", tags=("hint",))
            else:
                item = self.tree.insert(node, "end", text="  " + picked.name)
                info = scripts.describe(path, scripts.PROJECT)
                self.infos[item] = dataclasses.replace(info, name=picked.name, project=group.root,
                                                       needs_airsim=info.needs_airsim or needs_airsim)
            self.picks[item] = (group, picked)

    def selected(self) -> scripts.ScriptInfo | None:
        """The selected script; None when nothing, a heading, a hint or a missing file is selected."""
        chosen = self.tree.selection()
        return self.infos.get(chosen[0]) if chosen else None

    def selected_group(self) -> projects.Group | None:
        """The group of the selected heading or script, if the selection belongs to one."""
        chosen = self.tree.selection()
        if not chosen:
            return None
        if chosen[0] in self.groups:
            return self.groups[chosen[0]]
        return self.picks[chosen[0]][0] if chosen[0] in self.picks else None

    def selected_project(self) -> Path | None:
        """The project folder of the selected script or heading, if the selection belongs to one."""
        group = self.selected_group()
        return group.root if group else None

    def on_select(self) -> None:
        """Show what is selected in Run settings."""
        self.app.run_settings.show(self.selected(), self.selected_group())

    def menu_for(self, item: str) -> tk.Menu | PopupMenu:
        """The right-click menu of a row of the list, or of the empty space when `item` is "". A group and its scripts
        can be renamed, edited and removed, an example cannot (its entries are grayed out), and a group whose folder is
        missing cannot be edited."""
        menu = PopupMenu(self, self.app.font, self.app.px) if self.app.painted else tk.Menu(self, tearoff=False)
        if not item:
            menu.add_command(label="Add Script", command=self.add_from_project)
            menu.add_command(label="Refresh", command=self.refresh)
            return menu
        group = self.groups.get(item) or (self.picks[item][0] if item in self.picks else None)
        listed = "normal" if group else "disabled"
        menu.add_command(label="Rename", command=self.rename, state=listed)
        menu.add_command(label="Edit", command=self.edit_group,
                         state="normal" if group and group.root.is_dir() else "disabled")
        menu.add_separator()
        menu.add_command(label="Remove", command=self.remove, state=listed)
        return menu

    def _right_click(self, event: tk.Event) -> None:
        """Select the row under the pointer, then open its menu there."""
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            self.tree.focus(item)
        self.menu_for(item).tk_popup(event.x_root, event.y_root)

    def _save(self, select: Path | None = None) -> None:
        """Remember the list, then show it."""
        try:
            projects.save(self.list)
        except OSError as exc:
            messagebox.showerror("MRRSimulator", f"Could not save the list of scripts:\n{exc}")
        self.refresh(select)

    # --------------------------------------------------------------------------------------- changing the list
    def add_from_project(self) -> None:
        """Ask for a project's root folder, then which of its files to list (its group's, if it has one already)."""
        folder = filedialog.askdirectory(parent=self.winfo_toplevel(), mustexist=True,
                                         title="Choose the root folder of your project", initialdir=str(Path.home()))
        if not folder:
            return
        root = Path(os.path.abspath(folder))
        group = next((g for g in self.list if projects.same_folder(g.root, root)), None)
        self._pick(group or projects.Group(root.name, root, []))

    def edit_group(self) -> None:
        """Tick or untick the files of the selected group, and rename them."""
        group = self.selected_group()
        if group is not None:
            self._pick(group)

    def _pick(self, group: projects.Group) -> None:
        if not group.root.is_dir():
            messagebox.showerror("MRRSimulator", f"The folder {group.root} was not found.")
            return

        def done(chosen: projects.Group) -> None:
            if group in self.list:
                self.list[self.list.index(group)] = chosen
            else:
                self.list.append(chosen)
            self.app.note(f"Listed {len(chosen.scripts)} script(s) of {chosen.root}")
            self._save(select=chosen.root / chosen.scripts[0].file)

        ScriptPicker(self.app, group, done)

    def rename(self) -> None:
        """Give the selected script, or group, a new name."""
        chosen = self.tree.selection()
        group = self.selected_group()
        if group is None:
            return
        picked = self.picks[chosen[0]][1] if chosen[0] in self.picks else None
        current = picked.name if picked else group.name
        name = simpledialog.askstring("MRRSimulator", "New name:", initialvalue=current, parent=self.winfo_toplevel())
        name = (name or "").strip()
        if not name or name == current:
            return
        if picked is None:
            group.name = name
        elif any(p.name == name for p in group.scripts):
            messagebox.showerror("MRRSimulator", f"{group.name} already has a script named \"{name}\".")
            return
        else:
            picked.name = name
        self._save()

    def remove(self) -> None:
        """Take the selected script, or (after asking) the selected group, off the list; files are not touched."""
        chosen = self.tree.selection()
        group = self.selected_group()
        if group is None:
            return
        if chosen[0] in self.picks:
            group.scripts.remove(self.picks[chosen[0]][1])
            if not group.scripts:
                self.list.remove(group)
            self._save(select=group.root)
            return
        if not messagebox.askyesno("MRRSimulator", f"Remove \"{group.name}\" and its {len(group.scripts)} script(s) "
                                                   f"from this list?\n\nYour files in {group.root} are not touched."):
            return
        self.list.remove(group)
        self.app.note(f"Removed {group.name} from the list")
        self._save()
