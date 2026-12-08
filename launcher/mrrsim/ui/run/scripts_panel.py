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
from .script_picker import ScriptPicker


class ScriptsPanel(ttk.Frame):
    """The script list and its buttons. `infos` maps a tree item to a script that can be run; `groups` a group's heading
    to its group; `picks` a picked script's item (found or not) to its group and entry."""

    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent, padding=app.px(8))
        self.app, self.cfg = app, app.cfg
        self.list: list[projects.Group] = []
        self.infos: dict[str, scripts.ScriptInfo] = {}
        self.groups: dict[str, projects.Group] = {}
        self.picks: dict[str, tuple[projects.Group, projects.Picked]] = {}
        px = app.px
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(self, show="tree", selectmode="browse", height=6)
        self.tree.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(self, command=self.tree.yview)
        bar.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.tag_configure("group", font=app.font_bold)
        self.tree.tag_configure("hint", foreground=colors.MUTED)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.on_select())
        self.tree.bind("<Double-1>", lambda _e: app.controller.run())
        self.tree.bind("<F2>", lambda _e: self.rename())
        self.tree.bind("<Delete>", lambda _e: self.remove())
        row = ttk.Frame(self)
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(8), 0))
        row.columnconfigure((0, 1), weight=1, uniform="scriptbuttons")
        small = "Small.TButton"
        buttons = [
            ttk.Button(row, text="Add from a project...", command=self.add_from_project, style=small),
            ttk.Button(row, text="Edit scripts...", command=self.edit_group, style=small),
            ttk.Button(row, text="Rename...", command=self.rename, style=small),
            ttk.Button(row, text="Remove", command=self.remove, style=small),
            ttk.Button(row, text="Refresh", command=self.refresh, style=small),
            ttk.Button(row, text="Install package...", command=app.controller.install_package, style=small),
        ]
        for i, button in enumerate(buttons):
            button.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, px(3)) if i % 2 == 0 else (px(3), 0),
                        pady=(0 if i < 2 else px(6), 0))
        self.edit_button, self.rename_button, self.remove_button = buttons[1:4]
        self.install_button = buttons[5]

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
        if not self.list:
            self.tree.insert("", "end", text="(none yet: Add from a project...)", tags=("hint",))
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
        """Show what is selected in Run settings, and turn on the buttons that apply to it."""
        group = self.selected_group()
        for button in (self.edit_button, self.rename_button, self.remove_button):
            button.state(["!disabled"] if group else ["disabled"])
        self.app.run_settings.show(self.selected(), group)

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
