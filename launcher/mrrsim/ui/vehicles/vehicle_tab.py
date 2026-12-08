"""The vehicle designer: design the vehicle that flies in the simulator. It is the content of the Vehicle window
(vehicle_window.py, View > Vehicle).

All logic that is not about widgets lives in vehicle_design.py (blocks, validation, saving) and is tested without a
window; this module only shows it and passes edits on. The window tests drive it through `commit_field`, `add_part`,
`drop_part` and the other public methods rather than through simulated mouse clicks.
"""
from __future__ import annotations

import json
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from typing import Callable

from ...designs import vehicle_design as vd
from ...designs import vehicle_schema as vs
from ..common import colors, splits
from ..common.panels import Panel
from ..dock import model
from .parts_grid import PartsGrid
from .view3d import ModelView

PROVIDED_GROUP, MINE_GROUP = "Provided vehicles (read-only)", "My designs"


@dataclass
class Field:
    """One setting shown in the form."""
    path: tuple
    setting: vs.Setting
    var: tk.StringVar
    widget: tk.Widget
    label: ttk.Label


def row_template(setting: vs.Setting) -> dict:
    """The starting values of a new row of a table setting: each required setting at its default (numbers at 0)."""
    row: dict = {}
    for child in setting.children:
        if not child.required:
            continue
        if child.default is not None:
            row[child.key] = child.default
        elif child.kind in (vs.NUMBER, vs.INTEGER):
            row[child.key] = 0
        elif child.kind == vs.BOOL:
            row[child.key] = False
        elif child.kind == vs.VEC3:
            row[child.key] = "0 0 0"
    return row


