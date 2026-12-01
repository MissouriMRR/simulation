"""The output text of a run (read-only, colored by kind of line), shown in the Console panel."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from ...core import paths
from . import colors
from .files import open_folder


class OutputView(ttk.Frame):
    """A read-only text with a scrollbar. `append` follows the end of the text only if it was already at the end."""

    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.text = tk.Text(self, height=5, wrap="word", state="disabled", font=("Consolas", 10),
                            padx=app.px(10), pady=app.px(8), spacing1=app.px(1), spacing3=app.px(1),
                            relief="flat", borderwidth=1, highlightthickness=1, highlightbackground=colors.BORDER)
        self.text.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(self, command=self.text.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.text.configure(yscrollcommand=scroll.set)
        self.text.tag_configure("script", foreground=colors.SCRIPT)
        self.text.tag_configure("error", foreground=colors.ERROR)
        self.text.tag_configure("warning", foreground=colors.WARNING)
        self.text.tag_configure("note", foreground=colors.MUTED)
        self.text.tag_configure("ok", foreground=colors.OK)

    def append(self, text: str, tag: str | None = None) -> None:
        """Add a line, colored by `tag` (script, error, warning, note, ok), and follow it when the end was in view."""
        at_end = self.text.yview()[1] >= 0.999
        self.text.configure(state="normal")
        self.text.insert("end", text + "\n", tag or ())
        self.text.configure(state="disabled")
        if at_end:
            self.text.see("end")

    def clear(self) -> None:
        """Remove every line."""
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def contents(self) -> str:
        """All the text shown, one line per output line."""
        return self.text.get("1.0", "end")


class ConsolePanel(ttk.Frame):
    """The Console panel: the output, under a bar with Open flight logs and Clear output."""

    def __init__(self, parent: tk.Misc, app) -> None:
        super().__init__(parent)
        bar = ttk.Frame(self, padding=(app.px(6), app.px(4)))
        bar.pack(side="top", fill="x")
        ttk.Button(bar, text="Clear output", command=app.clear_output, style="Small.TButton").pack(side="right")
        ttk.Button(bar, text="Open flight logs", command=lambda: open_folder(paths.work_dir() / "logs"),
                   style="Small.TButton").pack(side="right", padx=(0, app.px(6)))
        self.output = OutputView(self, app)
        self.output.pack(side="top", fill="both", expand=True)
