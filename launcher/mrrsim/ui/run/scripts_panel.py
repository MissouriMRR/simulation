"""The Scripts panel: the scripts that can be run (mine, the project folders, the examples) and what to do with them.

Selecting a script shows it in Run settings; the toolbar runs the selected script whichever panel is showing.
"""
from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from ...core import paths
from ...userscripts import projects, scripts
from ..common import colors
from ..common.files import open_folder


class ScriptsPanel(ttk.Frame):
    """The script list and its buttons. `infos` maps a tree item to its script; `project_nodes` a project's heading to
    its folder."""

    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent, padding=app.px(8))
        self.app, self.cfg = app, app.cfg
        self.infos: dict[str, scripts.ScriptInfo] = {}
        self.project_nodes: dict[str, Path] = {}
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
        row = ttk.Frame(self)
        row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(8), 0))
        row.columnconfigure((0, 1), weight=1, uniform="scriptbuttons")
        small = "Small.TButton"
        buttons = [
            ttk.Button(row, text="Refresh", command=self.refresh, style=small),
            ttk.Button(row, text="Copy to my scripts", command=self.copy_example, style=small),
            ttk.Button(row, text="Add project folder...", command=self.add_project, style=small),
            ttk.Button(row, text="Remove project", command=self.remove_project, style=small),
            ttk.Button(row, text="Open my scripts folder", command=self.open_scripts_folder, style=small),
            ttk.Button(row, text="Install package...", command=app.controller.install_package, style=small),
        ]
        for i, button in enumerate(buttons):
            button.grid(row=i // 2, column=i % 2, sticky="ew", padx=(0, px(3)) if i % 2 == 0 else (px(3), 0),
                        pady=(0 if i < 2 else px(6), 0))
        self.copy_button, self.remove_button, self.install_button = buttons[1], buttons[3], buttons[5]

    def refresh(self, select: Path | None = None) -> None:
        """Re-read every folder. `select` is a file (or project folder) to pick afterwards; by default the
        current choice is kept."""
        current = self.selected()
        keep = select or (current.path if current else self.selected_project())
        self.tree.delete(*self.tree.get_children())
        self.infos.clear()
        self.project_nodes.clear()
        found = scripts.discover(paths.user_scripts_dir(), self.cfg.scripts.dir)
        for group, title in ((scripts.MINE, "My scripts"), (scripts.EXAMPLES, "Examples")):
            if group == scripts.EXAMPLES:
                self._add_projects()
            node = self.tree.insert("", "end", text=title, open=True, tags=("group",))
            members = [i for i in found if i.group == group]
            if not members and group == scripts.MINE:
                self.tree.insert(node, "end", text="  (none yet: copy an example, or save a .py here)", tags=("hint",))
            for info in members:
                item = self.tree.insert(node, "end", text="  " + info.name)  # a little air left of the name
                self.infos[item] = info
        heading = next((i for i, folder in self.project_nodes.items() if keep and projects.same_folder(folder, keep)), None)
        first_file = next((c for c in self.tree.get_children(heading) if c in self.infos), None) if heading else None
        target = (next((i for i, info in self.infos.items() if info.path == keep), None)
                  or (first_file if select else None)  # a project just added: its first file, ready to run
                  or heading
                  or next(iter(self.infos), None))
        if target:
            self.tree.selection_set(target)
            self.tree.see(target)
        self.on_select()

    def _add_projects(self) -> None:
        """One heading per project folder, with the files that can be run inside it."""
        for folder in projects.load():
            if not folder.is_dir():
                node = self.tree.insert("", "end", text=f"Project: {folder.name} (folder not found)", open=False,
                                        tags=("group", "hint"))
                self.project_nodes[node] = folder
                continue
            scan = projects.scan(folder)
            node = self.tree.insert("", "end", text=f"Project: {folder.name}", open=True, tags=("group",))
            self.project_nodes[node] = folder
            if not scan.entries:
                self.tree.insert(node, "end", text="  (no Python files in this folder)", tags=("hint",))
            for info in scan.entries:
                item = self.tree.insert(node, "end", text="  " + info.name)
                self.infos[item] = info
            if scan.truncated:
                self.tree.insert(node, "end", text=f"  (only the first {projects.MAX_FILES} files were searched)",
                                 tags=("hint",))

    def selected(self) -> scripts.ScriptInfo | None:
        """The selected script; None when nothing, a heading or a hint is selected."""
        chosen = self.tree.selection()
        return self.infos.get(chosen[0]) if chosen else None

    def selected_project(self) -> Path | None:
        """The project folder of the selected file or heading, if the selection belongs to one."""
        chosen = self.tree.selection()
        if not chosen:
            return None
        if chosen[0] in self.project_nodes:
            return self.project_nodes[chosen[0]]
        info = self.infos.get(chosen[0])
        return info.project if info else None

    def on_select(self) -> None:
        """Show what is selected in Run settings, and turn on the buttons that apply to it."""
        info, project = self.selected(), self.selected_project()
        self.remove_button.state(["!disabled"] if project else ["disabled"])
        self.copy_button.state(["!disabled"] if info and info.group == scripts.EXAMPLES else ["disabled"])
        self.app.run_settings.show(info, project)

    def add_project(self) -> None:
        """Ask for a project folder and list its files."""
        folder = filedialog.askdirectory(parent=self.winfo_toplevel(), mustexist=True, title="Choose your project folder",
                                         initialdir=str(Path.home()))
        if not folder:
            return
        try:
            stored = projects.add(Path(folder))
        except OSError as exc:
            messagebox.showerror("MRRSimulator", f"Could not add the folder:\n{exc}")
            return
        self.app.note(f"Added project folder {stored}")
        self.refresh(select=stored)

    def remove_project(self) -> None:
        """Forget the selected project (after asking); its files are not touched."""
        folder = self.selected_project()
        if folder is None:
            return
        if not messagebox.askyesno("MRRSimulator", f"Remove the project \"{folder.name}\" from this list?\n\n"
                                                   f"Your files in {folder} are not touched."):
            return
        try:
            projects.remove(folder)
        except OSError as exc:
            messagebox.showerror("MRRSimulator", f"Could not remove the project:\n{exc}")
            return
        self.app.note(f"Removed project {folder}")
        self.refresh(select=paths.user_scripts_dir())

    def copy_example(self) -> None:
        """Copy the selected example into the student's scripts folder and select the copy."""
        info = self.selected()
        if info is None or info.group != scripts.EXAMPLES:
            return
        target = scripts.copy_to(info, paths.user_scripts_dir())
        self.app.note(f"Copied {info.name} to {target}")
        self.refresh()
        chosen = next((i for i, s in self.infos.items() if s.path == target), None)
        if chosen:
            self.tree.selection_set(chosen)

    def open_scripts_folder(self) -> None:
        """Show the student's scripts folder in Explorer."""
        open_folder(paths.user_scripts_dir())
