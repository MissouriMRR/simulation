"""The Scripts panel (ui/run/scripts_panel.py): the script list, project folders, copying examples."""
import shutil
import unittest
from pathlib import Path
from unittest import mock

from mrrsim.ui.run import scripts_panel as panel_module
from mrrsim.userscripts import projects, scripts

from .window_fixture import GUI, NEEDS_GUI, WindowTest


@unittest.skipUnless(GUI, NEEDS_GUI)
class ScriptsPanel(WindowTest):
    def setUp(self):
        super().setUp()
        self.panel = self.app.scripts

    def make_project(self):
        project = self.tmp / "codebase"
        (project / "flight").mkdir(parents=True)
        (project / "mylib").mkdir()
        (project / "mylib" / "__init__.py").write_text("", encoding="utf-8")
        (project / "flight" / "mission.py").write_text(
            '"""Fly the mission."""\nimport mylib\nif __name__ == "__main__":\n    pass\n', encoding="utf-8")
        return project

    def test_lists_examples_and_a_hint_for_my_scripts(self):
        self.assertIn("takeoff_land.py", [i.name for i in self.panel.infos.values()])
        groups = [self.panel.tree.item(i, "text") for i in self.panel.tree.get_children()]
        self.assertEqual(groups, ["My scripts", "Examples"])

    def test_every_row_of_the_script_list_has_room_for_its_text(self):
        from tkinter import font as tkfont

        style_height = int(self.panel.tree.winfo_toplevel().tk.call("ttk::style", "lookup", "Treeview", "-rowheight") or 0)
        self.assertGreaterEqual(style_height, tkfont.nametofont("TkDefaultFont").metrics("linespace") + 12)

    def test_a_project_folder_lists_its_files_and_runs_them_with_the_whole_folder(self):
        project = self.make_project()
        with mock.patch.object(panel_module.filedialog, "askdirectory", return_value=str(project)):
            self.panel.add_project()
        headings = [self.panel.tree.item(i, "text") for i in self.panel.tree.get_children()]
        self.assertEqual(headings, ["My scripts", "Project: codebase", "Examples"])
        self.assertEqual(self.panel.selected().name, "flight/mission.py")  # the new project's file is picked
        settings = self.app.run_settings
        self.assertEqual(settings.title_label.cget("text"), "flight/mission.py")
        self.assertIn("Fly the mission", settings.details.cget("text"))
        self.assertTrue(settings.notes.cget("text").splitlines()[-1].startswith("Project folder: "))
        self.assertNotIn("disabled", self.panel.remove_button.state())
        self.assertIn("disabled", self.panel.copy_button.state())
        started = []
        with mock.patch.object(self.app.controller, "_start", side_effect=started.append):
            self.app.controller.run()
        command = started[0]
        self.assertEqual(command[command.index("--project") + 1], str(project))
        self.assertEqual(command[command.index("run") + 1], str(project / "flight" / "mission.py"))
        self.app.controller.set_idle("Ready")

    def test_projects_are_remembered_and_can_be_removed(self):
        project = self.make_project()
        with mock.patch.object(panel_module.filedialog, "askdirectory", return_value=str(project)):
            self.panel.add_project()
        self.panel.refresh()  # a new window reads the same list
        self.assertEqual(sum(1 for i in self.panel.tree.get_children() if "Project:" in self.panel.tree.item(i, "text")), 1)
        with mock.patch.object(panel_module.messagebox, "askyesno", return_value=False):
            self.panel.remove_project()
        self.assertEqual(len(projects.load()), 1)
        with mock.patch.object(panel_module.messagebox, "askyesno", return_value=True):
            self.panel.remove_project()
        self.assertEqual(projects.load(), [])
        self.assertTrue((project / "flight" / "mission.py").is_file())  # the student's files are never touched
        self.assertEqual([self.panel.tree.item(i, "text") for i in self.panel.tree.get_children()], ["My scripts", "Examples"])
        self.assertIn("disabled", self.panel.remove_button.state())  # what is selected now is an ordinary script

    def test_a_project_heading_can_be_selected_and_a_moved_folder_is_flagged(self):
        project = self.make_project()
        projects.add(project)
        self.panel.refresh()
        heading = next(i for i, f in self.panel.project_nodes.items() if f == project)
        self.panel.tree.selection_set(heading)
        self.root.update()
        self.assertEqual(self.app.run_settings.title_label.cget("text"), "Project: codebase")
        self.assertNotIn("disabled", self.panel.remove_button.state())
        shutil.rmtree(project)
        self.panel.refresh()
        self.assertTrue(any("folder not found" in self.panel.tree.item(i, "text") for i in self.panel.tree.get_children()))

    def test_a_project_that_cannot_be_removed_says_so(self):
        project = self.make_project()
        projects.add(project)
        self.panel.refresh()
        heading = next(i for i, f in self.panel.project_nodes.items() if f == project)
        self.panel.tree.selection_set(heading)
        self.root.update()
        with mock.patch.object(panel_module.messagebox, "askyesno", return_value=True), \
                mock.patch.object(panel_module.projects, "remove", side_effect=OSError("disk is full")), \
                mock.patch.object(panel_module.messagebox, "showerror") as error:
            self.panel.remove_project()
        self.assertIn("disk is full", error.call_args.args[1])
        self.assertEqual(projects.load(), [project])

    def test_remove_is_disabled_for_ordinary_scripts(self):
        self.select("takeoff_land.py")
        self.assertIn("disabled", self.panel.remove_button.state())

    def test_copy_example_to_my_scripts(self):
        self.select("takeoff_land.py")
        self.panel.copy_example()
        self.assertTrue((self.mine / "takeoff_land.py").is_file())
        self.assertEqual(self.panel.selected().group, scripts.MINE)
        self.assertIn("Copied", self.text())


if __name__ == "__main__":
    unittest.main()
