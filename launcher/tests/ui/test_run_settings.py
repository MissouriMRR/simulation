"""Run settings (ui/run/run_settings.py): the selected script's details and the options of a run."""
import unittest

from mrrsim.ui.run.commands import PROVIDED_CHOICE

from .window_fixture import GUI, NEEDS_GUI, WindowTest


@unittest.skipUnless(GUI, NEEDS_GUI)
class RunSettings(WindowTest):
    def setUp(self):
        super().setUp()
        self.settings = self.app.run_settings

    def test_it_shows_a_scripts_title_description_and_file(self):
        self.select("takeoff_land_all.py")
        self.assertEqual(self.settings.title_label.cget("text"), "takeoff_land_all.py")
        self.assertIn("One thread per vehicle", self.settings.details.cget("text"))  # the whole first paragraph
        notes = self.settings.notes.cget("text")
        self.assertIn("Written for 2 vehicle(s)", notes)
        self.assertIn("takeoff_land_all.py", notes.splitlines()[-1])
        self.assertTrue(notes.splitlines()[-1].startswith("File: "))

    def test_selecting_a_script_fills_in_its_vehicles(self):
        self.select("takeoff_land_all.py")
        self.assertEqual(int(self.settings.vehicles.get()), 2)
        self.assertIn("2 vehicle", self.settings.notes.cget("text"))

    def test_nothing_selected_says_how_to_list_scripts(self):
        self.app.scripts.tree.selection_set(())
        self.root.update()
        self.assertEqual(self.settings.title_label.cget("text"), "No script selected")
        self.assertIn("Add Script", self.settings.details.cget("text"))
        self.assertEqual(self.settings.script_args.get(), "")

    def test_the_vehicle_choice_is_the_librarys_selection(self):
        self.assertEqual(self.settings.design_var.get(), PROVIDED_CHOICE)
        self.assertIn("IARC Drone", self.settings.design_combo.cget("values"))
        self.settings.design_var.set("IARC Drone")
        self.settings._design_chosen()
        self.assertEqual(self.app.library.selected(), "IARC Drone")

    def test_fly_with_hardware_types_addresses_and_the_vehicles_follow_them(self):
        self.assertIn("disabled", self.settings.devices_entry.state())
        self.assertNotIn("disabled", self.settings.vehicles_box.state())
        self.settings.hardware.set(True)
        self.settings._hardware_changed()
        self.assertNotIn("disabled", self.settings.devices_entry.state())
        self.assertIn("disabled", self.settings.vehicles_box.state())
        self.settings.devices.set("192.168.4.30, 192.168.4.31 192.168.4.32")
        self.assertEqual(int(self.settings.vehicles.get()), 3)
        self.settings.devices.set("192.168.4.30, raspberrypi")  # not readable yet: the count stays
        self.assertEqual(int(self.settings.vehicles.get()), 3)
        self.select("takeoff_land_all.py")  # written for 2, but the devices say how many
        self.assertEqual(int(self.settings.vehicles.get()), 3)
        self.settings.hardware.set(False)
        self.settings._hardware_changed()
        self.assertNotIn("disabled", self.settings.vehicles_box.state())


if __name__ == "__main__":
    unittest.main()
