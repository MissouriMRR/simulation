"""The Scripts panel (ui/run/scripts_panel.py): the scripts picked from project folders by group, the checklist that
picks them (script_picker.py), the buttons, the right-click menus, renaming and removing, and the examples."""
import json
import shutil
import unittest
from unittest import mock

from mrrsim.ui.run import scripts_panel as panel_module
from mrrsim.ui.run import script_picker as picker_module
from mrrsim.userscripts import projects

from .window_fixture import GUI, NEEDS_GUI, WindowTest


@unittest.skipUnless(GUI, NEEDS_GUI)
class ScriptsPanel(WindowTest):
    def setUp(self):
        super().setUp()
        self.root.deiconify()  # the checklist is a window of its own, over this one
        self.panel = self.app.scripts

    def make_project(self):
        project = self.tmp / "codebase"
        (project / "flight").mkdir(parents=True)
        (project / "mylib").mkdir()
        (project / "mylib" / "__init__.py").write_text("", encoding="utf-8")
        (project / "flight" / "mission.py").write_text(
            '"""Fly the mission."""\nimport mylib\nif __name__ == "__main__":\n    pass\n', encoding="utf-8")
        (project / "main.py").write_text("print(1)\n", encoding="utf-8")
        return project

    def headings(self):
        return [self.panel.tree.item(i, "text") for i in self.panel.tree.get_children()]

    def names_under(self, heading):
        node = next(i for i in self.panel.tree.get_children() if self.panel.tree.item(i, "text") == heading)
        return [self.panel.tree.item(i, "text").strip() for i in self.panel.tree.get_children(node)]

    def picker(self):
        [found] = [w for w in self.root.winfo_children() if isinstance(w, picker_module.ScriptPicker)]
        return found

    def row(self, picker, file):
        return next(r for r in picker.rows if r[0] == file)

    def add(self, project, **ticks):
        """Add from a project: tick each file given as path_without_py="name" (__ for /) and press OK."""
        with mock.patch.object(panel_module.filedialog, "askdirectory", return_value=str(project)):
            self.panel.add_from_project()
        picker = self.picker()
        for file, name in ticks.items():
            _f, ticked, var = self.row(picker, file.replace("__", "/") + ".py")
            ticked.set(True)
            var.set(name)
        picker.ok()
        self.root.update()

    def heading(self, text):
        return next(i for i in self.panel.tree.get_children() if self.panel.tree.item(i, "text") == text)

    def select_heading(self, heading):
        self.panel.tree.selection_set(self.heading(heading))
        self.root.update()

    def menu(self, item):
        """The right-click menu's entries of a row ("" for the empty space) as (label, state)."""
        menu = self.panel.menu_for(item)
        return [(menu.entrycget(i, "label"), menu.entrycget(i, "state"))
                for i in range(menu.index("end") + 1) if menu.type(i) == "command"]

    def right_click(self, item):
        """Right-click the row `item` ("" for the empty space below the rows); returns the menu that opened."""
        tree = self.panel.tree
        self.root.update()
        if item:
            x, y, _w, _h = tree.bbox(item)
        else:
            x, y = 5, tree.winfo_height() - 3
        opened = []
        with mock.patch.object(panel_module.tk.Menu, "tk_popup", lambda menu, *_a: opened.append(menu)):
            tree.event_generate("<Button-3>", x=x + 5, y=y + 3, rootx=tree.winfo_rootx() + x, rooty=tree.winfo_rooty() + y)
        self.root.update()
        return opened[0]

    def test_with_nothing_listed_there_are_the_examples(self):
        self.assertEqual(self.headings(), ["Examples"])
        self.assertIn("takeoff_land.py", [i.name for i in self.panel.infos.values()])

    def test_the_buttons_are_add_script_left_then_install_and_refresh_right(self):
        self.root.update()
        row = self.panel.button_row
        self.assertEqual(self.panel.add_button.cget("text"), "Add Script")
        self.assertEqual(self.panel.install_button.cget("text"), "Install")
        self.assertEqual(self.panel.refresh_button.cget("text"), panel_module.REFRESH)
        add, install, refresh = (self.panel.add_button, self.panel.install_button, self.panel.refresh_box)
        self.assertEqual(add.winfo_x(), 0)
        self.assertLess(add.winfo_x() + add.winfo_width(), install.winfo_x())
        self.assertLess(install.winfo_x() + install.winfo_width(), refresh.winfo_x())
        self.assertEqual(refresh.winfo_x() + refresh.winfo_width(), row.winfo_width())  # at the right edge
        self.assertEqual(refresh.winfo_width(), refresh.winfo_height())                 # square
        self.assertEqual(refresh.winfo_height(), install.winfo_height())
        self.assertEqual([w for w in row.winfo_children() if w not in (add, install, refresh)], [])

    def test_buttons_that_do_not_fit_go_refresh_first_then_install_then_add_script(self):
        add, install, refresh = (self.panel.add_button, self.panel.install_button, self.panel.refresh_box)
        gap = self.app.px(6)
        widths = [w.winfo_reqwidth() for w in (add, install, refresh)]
        for width, shown in ((sum(widths) + 2 * gap, [add, install, refresh]),
                             (sum(widths) + 2 * gap - 1, [add, install]),
                             (widths[0] + widths[1] + gap - 1, [add]),
                             (widths[0] - 1, [])):
            self.panel.fit_buttons(width)
            self.assertEqual([w for w in (add, install, refresh) if w.winfo_manager()], shown, width)

    def test_refresh_reads_the_list_again(self):
        project = self.make_project()
        projects.save([projects.Group("codebase", project, [projects.Picked("Start", "main.py")])])
        self.panel.refresh_button.invoke()
        self.assertEqual(self.headings(), ["codebase", "Examples"])

    def test_the_scroll_bar_shows_only_while_the_list_does_not_fit(self):
        self.root.update()
        self.assertEqual(self.panel.scrollbar.winfo_manager(), "")
        project = self.make_project()
        for n in range(40):
            (project / f"s{n}.py").write_text("print(1)\n", encoding="utf-8")
        projects.save([projects.Group("codebase", project, [projects.Picked(f"s{n}", f"s{n}.py") for n in range(40)])])
        self.panel.refresh()
        self.root.update()
        self.assertEqual(self.panel.scrollbar.winfo_manager(), "grid")
        projects.save([])
        self.panel.refresh()
        self.root.update()
        self.assertEqual(self.panel.scrollbar.winfo_manager(), "")

    def test_a_group_and_its_scripts_can_be_renamed_edited_and_removed_from_their_menu(self):
        self.add(self.make_project(), main="Start")
        entries = [("Rename", "normal"), ("Edit", "normal"), ("Remove", "normal")]
        self.assertEqual(self.menu(self.heading("codebase")), entries)
        script = self.panel.tree.get_children(self.heading("codebase"))[0]
        self.assertEqual(self.menu(script), entries)

    def test_an_examples_menu_is_grayed_out(self):
        greyed = [("Rename", "disabled"), ("Edit", "disabled"), ("Remove", "disabled")]
        examples = self.heading("Examples")
        self.assertEqual(self.menu(examples), greyed)
        self.assertEqual(self.menu(self.panel.tree.get_children(examples)[0]), greyed)

    def test_right_clicking_a_row_selects_it_and_its_menu_acts_on_it(self):
        self.add(self.make_project(), main="Start", flight__mission="Fly")
        fly = self.panel.tree.get_children(self.heading("codebase"))[1]
        menu = self.right_click(fly)
        self.assertEqual(self.panel.tree.selection(), (fly,))
        self.assertEqual(self.app.run_settings.title_label.cget("text"), "Fly")
        with mock.patch.object(panel_module.simpledialog, "askstring", return_value="Land"):
            menu.invoke(0)  # Rename
        self.assertEqual(self.names_under("codebase"), ["Start", "Land"])

    def test_the_empty_space_offers_add_script_and_refresh_and_keeps_the_selection(self):
        self.select("takeoff_land.py")
        menu = self.right_click("")
        self.assertEqual(self.panel.selected().name, "takeoff_land.py")
        self.assertEqual([menu.entrycget(i, "label") for i in range(menu.index("end") + 1)], ["Add Script", "Refresh"])
        with mock.patch.object(panel_module.filedialog, "askdirectory", return_value="") as ask:
            menu.invoke(0)
        ask.assert_called_once()

    def test_every_row_of_the_script_list_has_room_for_its_text(self):
        from tkinter import font as tkfont

        style_height = int(self.panel.tree.winfo_toplevel().tk.call("ttk::style", "lookup", "Treeview", "-rowheight") or 0)
        self.assertGreaterEqual(style_height, tkfont.nametofont("TkDefaultFont").metrics("linespace") + 12)

    def test_the_checklist_offers_the_runnable_files_named_after_them(self):
        project = self.make_project()
        with mock.patch.object(panel_module.filedialog, "askdirectory", return_value=str(project)):
            self.panel.add_from_project()
        picker = self.picker()
        self.assertEqual([(f, t.get(), n.get()) for f, t, n in picker.rows],
                         [("main.py", False, "main"), ("flight/mission.py", False, "mission")])
        self.assertEqual(picker.group_name.get(), "codebase")
        picker.destroy()

    def test_ticked_files_are_listed_under_their_names_and_run_with_the_whole_folder(self):
        project = self.make_project()
        self.add(project, flight__mission="Fly it")
        self.assertEqual(self.headings(), ["codebase", "Examples"])
        self.assertEqual(self.names_under("codebase"), ["Fly it"])
        self.assertEqual(self.panel.selected().name, "Fly it")  # the new script is picked
        settings = self.app.run_settings
        self.assertEqual(settings.title_label.cget("text"), "Fly it")
        self.assertIn("Fly the mission", settings.details.cget("text"))
        self.assertTrue(settings.notes.cget("text").splitlines()[-1].startswith("Project folder: "))
        self.assertEqual(projects.load(), [projects.Group("codebase", project, [projects.Picked("Fly it", "flight/mission.py")])])
        started = []
        with mock.patch.object(self.app.controller, "_start", side_effect=started.append):
            self.app.controller.run()
        command = started[0]
        self.assertEqual(command[command.index("--project") + 1], str(project))
        self.assertEqual(command[command.index("run") + 1], str(project / "flight" / "mission.py"))
        self.app.controller.set_idle("Ready")

    def test_the_checklist_refuses_nothing_ticked_a_missing_name_and_a_name_twice(self):
        project = self.make_project()
        with mock.patch.object(panel_module.filedialog, "askdirectory", return_value=str(project)):
            self.panel.add_from_project()
        picker = self.picker()
        main, mission = self.row(picker, "main.py"), self.row(picker, "flight/mission.py")
        cases = [("Tick at least one file", lambda: None),
                 ("Give every ticked file a name", lambda: (main[1].set(True), main[2].set("  "))),
                 ("the same name: fly", lambda: (main[2].set("fly"), mission[1].set(True), mission[2].set("fly"))),
                 ("Give the group a name", lambda: picker.group_name.set(""))]
        for message, change in cases:
            change()
            with mock.patch.object(picker_module.messagebox, "showerror") as error:
                picker.ok()
            self.assertIn(message, error.call_args.args[1])
        self.assertTrue(picker.winfo_exists())
        self.assertEqual(projects.load(), [])
        picker.destroy()

    def test_editing_a_group_ticks_what_it_has_and_changes_it(self):
        project = self.make_project()
        self.add(project, main="Start")
        self.select_heading("codebase")
        self.panel.edit_group()
        picker = self.picker()
        self.assertEqual([(f, t.get(), n.get()) for f, t, n in picker.rows],
                         [("main.py", True, "Start"), ("flight/mission.py", False, "mission")])
        self.row(picker, "main.py")[1].set(False)
        self.row(picker, "flight/mission.py")[1].set(True)
        picker.group_name.set("Team code")
        picker.ok()
        self.root.update()
        self.assertEqual(self.headings(), ["Team code", "Examples"])
        self.assertEqual(self.names_under("Team code"), ["mission"])

    def test_adding_from_a_listed_project_edits_its_group(self):
        project = self.make_project()
        self.add(project, main="Start")
        self.add(project, flight__mission="Fly")
        self.assertEqual(self.headings(), ["codebase", "Examples"])
        self.assertEqual(self.names_under("codebase"), ["Start", "Fly"])

    def test_scripts_and_groups_can_be_renamed(self):
        project = self.make_project()
        self.add(project, main="Start", flight__mission="Fly")
        with mock.patch.object(panel_module.simpledialog, "askstring", return_value="Takeoff"):
            self.panel.rename()  # the first script just added is selected
        self.assertEqual(self.names_under("codebase"), ["Takeoff", "Fly"])
        with mock.patch.object(panel_module.simpledialog, "askstring", return_value="Fly"), \
                mock.patch.object(panel_module.messagebox, "showerror") as error:
            self.panel.rename()
        self.assertIn("already has a script named", error.call_args.args[1])
        self.select_heading("codebase")
        with mock.patch.object(panel_module.simpledialog, "askstring", return_value="IARC"):
            self.panel.rename()
        self.assertEqual(self.headings(), ["IARC", "Examples"])
        self.assertEqual([g.name for g in projects.load()], ["IARC"])
        self.assertEqual(self.app.run_settings.title_label.cget("text"), "IARC")  # the heading stays selected

    def test_removing_scripts_and_groups_leaves_the_files(self):
        project = self.make_project()
        self.add(project, main="Start", flight__mission="Fly")
        self.panel.remove()  # "Start", the first script just added
        self.assertEqual(self.names_under("codebase"), ["Fly"])
        self.select_heading("codebase")
        with mock.patch.object(panel_module.messagebox, "askyesno", return_value=False):
            self.panel.remove()
        self.assertEqual(len(projects.load()), 1)
        with mock.patch.object(panel_module.messagebox, "askyesno", return_value=True):
            self.panel.remove()
        self.assertEqual(projects.load(), [])
        self.assertEqual(self.headings(), ["Examples"])
        self.assertTrue((project / "flight" / "mission.py").is_file())  # the student's files are never touched

    def test_removing_the_last_script_of_a_group_removes_the_group(self):
        project = self.make_project()
        self.add(project, main="Start")
        self.panel.remove()
        self.assertEqual(projects.load(), [])
        self.assertEqual(self.headings(), ["Examples"])

    def test_a_moved_file_or_folder_is_flagged(self):
        project = self.make_project()
        self.add(project, main="Start", flight__mission="Fly")
        (project / "main.py").unlink()
        self.panel.refresh()
        self.assertEqual(self.names_under("codebase"), ["Start (file not found)", "Fly"])
        shutil.rmtree(project)
        self.panel.refresh()
        self.assertEqual(self.headings(), ["codebase (folder not found)", "Examples"])
        self.select_heading("codebase (folder not found)")
        self.assertIn("This folder was not found", self.app.run_settings.notes.cget("text"))
        self.assertEqual(self.menu(self.heading("codebase (folder not found)")),
                         [("Rename", "normal"), ("Edit", "disabled"), ("Remove", "normal")])

    def test_project_folders_of_earlier_versions_are_listed(self):
        project = self.make_project()
        self.workdir.mkdir(parents=True, exist_ok=True)
        (self.workdir / "projects.json").write_text(json.dumps({"projects": [str(project)]}), encoding="utf-8")
        self.panel.refresh()
        self.assertEqual(self.headings(), ["codebase", "Examples"])
        self.assertEqual(self.names_under("codebase"), ["main", "mission"])

    def test_a_list_that_cannot_be_saved_says_so(self):
        project = self.make_project()
        with mock.patch.object(panel_module.projects, "save", side_effect=OSError("disk is full")), \
                mock.patch.object(panel_module.messagebox, "showerror") as error:
            self.add(project, main="Start")
        self.assertIn("disk is full", error.call_args.args[1])


if __name__ == "__main__":
    unittest.main()
