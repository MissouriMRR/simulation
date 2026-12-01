"""The real window for the GUI tests: hidden, and with every folder it reads or writes in a temporary one.

The tests that create a Tk window only run when MRRSIM_GUI_TESTS=1, so an ordinary test run never touches the
desktop; to run them without any window appearing, start the test process on a hidden desktop."""
import os
import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

from mrrsim.core import config, paths
from mrrsim.ui import app as window

GUI = os.environ.get("MRRSIM_GUI_TESTS") == "1"
NEEDS_GUI = "set MRRSIM_GUI_TESTS=1 (and run on a hidden desktop) to test the real window"


class WindowTest(unittest.TestCase):
    """`self.app` is a new window for each test; `self.tmp` holds its folders (`mine` is the student's scripts)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.mine = self.tmp / "mine"
        patches = mock.patch.dict("os.environ", {"MRRSIM_USER_SCRIPTS": str(self.mine), "MRRSIM_DATA_DIR": str(self.tmp / "data"),
                                                 "MRRSIM_VEHICLES_DIR": str(self.tmp / "vehicles")})
        patches.start()
        self.addCleanup(patches.stop)
        self.workdir = self.tmp / "work"  # projects.json and layout.json are written here
        wd = mock.patch.object(paths, "work_dir", return_value=self.workdir)
        wd.start()
        self.addCleanup(wd.stop)
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.destroy)
        self.cfg = config.load(paths.repo_root() / "config" / "mrrsim.toml")
        self.app = window.App(self.root, self.cfg)

    def destroy(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass  # the test closed the window itself

    def pump(self, until, seconds=20):
        """Run the window until `until()` is true (or the time is up); returns whether it came true."""
        end = time.time() + seconds
        while time.time() < end:
            self.root.update()
            if until():
                return True
            time.sleep(0.03)
        return False

    def text(self):
        """What the Console shows."""
        return self.app.console.output.contents()

    def select(self, name):
        """Select the script called `name` in the Scripts panel."""
        scripts_panel = self.app.scripts
        item = next(i for i, info in scripts_panel.infos.items() if info.name == name)
        scripts_panel.tree.selection_set(item)
        self.root.update()
