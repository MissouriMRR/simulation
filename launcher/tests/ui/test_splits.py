"""ui/common/splits.py: a dragged divider shows a line where it will land and moves the panes once, on release."""
import tkinter as tk
import unittest
from tkinter import ttk

from mrrsim.ui.common import colors, splits

from .window_fixture import GUI, NEEDS_GUI


@unittest.skipUnless(GUI, NEEDS_GUI)
class ResizeOnRelease(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.root.geometry("400x300+0+0")

    def lines(self, split):
        return [w for w in split.winfo_children() if isinstance(w, tk.Toplevel)]

    def test_the_panes_wait_for_the_release_while_a_line_follows_the_mouse(self):
        for orient in ("horizontal", "vertical"):
            with self.subTest(orient):
                split = ttk.Panedwindow(self.root, orient=orient)
                split.pack(fill="both", expand=True)
                for _ in range(2):
                    split.add(ttk.Frame(split, width=200, height=150), weight=1)
                splits.resize_on_release(split, lambda n: int(n))
                self.root.update()
                start = split.sashpos(0)

                def at(pos):
                    return {"x": pos + 1, "y": 50} if orient == "horizontal" else {"x": 50, "y": pos + 1}

                split.event_generate("<ButtonPress-1>", **at(start))
                split.event_generate("<B1-Motion>", **at(start - 60))
                self.root.update()
                [line] = self.lines(split)
                self.assertEqual(line.cget("background"), colors.DROP_INDICATOR)
                if orient == "horizontal":
                    self.assertEqual(line.winfo_rootx(), split.winfo_rootx() + start - 60)
                else:
                    self.assertEqual(line.winfo_rooty(), split.winfo_rooty() + start - 60)
                self.assertEqual(split.sashpos(0), start)

                split.event_generate("<ButtonRelease-1>", **at(start - 60))
                self.root.update()
                self.assertEqual(split.sashpos(0), start - 60)
                self.assertEqual(self.lines(split), [])
                split.destroy()

    def test_a_press_off_the_divider_is_left_alone(self):
        split = ttk.Panedwindow(self.root, orient="horizontal")
        split.pack(fill="both", expand=True)
        split.add(ttk.Frame(split, width=200, height=150), weight=1)
        split.add(ttk.Frame(split, width=200, height=150), weight=1)
        splits.resize_on_release(split, lambda n: int(n))
        self.root.update()
        start = split.sashpos(0)
        split.event_generate("<ButtonPress-1>", x=5, y=50)
        split.event_generate("<B1-Motion>", x=60, y=50)
        split.event_generate("<ButtonRelease-1>", x=60, y=50)
        self.root.update()
        self.assertEqual(self.lines(split), [])
        self.assertEqual(split.sashpos(0), start)


if __name__ == "__main__":
    unittest.main()
