"""ui/simulator/sim_window.py: the command line's simulator window, in a thread of its own."""
import threading
import time
import unittest
from unittest import mock

from mrrsim.core import config, paths
from mrrsim.ui.simulator import embed
from mrrsim.ui.simulator import sim_window as window_module

from .window_fixture import GUI, NEEDS_GUI


@unittest.skipUnless(GUI, NEEDS_GUI)
class SimWindow(unittest.TestCase):
    def setUp(self):
        self.cfg = config.load(paths.repo_root() / "config" / "mrrsim.toml")

    def test_it_waits_for_unreals_window_and_closes_when_the_run_is_over(self):
        asked, exe_names = threading.Event(), []

        def wait_for_window(_parent, exe_name, *_rest):  # keeps nothing of Tk's: it belongs to the window's thread
            exe_names.append(exe_name)
            asked.set()

        with mock.patch.object(embed, "available", return_value=True), \
                mock.patch.object(embed, "wait_for_window", wait_for_window):
            window = window_module.SimWindow(self.cfg, False, on_close=mock.Mock())
            window.open()
            self.assertTrue(asked.wait(10))
            self.assertEqual(exe_names, [self.cfg.unreal.exe.name])
            started = time.monotonic()
            window.close()
        self.assertFalse(window._thread.is_alive())
        self.assertLess(time.monotonic() - started, 5)

    def test_closing_it_by_hand_hides_it_and_stops_the_run(self):
        stop, root = mock.Mock(), mock.Mock()
        window_module.SimWindow(self.cfg, False, on_close=stop)._closed_by_hand(root)
        root.withdraw.assert_called_once()
        stop.assert_called_once()


if __name__ == "__main__":
    unittest.main()
