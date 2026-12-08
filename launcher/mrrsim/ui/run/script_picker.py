"""The checklist of "Add from a project..." and "Edit scripts...": the files of a project that can be run, each ticked to
list it in the Scripts panel under the name typed next to it, and the name of the project's group."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from typing import Callable

from ...userscripts import projects
from ..common import colors

LIST_HEIGHT = 360  # the tallest the list of files gets before it scrolls (before scaling)


class ScriptPicker(tk.Toplevel):
    """`rows` holds each offered file with its tick and its name; OK hands the group as chosen to `on_done`."""

    def __init__(self, app, group: projects.Group, on_done: Callable[[projects.Group], None]) -> None:
        super().__init__(app.root)
        self.group, self.on_done = group, on_done
        px = app.px
        self.title("Scripts of a project")
        self.transient(app.root)
        scan = projects.scan(group.root)
        picked = {p.file: p.name for p in group.scripts}
        offered = [i.name for i in scan.entries]
        files = offered + [f for f in picked if f not in offered]  # a picked file is kept even if it is no longer offered
        defaults = dict(zip(files, projects.default_names(files)))

        body = ttk.Frame(self, padding=px(16))
        body.pack(fill="both", expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(2, weight=1)
        ttk.Label(body, text="Group name").grid(row=0, column=0, sticky="w")
        self.group_name = tk.StringVar(self, group.name)
        ttk.Entry(body, textvariable=self.group_name, width=32).grid(row=0, column=1, sticky="w", padx=(px(10), 0))
        ttk.Label(body, text=f"Tick the files of {group.root} to list, and name each one.", foreground=colors.MUTED
                  ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(px(12), px(6)))

        panel = ttk.Style(self).lookup("TFrame", "background") or colors.WINDOW
        self.canvas = tk.Canvas(body, highlightthickness=0, borderwidth=0, background=panel)
        self.canvas.grid(row=2, column=0, columnspan=2, sticky="nsew")
        scroll = ttk.Scrollbar(body, command=self.canvas.yview)
        scroll.grid(row=2, column=2, sticky="ns")
        self.canvas.configure(yscrollcommand=scroll.set)
        inner = ttk.Frame(self.canvas)
        self.canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.columnconfigure(1, weight=1)
        self.rows: list[tuple[str, tk.BooleanVar, tk.StringVar]] = []
        for row, file in enumerate(files):
            ticked, name = tk.BooleanVar(self, file in picked), tk.StringVar(self, picked.get(file, defaults[file]))
            ttk.Checkbutton(inner, text=file, variable=ticked).grid(row=row, column=0, sticky="w", pady=px(2))
            ttk.Entry(inner, textvariable=name, width=28).grid(row=row, column=1, sticky="ew", padx=(px(16), 0))
            self.rows.append((file, ticked, name))
        if not files:
            ttk.Label(inner, text="(no Python files in this folder)", foreground=colors.MUTED).grid(row=0, column=0)
        if scan.truncated:
            ttk.Label(body, text=f"Only the first {projects.MAX_FILES} files were searched.", foreground=colors.MUTED
                      ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(px(6), 0))
        inner.update_idletasks()
        self.canvas.configure(width=inner.winfo_reqwidth(), height=min(inner.winfo_reqheight(), px(LIST_HEIGHT)),
                              scrollregion=(0, 0, inner.winfo_reqwidth(), inner.winfo_reqheight()))
        self.canvas.bind("<Enter>", lambda _e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda _e: self.canvas.unbind_all("<MouseWheel>"))

        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=0, columnspan=3, sticky="e", pady=(px(16), 0))
        ttk.Button(buttons, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="OK", command=self.ok, style="Accent.TButton").pack(side="right", padx=(0, px(8)))
        self.bind("<Return>", lambda _e: self.ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.grab_set()
        app.dark_title_bar(self)  # last: it must come after the window's other settings

    def _wheel(self, event) -> None:
        if event.delta:
            self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")

    def ok(self) -> None:
        """Hand on the group as ticked and named, or say what is missing."""
        group_name = self.group_name.get().strip()
        chosen = [projects.Picked(name.get().strip(), file) for file, ticked, name in self.rows if ticked.get()]
        names = [p.name for p in chosen]
        twice = sorted({n for n in names if n and names.count(n) > 1})
        problem = ("Give the group a name." if not group_name
                   else "Tick at least one file (Remove takes a whole group off the list)." if not chosen
                   else "Give every ticked file a name." if not all(names)
                   else "Two ticked files have the same name: " + ", ".join(twice) if twice
                   else "")
        if problem:
            messagebox.showerror("MRRSimulator", problem, parent=self)
            return
        self.destroy()
        self.on_done(projects.Group(group_name, self.group.root, chosen))