class VehiclesTab(ttk.Frame):
    """The vehicle designer: the design chooser, the vehicle tree, the 3D view, the settings form, the parts and the
    problems."""

    def __init__(self, parent: tk.Misc, app, library: vd.Library,
                 on_selection_changed: Callable[[], None] | None = None) -> None:
        super().__init__(parent)
        self.app, self.library = app, library
        self.px = app.px
        self.on_selection_changed = on_selection_changed or (lambda: None)
        self.design: vd.Design | None = None
        self.current: vd.BlockRef | None = None
        self.fields: dict[tuple, Field] = {}
        self.map_editors: dict[tuple, tk.Text] = {}  # the multi-line editors of name = value settings, by path
        self._block_items: dict[str, vd.BlockRef] = {}
        self._ref_items: dict[vd.BlockRef, str] = {}
        self._design_choices: list[tuple[str, str, str | Path]] = []
        self._drag: vs.BlockType | None = None   # the part tile being dragged
        self._ghost: tk.Label | None = None
        self._building = False
        self._found: list[vd.Issue] = []                     # what the last validation of the design found
        self._error_paths: set[tuple[vd.BlockRef, tuple]] = set()  # (block, setting path) of each error in it
        self._form_note: tk.Label | None = None             # the description at the top of the form
        self._form_of: tuple = (None, None)                  # (design, block) the form was last drawn for
        self._collapsed: set[str] = set()                    # the categories collapsed on that block
        self.categories: dict[str, ttk.Frame] = {}           # the heading of each category in the form, by title
        self._build()
        self.refresh_designs()
        self._update_state()
        self._open_initial()

    # ------------------------------------------------------------------------------------------ layout
    def _build(self) -> None:
        """Laid out like the main window, at its panels' starting sizes: the Vehicle panel (the tree) on the left,
        Settings on the right, and between them the 3D view, with the design bar floating over its top, above the Parts
        and Problems tabs."""
        px, font = self.px, self.app.font
        sizes = model.default_sizes(self.app.scale)
        outer = ttk.PanedWindow(self, orient="horizontal")
        outer.pack(fill="both", expand=True)
        middle = ttk.PanedWindow(outer, orient="vertical")
        left, right = self._area(outer, width=sizes["left"]), self._area(outer, width=sizes["right"])
        center, bottom = tk.Frame(middle, width=1, height=1), self._area(middle, height=sizes["bottom"])
        outer.add(left, weight=0)
        outer.add(middle, weight=1)
        outer.add(right, weight=0)
        middle.add(center, weight=1)
        middle.add(bottom, weight=0)
        for split in (outer, middle):
            splits.resize_on_release(split, px)

        # ---- the 3D view, with the design bar floating over it
        self.view = ModelView(center, px, on_pick=lambda key: self.select_block(vd.BlockRef(*key)))
        self.view.pack(fill="both", expand=True)
        self._modeled: vd.Design | None = None  # the design the 3D view was framed for
        bar = ttk.Frame(center, padding=px(8))
        bar.place(x=px(8), y=px(8), relwidth=1, width=-px(16))
        bar.columnconfigure(1, weight=1)
        ttk.Label(bar, text="Design", font=self.app.font_bold).grid(row=0, column=0, padx=(0, px(8)))
        self.design_combo = ttk.Combobox(bar, state="readonly", values=[], width=28)
        self.design_combo.grid(row=0, column=1, sticky="ew", ipady=px(3))
        self.design_combo.bind("<<ComboboxSelected>>", lambda _e: self._on_design_selected())
        actions = ttk.Frame(bar)
        actions.grid(row=0, column=2, padx=(px(10), 0))
        small = "Small.TButton"
        self.new_button = ttk.Button(actions, text="New...", command=self.new_design, style=small)
        self.duplicate_button = ttk.Button(actions, text="Duplicate...", command=self.duplicate_design, style=small)
        self.rename_button = ttk.Button(actions, text="Rename...", command=self.rename_design, style=small)
        self.delete_button = ttk.Button(actions, text="Delete...", command=self.delete_design, style=small)
        for column, button in enumerate((self.new_button, self.duplicate_button, self.rename_button, self.delete_button)):
            button.grid(row=0, column=column, sticky="ew", padx=px(2), pady=px(2))
        self.banner = tk.Label(bar, text="", justify="left", anchor="w", fg=colors.WARNING, font=font, wraplength=px(700))
        self.banner.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(px(4), 0))

        # ---- the Vehicle panel: the tree of the vehicle's parts
        self.vehicle_panel = Panel(left, font, px)
        self.vehicle_panel.pack(fill="both", expand=True)
        page = ttk.Frame(self.vehicle_panel.body, padding=px(6))
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        self.vehicle_tree = ttk.Treeview(page, show="tree", selectmode="browse", height=10, style="Dense.Treeview")
        self.vehicle_tree.grid(row=0, column=0, sticky="nsew")
        vscroll = ttk.Scrollbar(page, command=self.vehicle_tree.yview)
        vscroll.grid(row=0, column=1, sticky="ns")
        self.vehicle_tree.configure(yscrollcommand=vscroll.set)
        self.vehicle_tree.tag_configure("group", font=self.app.font_bold)
        self.vehicle_tree.tag_configure("hint", foreground=colors.MUTED)
        self.vehicle_tree.tag_configure("error", foreground=colors.ERROR)
        self.vehicle_tree.tag_configure("warning", foreground=colors.WARNING)
        self.vehicle_tree.tag_configure("off", foreground=colors.MUTED)
        self.vehicle_tree.bind("<<TreeviewSelect>>", lambda _e: self._on_block_selected())
        self.vehicle_tree.bind("<Delete>", lambda _e: self.remove_selected())
        tools = ttk.Frame(page)
        tools.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(px(6), 0))
        tools.columnconfigure((0, 1, 2, 3), weight=1, uniform="tools")
        self.remove_button = ttk.Button(tools, text="Remove", command=self.remove_selected, style=small)
        self.copy_button = ttk.Button(tools, text="Copy", command=self.duplicate_selected, style=small)
        self.up_button = ttk.Button(tools, text="Up", command=lambda: self.move_selected(-1), style=small)
        self.down_button = ttk.Button(tools, text="Down", command=lambda: self.move_selected(1), style=small)
        self.undo_button = ttk.Button(tools, text="Undo", command=self.undo, style=small)
        self.redo_button = ttk.Button(tools, text="Redo", command=self.redo, style=small)
        self.save_button = ttk.Button(tools, text="Save", command=self.save, style="SmallAccent.TButton")
        self.revert_button = ttk.Button(tools, text="Revert", command=self.revert, style=small)
        for index, button in enumerate((self.remove_button, self.copy_button, self.up_button, self.down_button,
                                        self.undo_button, self.redo_button, self.save_button, self.revert_button)):
            button.grid(row=index // 4, column=index % 4, sticky="ew", padx=px(2), pady=px(2))
        self.vehicle_panel.add("Vehicle", page)
        top = self.winfo_toplevel()
        top.bind("<Control-z>", self._shortcut(self.undo))
        top.bind("<Control-y>", self._shortcut(self.redo))
        top.bind("<Control-s>", self._shortcut(self.save))

        # ---- the Settings panel: the form of the selected part
        self.settings_panel = Panel(right, font, px)
        self.settings_panel.pack(fill="both", expand=True)
        page = ttk.Frame(self.settings_panel.body, padding=px(6))
        page.columnconfigure(0, weight=1)
        page.rowconfigure(1, weight=1)
        self.form_title = ttk.Label(page, text="", font=self.app.font_bold)
        self.form_title.grid(row=0, column=0, columnspan=2, sticky="w")
        self.form_canvas = tk.Canvas(page, highlightthickness=0, borderwidth=0, width=px(120), height=px(120))
        self.form_canvas.grid(row=1, column=0, sticky="nsew")
        self.form_scroll = ttk.Scrollbar(page, command=self.form_canvas.yview)
        self.form_scroll.grid(row=1, column=1, sticky="ns")
        self.form_canvas.configure(yscrollcommand=self.form_scroll.set)
        self.form_inner = ttk.Frame(self.form_canvas)
        self._form_window = self.form_canvas.create_window((0, 0), window=self.form_inner, anchor="nw")
        self.form_inner.columnconfigure(1, weight=1)
        self.form_inner.bind("<Configure>", lambda _e: self._fit_form())
        self.form_canvas.bind("<Configure>", self._form_resized)
        self.form_canvas.bind("<Enter>", lambda _e: self.form_canvas.bind_all("<MouseWheel>", self._wheel))
        self.form_canvas.bind("<Leave>", lambda _e: self.form_canvas.unbind_all("<MouseWheel>"))
        panel = ttk.Style(self).lookup("TFrame", "background") or colors.WINDOW
        self.form_canvas.configure(bg=panel)
        self.help_label = tk.Label(page, text="", justify="left", anchor="nw", height=3, fg=colors.MUTED, bg=panel,
                                   font=font, wraplength=px(180))
        self.help_label.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(px(4), 0))
        page.bind("<Configure>", lambda e: self.help_label.configure(wraplength=max(px(120), e.width - px(20))))
        self.settings_panel.add("Settings", page)

        # ---- the bottom: the parts to add, and the problems found
        self.bottom = Panel(bottom, font, px)
        self.bottom.pack(fill="both", expand=True)
        parts = ttk.Frame(self.bottom.body, padding=px(6))
        parts.columnconfigure(0, weight=1)
        parts.rowconfigure(0, weight=1)
        self.parts_grid = PartsGrid(parts, px, font, on_add=lambda bt: self.add_part(bt), on_drag=self._drag_part)
        self.parts_grid.grid(row=0, column=0, sticky="nsew")
        self.bottom.add("Parts", parts)
        problems = ttk.Frame(self.bottom.body, padding=px(6))
        problems.columnconfigure(0, weight=1)
        problems.rowconfigure(0, weight=1)
        self.problems = ttk.Treeview(problems, show="tree", selectmode="browse", height=3, style="Dense.Treeview")
        self.problems.grid(row=0, column=0, sticky="nsew")
        prscroll = ttk.Scrollbar(problems, command=self.problems.yview)
        prscroll.grid(row=0, column=1, sticky="ns")
        self.problems.configure(yscrollcommand=prscroll.set)
        self.problems.tag_configure("error", foreground=colors.ERROR)
        self.problems.tag_configure("warning", foreground=colors.WARNING)
        self.problems.tag_configure("info", foreground=colors.MUTED)
        self.problems.bind("<Double-1>", lambda _e: self._goto_problem())
        self._issues: dict[str, vd.Issue] = {}
        self.bottom.add("Problems", problems)

    @staticmethod
    def _area(parent: tk.Misc, width: int = 1, height: int = 1) -> tk.Frame:
        """A frame of the split that keeps its own size (the side panels start at the main window's)."""
        area = tk.Frame(parent, width=width, height=height)
        area.pack_propagate(False)
        return area

    def _shortcut(self, action: Callable[[], None]):
        """A keyboard shortcut of the window that only acts while the focus is not in a text field."""
        def handler(event) -> str | None:
            if not self.winfo_ismapped():
                return None
            if isinstance(event.widget, (tk.Text, tk.Entry, ttk.Entry)):
                return None  # the text field's own undo / the entry's own handling
            action()
            return "break"
        return handler

    def _form_resized(self, event) -> None:
        """The form follows the width of its pane."""
        self.form_canvas.itemconfigure(self._form_window, width=event.width)
        note = self._form_note  # the part's description wraps at the panel's width
        if note is not None and note.winfo_exists():
            note.configure(wraplength=max(self.px(200), event.width - self.px(24)))
        self._fit_form()

    def _fit_form(self) -> None:
        """The form scrolls only when it is taller than the panel: a shorter one fills the scroll area from the top, so
        the wheel cannot move it, and the scrollbar is hidden."""
        content, view = self.form_inner.winfo_reqheight(), self.form_canvas.winfo_height()
        self.form_canvas.configure(scrollregion=(0, 0, self.form_canvas.winfo_width(), max(content, view)))
        if content <= view:
            self.form_scroll.grid_remove()
            self.form_canvas.yview_moveto(0.0)
        else:
            self.form_scroll.grid()

    def _wheel(self, event) -> None:
        """Scroll the settings form: a step per notch of the wheel, and at least one step for a finer wheel or a
        touchpad (they report less than a notch at a time)."""
        if event.delta:
            steps = int(-event.delta / 120)
            self.form_canvas.yview_scroll(steps or (-1 if event.delta > 0 else 1), "units")

    # --------------------------------------------------------------------------------------- designs
    def _open_initial(self) -> None:
        """Start on the design that is used when running, else the first provided vehicle."""
        chosen = self.library.selected()
        provided = self.library.provided()
        if chosen is not None:
            self.open_design(chosen)
        elif provided:
            self.open_design(None, provided=provided[0])

    def refresh_designs(self, select: str | Path | None = None) -> None:
        """Re-read the design folder into the chooser. `select` is a design name or a provided vehicle's path to show."""
        self._design_choices = []  # (text shown, "provided" | "mine", name or path)
        for path in self.library.provided():
            self._design_choices.append((f"{path.stem}   (provided, read-only)", "provided", path))
        for name in self.library.names():
            self._design_choices.append((name, "mine", name))
        self.design_combo.configure(values=[c[0] for c in self._design_choices] or ["(none)"])
        shown = select if select is not None else (
            (self.design.path if self.design is not None and self.design.provided else self.design.name) if self.design else None)
        index = next((i for i, c in enumerate(self._design_choices) if c[2] == shown), None)
        if index is None:
            self.design_combo.set("")
        else:
            self.design_combo.current(index)
        self._update_state()

    def _on_design_selected(self) -> None:
        """A design or provided vehicle picked in the chooser: open it (after offering to save the open one)."""
        if self._building:
            return
        index = self.design_combo.current()
        if not 0 <= index < len(self._design_choices):
            return
        _text, kind, ref = self._design_choices[index]
        if self.design is not None and ref == (self.design.path if self.design.provided else self.design.name):
            return  # already open (a provided vehicle is known by its path, a design of yours by its name)
        if not self.confirm_discard():
            self.refresh_designs()  # puts the chooser back on the design that is still open
            return
        self.open_design(ref if kind == "mine" else None, provided=ref if kind == "provided" else None)

    def open_design(self, name: str | None = None, provided: Path | None = None) -> bool:
        """Show a saved design (by name) or a provided vehicle (by path). False if it could not be read."""
        try:
            design = self.library.load_provided(provided) if provided else self.library.load(name or "")
        except vd.DesignError as exc:
            messagebox.showerror("MRRSimulator", str(exc), parent=self)
            return False
        self.design, self.current = design, vd.BlockRef("vehicle")
        self._refresh_all()
        self.refresh_designs(select=provided if provided else name)
        return True

    def new_design(self) -> None:
        """Ask for a name, then save a new blank design under it and open it."""
        if not self.confirm_discard():
            return
        name = self._ask_name("New design", "Name of the new vehicle design:", self.library.unique_name("My vehicle"))
        if name is None:
            return
        self._created(self.library.create(name, vd.blank_document()))

    def duplicate_design(self) -> None:
        """Ask for a name, then save a copy of the open design (or provided vehicle) under it and open it."""
        if self.design is None or not self.confirm_discard():
            return
        base = self.library.unique_name(f"{self.design.name} copy" if not self.design.provided else
                                        self.design.name.replace("robot_", "").replace("_", " ").strip().capitalize() or "My vehicle")
        name = self._ask_name("Duplicate design", f"Name of the copy of {self.design.name}:", base)
        if name is None:
            return
        self._created(self.library.duplicate(self.design, name))

    def _created(self, design: vd.Design) -> None:
        """Show a design that was just created, and say so."""
        self.design, self.current = design, vd.BlockRef("vehicle")
        self._refresh_all()
        self.refresh_designs(select=design.name)
        self.app.note(f"Vehicle design {design.name!r} saved.")

    def rename_design(self) -> None:
        """Ask for a new name and rename the open design (its file too)."""
        if self.design is None or self.design.provided or not self.confirm_discard():
            return
        old = self.design.name
        name = self._ask_name("Rename design", f"New name for {old}:", old)
        if name is None or name == old:
            return
        try:
            new = self.library.rename(old, name)
        except vd.DesignError as exc:
            messagebox.showerror("MRRSimulator", str(exc), parent=self)
            return
        self.open_design(new)
        self.on_selection_changed()
        self.app.note(f"Renamed vehicle design {old!r} to {new!r}.")

    def delete_design(self) -> None:
        """Delete the open design, after asking."""
        if self.design is None or self.design.provided:
            return
        name = self.design.name
        if not messagebox.askyesno("MRRSimulator", f"Delete the vehicle design \"{name}\"?\n\nThe file is removed from your vehicles folder.", parent=self):
            return
        try:
            self.library.delete(name)
        except vd.DesignError as exc:
            messagebox.showerror("MRRSimulator", str(exc), parent=self)
            return
        self.design = self.current = None
        self._refresh_all()
        self.refresh_designs()
        self.on_selection_changed()
        self.app.note(f"Deleted vehicle design {name!r}.")

    def _ask_name(self, title: str, prompt: str, initial: str) -> str | None:
        """Ask for a design name until it is a good one; None when the student cancels."""
        while True:
            text = simpledialog.askstring(title, prompt, initialvalue=initial, parent=self.winfo_toplevel())
            if text is None:
                return None
            try:
                name = vd.check_name(text)
                if self.library.exists(name) and name.lower() != initial.lower():
                    raise vd.DesignError(f"There is already a design called {name!r}.")
                return name
            except vd.DesignError as exc:
                messagebox.showerror("MRRSimulator", str(exc), parent=self)
                initial = text

    def confirm_discard(self) -> bool:
        """Before something replaces the design on screen: offer to save unsaved changes. False means 'stay'."""
        if self.design is None or not self.design.dirty or self.design.provided:
            return True
        answer = messagebox.askyesnocancel("MRRSimulator", f"Save the changes to \"{self.design.name}\" first?", parent=self)
        if answer is None:
            return False
        return self.save() if answer else True

    # ----------------------------------------------------------------------------------------- saving
    def save(self) -> bool:
        """Save the open design (after asking when it has errors). True when it was saved."""
        if self.design is None or self.design.provided:
            return False
        errors = [i for i in self.design.issues() if i.level == "error"]
        if errors and not messagebox.askyesno(
                "MRRSimulator", f"This design has {len(errors)} problem(s) that would stop the simulator from using it "
                                f"(see the Problems list).\n\nSave it anyway?", parent=self):
            return False
        try:
            self.library.save(self.design)
        except (vd.DesignError, OSError) as exc:
            messagebox.showerror("MRRSimulator", f"Could not save: {exc}", parent=self)
            return False
        self._update_state()
        self.app.note(f"Vehicle design {self.design.name!r} saved.")
        return True

    def revert(self) -> None:
        """Throw away the unsaved changes, after asking."""
        if self.design is None or self.design.provided or not self.design.dirty:
            return
        if not messagebox.askyesno("MRRSimulator", f"Discard the unsaved changes to \"{self.design.name}\"?", parent=self):
            return
        self.open_design(self.design.name)

    # ---------------------------------------------------------------------------------------- the tree
    def _validate(self) -> None:
        """Check the design once; the tree, the field labels and the Problems list all show this result."""
        d = self.design
        self._found = d.issues() if d is not None else []
        self._error_paths = {(i.ref, tuple(i.path)) for i in self._found if i.level == "error" and i.ref is not None}

    def _refresh_all(self) -> None:
        """Validate once, then redraw the tree, the 3D model, the form, the problems and the buttons."""
        self._validate()
        self._refresh_tree()
        self._show_model()
        self._render_form()
        self._refresh_side()
        self._update_state()

    def _model_key(self) -> tuple[str, int] | None:
        """The selected block as the 3D model knows it (the vehicle and the controller are not drawn)."""
        ref = self.current
        return None if ref is None or ref.single else (ref.section, ref.index)

    def _show_model(self) -> None:
        """Redraw the 3D model from the design; another design is framed anew, an edited one keeps the view."""
        d = self.design
        self.view.show(d.doc if d is not None else None, self._model_key(), refit=d is not self._modeled)
        self._modeled = d

    def _block_text(self, ref: vd.BlockRef, bad: dict[vd.BlockRef, str]) -> tuple[str, tuple]:
        """A block's line in the vehicle tree, and its tags (switched off, error, warning)."""
        d = self.design
        assert d is not None
        item = d.get(ref)
        text = d.label(ref)
        tags = []
        if item.get("enabled") is False:
            text += "   [off]"
            tags.append("off")
        level = bad.get(ref)
        if level == "error":
            text += "   (!)"
            tags.append("error")
        elif level == "warning":
            tags.append("warning")
        return text, tuple(tags)

    def _refresh_tree(self) -> None:
        """Redraw the vehicle tree: the vehicle, the controller, the links with the parts on them, the joints."""
        tree = self.vehicle_tree
        tree.delete(*tree.get_children())
        self._block_items.clear()
        self._ref_items.clear()
        d = self.design
        if d is None:
            tree.insert("", "end", text="  (choose a design above the 3D view)", tags=("hint",))
            self.vehicle_panel.set_title("Vehicle", "Vehicle")
            return
        bad: dict[vd.BlockRef, str] = {}
        for issue in self._found:
            if issue.ref is not None and issue.level in ("error", "warning") and bad.get(issue.ref) != "error":
                bad[issue.ref] = issue.level

        def add(parent: str, ref: vd.BlockRef, prefix: str = "") -> str:
            text, tags = self._block_text(ref, bad)
            item = tree.insert(parent, "end", text=prefix + text, open=True, tags=tags)
            self._block_items[item] = ref
            self._ref_items[ref] = item
            return item

        add("", vd.BlockRef("vehicle"))
        if d.doc.get("controller") is not None:
            add("", vd.BlockRef("controller"))
        links_node = tree.insert("", "end", text="Links and the parts on them", open=True, tags=("group",))
        link_items: dict[str, str] = {}
        for ref in d.blocks("links"):
            link_items[d.name_of(ref)] = add(links_node, ref)
        if not link_items:
            tree.insert(links_node, "end", text="  (no links yet: add one from Parts)", tags=("hint",))
        loose: list[vd.BlockRef] = []
        for section in ("actuators", "sensors"):
            for ref in d.blocks(section):
                parent = d.get(ref).get("parent-link", "")
                if parent in link_items:
                    add(link_items[parent], ref)
                else:
                    loose.append(ref)
        joints = d.blocks("joints")
        if joints:
            node = tree.insert("", "end", text="Joints", open=True, tags=("group",))
            for ref in joints:
                add(node, ref)
        if loose:
            node = tree.insert("", "end", text="Parts not attached to a link", open=True, tags=("group",))
            for ref in loose:
                add(node, ref)
        self.vehicle_panel.set_title("Vehicle", f"Vehicle: {d.name}{' *' if d.dirty else ''}")
        if self.current in self._ref_items:
            self._quiet(lambda: tree.selection_set(self._ref_items[self.current]))

    def _quiet(self, action: Callable[[], None]) -> None:
        """Run a selection change without the selection handlers reacting to it."""
        self._building = True
        try:
            action()
        finally:
            self._building = False

    def _on_block_selected(self) -> None:
        """A block picked in the vehicle tree: show its settings."""
        if self._building:
            return
        chosen = self.vehicle_tree.selection()
        ref = self._block_items.get(chosen[0]) if chosen else None
        if ref is not None and ref != self.current:
            self.current = ref
            self.view.select(self._model_key())
            self._render_form()
        self._update_state()

    def select_block(self, ref: vd.BlockRef) -> None:
        """Select a block (in the tree too) and show its settings."""
        self.current = ref
        if ref in self._ref_items:
            self._quiet(lambda: self.vehicle_tree.selection_set(self._ref_items[ref]))
            self.vehicle_tree.see(self._ref_items[ref])
        self.view.select(self._model_key())
        self._render_form()
        self._update_state()

    # --------------------------------------------------------------------------------- parts / editing
    def _attach_target(self) -> str | None:
        """The link a new part should go on: the selected link, or the link of the selected part."""
        d = self.design
        if d is None or self.current is None:
            return None
        if self.current.section == "links":
            return d.name_of(self.current)
        if self.current.section in ("sensors", "actuators"):
            return d.get(self.current).get("parent-link") or None
        return None

    def add_part(self, bt: vs.BlockType, parent_link: str | None = None, *, use_selection: bool = True) -> vd.BlockRef | None:
        """Put a part on the vehicle: on `parent_link`, else (when `use_selection`) on the selected link or the link of the
        selected part, else on the first link."""
        d = self.design
        if d is None:
            messagebox.showinfo("MRRSimulator", "Choose or create a design first.", parent=self)
            return None
        try:
            if parent_link is None and use_selection:
                parent_link = self._attach_target()
            ref = d.add_block(bt, parent_link=parent_link)
        except vd.DesignError as exc:
            messagebox.showwarning("MRRSimulator", str(exc), parent=self)
            return None
        self.current = ref
        self._refresh_all()
        self.select_block(ref)
        return ref

    def drop_part(self, bt: vs.BlockType, target_item: str | None) -> vd.BlockRef | None:
        """A part dropped on the vehicle tree: onto a link (or a part on one) it is attached to that link."""
        link = None
        ref = self._block_items.get(target_item) if target_item else None
        if ref is not None and self.design is not None:
            if ref.section == "links":
                link = self.design.name_of(ref)
            elif ref.section in ("sensors", "actuators"):
                link = self.design.get(ref).get("parent-link") or None
        return self.add_part(bt, parent_link=link, use_selection=False)  # a drop has its own target, not the selection

    def drop_part_on_view(self, bt: vs.BlockType, x: float, y: float) -> vd.BlockRef | None:
        """A part dropped on the 3D view at its point (x, y): onto a link, or a part on one, it goes on that link."""
        key = self.view.part_at(x, y)
        target = self._ref_items.get(vd.BlockRef(*key)) if key is not None else None
        return self.drop_part(bt, target)

    def remove_selected(self) -> None:
        """Remove the selected block, after asking (and saying what uses it)."""
        d, ref = self.design, self.current
        if d is None or ref is None or ref.single:
            return
        users = d.references_to(ref)
        text = f"Remove {d.label(ref)}?"
        if users:
            text += "\n\n" + ("These use it and will be left unattached or lose it: " + ", ".join(users[:6])
                              + (" and more" if len(users) > 6 else "") + ".")
        if not messagebox.askyesno("MRRSimulator", text, parent=self):
            return
        try:
            d.remove_block(ref)
        except vd.DesignError as exc:
            messagebox.showwarning("MRRSimulator", str(exc), parent=self)
            return
        self.current = vd.BlockRef("vehicle")
        self._refresh_all()

    def duplicate_selected(self) -> None:
        """Put a copy of the selected block right after it."""
        d, ref = self.design, self.current
        if d is None or ref is None or ref.single:
            return
        try:
            new = d.duplicate_block(ref)
        except vd.DesignError as exc:
            messagebox.showwarning("MRRSimulator", str(exc), parent=self)
            return
        self.current = new
        self._refresh_all()

    def move_selected(self, delta: int) -> None:
        """Move the selected block up (-1) or down (1) in its list."""
        d, ref = self.design, self.current
        if d is None or ref is None or ref.single:
            return
        self.current = d.move_block(ref, delta)
        self._refresh_all()

    def undo(self) -> None:
        """Undo the last change of the design."""
        if self.design is not None and self.design.can_undo and not self.design.provided:
            self.design.undo()
            self._after_history()

    def redo(self) -> None:
        """Redo the change that was undone last."""
        if self.design is not None and self.design.can_redo and not self.design.provided:
            self.design.redo()
            self._after_history()

    def _after_history(self) -> None:
        """After undo or redo: keep a valid selection and redraw."""
        self._keep_current_valid()
        self._refresh_all()

    def _keep_current_valid(self) -> None:
        """After the whole design changed (undo, redo): the selected block, if it is still there, else the vehicle."""
        d = self.design
        assert d is not None
        if self.current is None or (not self.current.single and self.current.index >= d.count(self.current.section)):
            self.current = vd.BlockRef("vehicle")

    # ---------------------------------------------------------------------------------- drag and drop
    def _drag_part(self, bt: vs.BlockType, event: tk.Event, phase: str) -> None:
        """A part tile pressed ("start"), dragged ("move") or let go ("end"): while dragging, a label with the part's
        name follows the pointer; dropped on the vehicle tree or the 3D view, the part is added there."""
        if phase == "start":
            self._drag = bt
            return
        if self._drag is None:
            return
        if phase == "move":
            if self._ghost is None:
                self._ghost = tk.Label(self, text=bt.title, relief="solid", borderwidth=1, bg=colors.DRAG_GHOST,
                                       padx=self.px(6))
            self._ghost.place(x=event.x_root - self.winfo_rootx() + self.px(8),
                              y=event.y_root - self.winfo_rooty() + self.px(8))
            self._ghost.lift()
            return
        self._drag = None
        if self._ghost is None:
            return  # pressed and let go without moving: not a drop
        self._ghost.destroy()
        self._ghost = None
        over = self.winfo_containing(event.x_root, event.y_root)
        if over is self.vehicle_tree:
            y = event.y_root - self.vehicle_tree.winfo_rooty()
            self.drop_part(bt, self.vehicle_tree.identify_row(y) or None)
        elif over is self.view:
            self.drop_part_on_view(bt, event.x_root - self.view.winfo_rootx(), event.y_root - self.view.winfo_rooty())

    # ------------------------------------------------------------------------------------- the form
    def _render_form(self) -> None:
        """Rebuild the settings form for the selected block: from its top for another block, where it was for the same
        one (an edit redraws it)."""
        shown = (self.design, self.current)
        first = self.form_canvas.yview()[0] if shown == self._form_of else 0.0
        if shown != self._form_of:
            self._collapsed.clear()
        self._form_of = shown
        for child in self.form_inner.winfo_children():
            child.destroy()
        self.fields.clear()
        self.map_editors.clear()
        self.categories.clear()
        self._form_note = None
        self.help_label.configure(text="")
        d, ref = self.design, self.current
        if d is None or ref is None:
            self.form_title.configure(text="")
            tk.Label(self.form_inner, text="Choose a design on the left, then pick a part of the vehicle to edit its settings.",
                     justify="left", anchor="w", fg=colors.MUTED, wraplength=self.px(380)).grid(row=0, column=0, columnspan=3, sticky="w")
            return
        bt = d.block_type(ref)
        obj = d.get(ref)
        self.form_title.configure(text=d.label(ref) if bt else f"{d.label(ref)} (unknown type)")
        if bt is None:
            tk.Label(self.form_inner, text="This part has a type the settings catalog does not know: it is kept as it is in the file.",
                     justify="left", anchor="w", fg=colors.WARNING, wraplength=self.px(380)).grid(row=0, column=0, columnspan=3, sticky="w")
            return
        self._form_note = tk.Label(self.form_inner, text=bt.help, justify="left", anchor="w", fg=colors.MUTED,
                                   wraplength=max(self.px(200), self.form_canvas.winfo_width() - self.px(24)))
        self._form_note.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, self.px(8)))
        grouped = vs.categories(bt)
        placed = {key for _title, keys in grouped for key in keys}
        row = self._form(self.form_inner, bt.settings, obj, (), 1, bt, [s.key for s in bt.settings if s.key not in placed])
        for title, keys in grouped:
            row = self._category(self.form_inner, title, keys, obj, row, bt)
        self._unknown_settings(self.form_inner, obj, bt, row)
        self.update_idletasks()
        self.form_canvas.yview_moveto(first)

    def _read_only(self) -> bool:
        """Is what is shown a provided vehicle (or nothing), which cannot be changed?"""
        return self.design is None or self.design.provided

    def _form(self, parent: tk.Misc, settings: tuple[vs.Setting, ...], obj: dict, path: tuple, row: int,
              bt: vs.BlockType | None, keys: list[str] | tuple[str, ...] | None = None) -> int:
        """The form rows of these settings (only those that apply to `obj`, and only `keys`, in that order, when
        given); returns the next free row."""
        for s in self._shown(settings, obj, keys):
            row = self._setting(parent, s, obj, path, row, settings, bt)
        return row

    @staticmethod
    def _shown(settings: tuple[vs.Setting, ...], obj: dict, keys=None) -> list[vs.Setting]:
        """The settings that have a row in the form for `obj` (all, or those of `keys` in that order)."""
        chosen = settings if keys is None else [s for key in keys for s in settings if s.key == key]
        return [s for s in chosen if not (s.when and not vd.sibling_in(s.when, obj, settings))
                and not (s.ignored and not any(k in obj for k in (s.key, *s.aliases)))]

    def _category(self, parent: tk.Misc, title: str, keys: tuple[str, ...], obj: dict, row: int, bt: vs.BlockType) -> int:
        """A collapsible heading over some of the block's settings; returns the next free row."""
        shown = self._shown(bt.settings, obj, keys)
        if not shown:
            return row
        merged = shown[0] if len(keys) == 1 and shown[0].kind == vs.GROUP else None  # its one group: no second heading
        collapsed = title in self._collapsed
        head = ttk.Frame(parent, cursor="hand2")
        head.grid(row=row, column=0, columnspan=3, sticky="ew", pady=(self.px(10), self.px(2)))
        head.columnconfigure(1, weight=1)
        arrow = ttk.Label(head, text="\u25b8" if collapsed else "\u25be", font=self.app.font_category, cursor="hand2")
        arrow.grid(row=0, column=0, padx=(0, self.px(4)))
        name = ttk.Label(head, text=title + ("*" if merged and merged.required else ""), font=self.app.font_category, cursor="hand2")
        name.grid(row=0, column=1, sticky="w")
        line = tk.Frame(head, height=self.px(1), background=colors.BORDER, cursor="hand2")
        line.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(self.px(2), 0))
        for widget in (head, arrow, name, line):
            widget.bind("<Button-1>", lambda _e: self._toggle_category(title))
        self.categories[title] = head
        if collapsed:
            return row + 1
        body = ttk.Frame(parent, padding=(self.px(12), 0, 0, 0))
        body.grid(row=row + 1, column=0, columnspan=3, sticky="ew")
        body.columnconfigure(1, weight=1)
        if merged is None:
            self._form(body, bt.settings, obj, (), 0, bt, keys)
        else:
            self._group_rows(body, merged, obj, (), bt)
        return row + 2

    def _toggle_category(self, title: str) -> None:
        """Collapse or open a category of the form (until another part is shown)."""
        self._collapsed ^= {title}
        self._render_form()

    def _setting(self, parent: tk.Misc, s: vs.Setting, obj: dict, path: tuple, row: int, siblings: tuple[vs.Setting, ...],
                 bt: vs.BlockType | None) -> int:
        """The form row of one setting: a group, a table, a name = value editor or a field. Returns the next free
        row."""
        key = next((k for k in (s.key, *s.aliases) if k in obj), s.key)
        value = obj.get(key)
        where = path + (key,)
        if s.kind == vs.GROUP:
            self._group_rows(self._section(parent, s.title + ("*" if s.required else ""), row, s), s, obj, path, bt)
            return row + 2
        if s.kind == vs.TABLE:
            return self._table(parent, s, value if isinstance(value, list) else [], where, row, bt)
        text = s.title + ("*" if s.required else "") + (f" ({s.unit})" if s.unit else "")
        label = ttk.Label(parent, text=text, wraplength=self.px(190), justify="left")
        label.grid(row=row, column=0, sticky="w", padx=(0, self.px(8)), pady=self.px(1))
        var = tk.StringVar()
        if s.kind == vs.MAP:
            self._map_editor(parent, s, value if isinstance(value, dict) else {}, where, row)
            self._bind_help(label, s)
            return row + 1
        present = key in obj
        default = vd.format_value(s, s.default)
        if s.kind == vs.LIST:
            var.set(", ".join(value) if isinstance(value, list) else default)
        else:
            var.set(vd.format_value(s, value) if present else default)
        hint = "" if default or s.required else "optional"
        choices = self._choices(s, hint)
        if choices is not None:
            if not present and not default:
                var.set(choices[0])  # the setting is left out of the file
            widget = ttk.Combobox(parent, textvariable=var, values=choices, width=max(14, min(28, max(len(c) for c in choices) + 2)),
                                  state="readonly" if not self._read_only() else "disabled")
            widget.bind("<<ComboboxSelected>>", lambda _e, p=where, st=s, v=var: self._commit(p, st, v.get()))
            self._wheel_scrolls(widget)
        else:
            widget = ttk.Entry(parent, textvariable=var, width=14, state="normal" if not self._read_only() and not s.managed else "disabled")
            self._hint_overlay(widget, var, hint)
            for sequence in ("<Return>", "<FocusOut>"):
                widget.bind(sequence, lambda _e, p=where, st=s, v=var: self._commit(p, st, v.get()))
        widget.grid(row=row, column=1, sticky="ew", pady=self.px(1))
        if s.managed:
            ttk.Label(parent, text="set by the launcher", foreground=colors.MUTED).grid(row=row, column=2, sticky="w", padx=(self.px(8), 0))
        for w in (label, widget):
            self._bind_help(w, s)
        field = Field(where, s, var, widget, label)
        self.fields[where] = field
        self._mark(field)
        return row + 1

    def _group_rows(self, frame: tk.Misc, s: vs.Setting, obj: dict, path: tuple, bt: vs.BlockType | None) -> None:
        """The rows of a group's settings, in `frame`."""
        key = next((k for k in (s.key, *s.aliases) if k in obj), s.key)
        value = obj.get(key)
        self._form(frame, s.children, value if isinstance(value, dict) else {}, path + (key,), 0, bt)
        if s.ignored:
            tk.Label(frame, text=f"Ignored by the simulator: {s.ignored}", fg=colors.WARNING, anchor="w").grid(columnspan=3, sticky="w")

    def _section(self, parent: tk.Misc, title: str, row: int, s: vs.Setting | None = None,
                 muted: bool = False) -> ttk.Frame:
        """A heading over indented rows (no box around them); returns the frame the rows go in."""
        heading = ttk.Label(parent, text=title, font=self.app.font_bold, foreground=colors.MUTED if muted else "")
        heading.grid(row=row, column=0, columnspan=3, sticky="w", pady=(self.px(6), self.px(1)))
        if s is not None:
            self._bind_help(heading, s)
        body = ttk.Frame(parent, padding=(self.px(12), 0, 0, 0))
        body.grid(row=row + 1, column=0, columnspan=3, sticky="ew")
        body.columnconfigure(1, weight=1)
        return body

    def _wheel_scrolls(self, widget: tk.Misc) -> None:
        """The scroll wheel over a dropdown of the form scrolls the form; it never changes the dropdown's value (that
        edited the design while scrolling past it)."""
        widget.bind("<MouseWheel>", lambda e: (self._wheel(e), "break")[1])

    def _hint_overlay(self, entry: tk.Misc, var: tk.StringVar, text: str) -> None:
        """Gray text inside an empty, unfocused entry (the variable itself stays empty)."""
        if not text:
            return
        overlay = tk.Label(entry, text=text, fg=colors.PLACEHOLDER, bg=colors.SURFACE, font=self.app.font, anchor="w", cursor="xterm",
                           borderwidth=0, padx=0)

        def update(*_args) -> None:
            if var.get() or entry.focus_get() is entry:
                overlay.place_forget()
            else:
                # where the entry draws its own text, so the hint lines up with typed values
                overlay.place(x=entry.bbox(0)[0], y=self.px(2), relheight=0.85)

        var.trace_add("write", update)
        entry.bind("<Configure>", update, add="+")
        entry.bind("<FocusIn>", update, add="+")
        entry.bind("<FocusOut>", update, add="+")
        overlay.bind("<Button-1>", lambda _e: entry.focus_set())
        update()

    def _choices(self, s: vs.Setting, hint: str = "") -> list[str] | None:
        """The values of a drop-down for this setting, or None for a text field. Without a default, the first value
        leaves the setting out; with one, picking the default does."""
        first = [] if vd.format_value(s, s.default) else [f"({hint})" if hint else ""]
        if s.kind == vs.ENUM:
            return first + [vd.format_value(s, v) for v in s.choice_values()]
        if s.kind == vs.BOOL:
            return first + ["true", "false"]
        d = self.design
        if d is not None and s.kind == vs.LINKREF:
            return first + d.names("links")
        if d is not None and s.kind == vs.ACTREF:
            return first + d.names("actuators")
        return None

    def _bind_help(self, widget: tk.Misc, s: vs.Setting) -> None:
        """Show the setting's help below the form when the pointer or the focus is on `widget`."""
        text = self._help_text(s)
        widget.bind("<Enter>", lambda _e: self.help_label.configure(text=text), add="+")
        widget.bind("<FocusIn>", lambda _e: self.help_label.configure(text=text), add="+")

    @staticmethod
    def _help_text(s: vs.Setting) -> str:
        """The help of a setting: its title and key, its help, and the facts (unit, range, default ...)."""
        parts = [f"{s.title}  ({s.key})"]
        if s.help:
            parts.append(s.help)
        facts = []
        if s.unit:
            facts.append(f"unit: {s.unit}")
        if s.minimum is not None or s.maximum is not None:
            facts.append(f"range: {'' if s.minimum is None else f'{s.minimum:g}'} to {'' if s.maximum is None else f'{s.maximum:g}'}")
        if s.default is not None and s.kind not in (vs.GROUP, vs.TABLE):
            facts.append(f"default: {vd.format_value(s, s.default)}")
        if s.required:
            facts.append("required")
        if s.aliases:
            facts.append("also accepted as: " + ", ".join(s.aliases))
        if s.legacy:
            facts.append("not read by the simulator: " + ", ".join(s.legacy))
        if s.managed:
            facts.append(s.managed)
        if s.note:
            facts.append(s.note)
        if facts:
            parts.append(" | ".join(facts))
        return "\n".join(parts)

    def _mark(self, field: Field) -> None:
        """Color a setting's label red when the last validation found an error about it."""
        bad = self.current is not None and (self.current, field.path) in self._error_paths
        field.label.configure(foreground=colors.ERROR if bad else "")

    # -- tables, maps, unknown keys
    def _table(self, parent: tk.Misc, s: vs.Setting, rows: list, where: tuple, row: int, bt: vs.BlockType | None) -> int:
        """The form of a table setting: each row under its own heading, with a Remove button, then an Add button."""
        frame = self._section(parent, s.title + ("*" if s.required else ""), row, s)
        frame.columnconfigure(0, weight=1)
        state = "disabled" if self._read_only() else "normal"
        for i, item in enumerate(rows):
            sub = self._section(frame, f"{self._singular(s.title)} {i + 1}", 2 * i, muted=True)
            self._form(sub, s.children, item if isinstance(item, dict) else {}, where + (i,), 0, bt)
            remove = ttk.Button(sub, text="Remove this entry", command=lambda idx=i, w=where: self._remove_row(w, idx),
                                state=state, style="Small.TButton")
            remove.grid(row=999, column=0, columnspan=3, sticky="w", pady=(self.px(2), 0))
        add = ttk.Button(frame, text=f"Add {self._singular(s.title).lower()}", style="Small.TButton",
                         command=lambda st=s, w=where: self._add_row(st, w), state=state)
        add.grid(row=2 * len(rows), column=0, sticky="w", pady=(self.px(4), 0))
        return row + 2

    @staticmethod
    def _singular(title: str) -> str:
        """A table's title as the name of one of its rows (Captures -> Capture)."""
        return title[:-1] if title.endswith("s") and not title.endswith("ss") else title

    def _add_row(self, s: vs.Setting, where: tuple) -> None:
        """Add a row to a table setting."""
        d, ref = self.design, self.current
        if d is None or ref is None:
            return
        try:
            d.append_row(ref, where, row_template(s))
        except vd.DesignError as exc:
            messagebox.showwarning("MRRSimulator", str(exc), parent=self)
            return
        self._after_edit(structural=True)

    def _remove_row(self, where: tuple, index: int) -> None:
        """Remove a row of a table setting."""
        d, ref = self.design, self.current
        if d is None or ref is None:
            return
        d.remove_value(ref, where + (index,))
        self._after_edit(structural=True)

    def _map_editor(self, parent: tk.Misc, s: vs.Setting, values: dict, where: tuple, row: int) -> tk.Text:
        """A multi-line editor of a name = number setting, with a picker of the names the simulator knows."""
        frame = ttk.Frame(parent)
        frame.grid(row=row, column=1, columnspan=2, sticky="ew", pady=self.px(3))
        frame.columnconfigure(0, weight=1)
        text = tk.Text(frame, height=min(8, max(3, len(values) + 1)), width=28, font=("Consolas", 9), wrap="none")
        text.grid(row=0, column=0, sticky="ew")
        text.insert("1.0", "\n".join(f"{k} = {v}" for k, v in values.items()))
        if self._read_only():
            text.configure(state="disabled")
        names = [n for n, _ in s.catalog]
        if names and not self._read_only():
            picker = ttk.Combobox(frame, values=names, state="readonly", width=24)
            picker.grid(row=1, column=0, sticky="w", pady=(self.px(4), 0))
            picker.set("Add a known parameter...")
            self._wheel_scrolls(picker)

            def add(_e=None) -> None:
                name = picker.get()
                if name in names and f"{name} =" not in text.get("1.0", "end"):
                    text.insert("end", ("" if text.get("1.0", "end").strip() == "" else "\n") + f"{name} = 0")
                    commit()
                picker.set("Add a known parameter...")
            picker.bind("<<ComboboxSelected>>", add)

        def commit(_e=None) -> None:
            parsed: dict = {}
            for line in text.get("1.0", "end").splitlines():
                if not line.strip():
                    continue
                name, _, raw = line.partition("=")
                try:
                    parsed[name.strip()] = vd.parse_number(raw, name.strip())
                except vd.DesignError as exc:
                    messagebox.showwarning("MRRSimulator", f"{line.strip()}: {exc}", parent=self)
                    return
                if parsed[name.strip()] is None:
                    parsed.pop(name.strip())
            d, ref = self.design, self.current
            if d is None or ref is None:
                return
            if parsed != values:
                d.set_value(ref, where, parsed or None)
                self._after_edit(structural=False)
        text.bind("<FocusOut>", commit)
        self.map_editors[where] = text
        return text

    def _unknown_settings(self, parent: tk.Misc, obj: dict, bt: vs.BlockType, row: int) -> None:
        """Keys in the file that the catalog does not list (including spellings the simulator does not read)."""
        skip = {"type"} | (set(vd.STRUCTURE) if bt.section == "vehicle" else set())
        known = vs.known_keys(bt) | {s.key for s in bt.settings}
        legacy = {old: s for s in bt.settings for old in s.legacy}
        extra = [k for k in obj if k not in known and k not in skip and not k.startswith("$")]
        if not extra:
            return
        frame = self._section(parent, "Other settings in this file", row)
        for i, key in enumerate(extra):
            hint = f"the simulator reads '{legacy[key].key}' instead" if key in legacy else "not a known setting (kept as it is)"
            ttk.Label(frame, text=key).grid(row=i, column=0, sticky="w", padx=(0, self.px(8)))
            var = tk.StringVar(value=json.dumps(obj[key]))
            entry = ttk.Entry(frame, textvariable=var, state="disabled" if self._read_only() else "normal")
            entry.grid(row=i, column=1, sticky="ew")
            ttk.Label(frame, text=hint, foreground=colors.WARNING if key in legacy else colors.MUTED).grid(row=i, column=2, padx=(self.px(8), 0))
            entry.bind("<Return>", lambda _e, k=key, v=var: self._commit_unknown(k, v.get()))
            entry.bind("<FocusOut>", lambda _e, k=key, v=var: self._commit_unknown(k, v.get()))

    def _commit_unknown(self, key: str, text: str) -> None:
        """A setting the catalog does not know, edited as JSON."""
        d, ref = self.design, self.current
        if d is None or ref is None:
            return
        try:
            value = json.loads(text)
        except ValueError:
            messagebox.showwarning("MRRSimulator", f"{key}: not valid JSON.", parent=self)
            self._render_form()
            return
        if d.get(ref).get(key) != value:
            d.set_value(ref, (key,), value)
            self._after_edit(structural=False)

    # ------------------------------------------------------------------------------------- committing
    def commit_field(self, path: tuple, text: str) -> bool:
        """What typing `text` into the field at `path` and pressing Enter does (also used by the tests)."""
        field = self.fields.get(path)
        if field is None:
            raise KeyError(path)
        field.var.set(text)
        return self._commit(path, field.setting, text)

    def _commit(self, path: tuple, s: vs.Setting, text: str) -> bool:
        """Store what was typed or picked for the setting at `path`; renaming a part renames what refers to it. False
        when it was refused."""
        d, ref = self.design, self.current
        if d is None or ref is None or d.provided or self._building:
            return False
        try:
            if text == "(optional)":
                text = ""
            if s.kind == vs.LIST:
                items = [t.strip() for t in text.split(",") if t.strip()]
                value = items or None
            else:
                value = vd.parse_value(s, text)
            current = d.get_value(ref, path)
            if value is not None and value == s.default and value != current:
                value = None  # a default is left out of the file, as the simulator uses it anyway
            default = vd.format_value(s, s.default)
            if value is None and default and path in self.fields:
                self.fields[path].var.set(default)  # an emptied field shows the default again
            if value == current and type(value) is type(current):
                return True
            if path == (vs.name_key(ref.section),) and not ref.single and value is not None:  # the part's name
                d.rename_block(ref, str(value))
            else:
                d.set_value(ref, path, value)
        except vd.DesignError as exc:
            messagebox.showwarning("MRRSimulator", str(exc), parent=self)
            self._render_form()
            return False
        controls = any(x.when and x.when[0] == s.key for x in self._siblings_of(path)) or s.kind == vs.ENUM
        self._after_edit(structural=controls or s.key in ("type",))
        return True

    def _siblings_of(self, path: tuple) -> tuple[vs.Setting, ...]:
        """The settings beside the one at `path` (those of the same group or table row)."""
        d, ref = self.design, self.current
        if d is None or ref is None:
            return ()
        bt = d.block_type(ref)
        if bt is None:
            return ()
        settings = bt.settings
        for step in path[:-1]:
            if isinstance(step, int):
                continue
            nxt = next((x for x in settings if x.key == step or step in x.aliases), None)
            if nxt is None:
                return ()
            settings = nxt.children
        return settings

    def _after_edit(self, structural: bool) -> None:
        """After an edit: validate once, then redraw the tree, the problems, the buttons and (when the edit changes
        which settings apply) the form."""
        self._validate()
        self._refresh_tree()
        self._show_model()
        if structural:
            self._render_form()
        else:
            for field in self.fields.values():
                self._mark(field)
        self._refresh_side()
        self._update_state()

    # ---------------------------------------------------------------------------------------- problems
    def _refresh_side(self) -> None:
        """Fill the Problems list from the last validation of the design."""
        self.problems.delete(*self.problems.get_children())
        self._issues.clear()
        if self.design is None:
            return
        order = {"error": 0, "warning": 1, "info": 2}
        found = sorted(self._found, key=lambda i: order[i.level])
        for issue in found:
            item = self.problems.insert("", "end", text=f"{issue.level.upper():8}{issue.message}", tags=(issue.level,))
            self._issues[item] = issue
        if not found:
            self.problems.insert("", "end", text="No problems found.", tags=("info",))

    def _goto_problem(self) -> None:
        """A problem double-clicked: select its block and put the focus on its setting."""
        chosen = self.problems.selection()
        issue = self._issues.get(chosen[0]) if chosen else None
        if issue is not None and issue.ref is not None:
            self.select_block(issue.ref)
            bt = self.design.block_type(issue.ref) if self.design else None
            hidden = [title for title, keys in (vs.categories(bt) if bt else ()) if title in self._collapsed
                      and issue.path and issue.path[0] in keys]
            if hidden:
                self._toggle_category(hidden[0])
            field = self.fields.get(tuple(issue.path))
            if field is not None:
                field.widget.focus_set()

    # ---------------------------------------------------------------------------------------- state
    def _update_state(self) -> None:
        """Turn the buttons on and off, and set the banner, for what is open and selected."""
        d = self.design
        editable = d is not None and not d.provided
        has_block = editable and self.current is not None and not self.current.single

        def enable(button: ttk.Button, on: bool) -> None:
            button.state(["!disabled"] if on else ["disabled"])

        enable(self.duplicate_button, d is not None)
        enable(self.rename_button, editable)
        enable(self.delete_button, editable)
        enable(self.remove_button, bool(has_block))
        enable(self.copy_button, bool(has_block))
        enable(self.up_button, bool(has_block))
        enable(self.down_button, bool(has_block))
        enable(self.undo_button, bool(editable and d.can_undo))
        enable(self.redo_button, bool(editable and d.can_redo))
        enable(self.save_button, bool(editable and d.dirty))
        enable(self.revert_button, bool(editable and d.dirty))
        if d is None:
            self.banner.configure(text="")
        elif d.provided:
            self.banner.configure(text="This is a provided vehicle: it cannot be changed. Press Duplicate... to make your own copy to edit.")
        else:
            why = d.runnable_problem()
            self.banner.configure(text=f"This design cannot be flown by the simulator here: {why}." if why else "")
        if self.banner.cget("text"):
            self.banner.grid()
        else:
            self.banner.grid_remove()
        if d is not None:
            self.vehicle_panel.set_title("Vehicle", f"Vehicle: {d.name}{' *' if d.dirty else ''}")
