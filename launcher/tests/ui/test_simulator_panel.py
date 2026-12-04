"""The Simulator panel (ui/simulator): Unreal's window moved into it (embed.py), the free camera, and the panel in
the dock."""
import tkinter as tk
import unittest
from unittest import mock

from mrrsim.ui.simulator import embed, freecam
from mrrsim.ui.simulator import view as view_module

from .window_fixture import GUI, NEEDS_GUI, WindowTest


class Embedding(unittest.TestCase):
    """The logic around embedding Unreal's window; the real thing (SetParent) is checked by hand on a hidden desktop."""

    def test_polling_waits_for_the_window_of_the_named_program_then_embeds_once(self):
        calls, scheduled, attached, asked = [], [], [], []
        found = iter([None, None, 4242])
        embedder = mock.Mock()

        def find(exe):
            asked.append(exe)
            return next(found)

        with mock.patch.object(embed, "find_window", side_effect=find), \
                mock.patch.object(embed, "Embedder", return_value=embedder) as make:
            embed.wait_for_window(77, "Sim.exe", lambda ms, fn: scheduled.append(fn), attached.append, lambda: True)
            while scheduled:
                scheduled.pop(0)()
                calls.append(1)
        self.assertEqual(len(calls), 3)               # two empty polls, then the window
        self.assertEqual(set(asked), {"Sim.exe"})
        make.assert_called_once_with(77)
        embedder.attach.assert_called_once_with(4242)
        self.assertEqual(attached, [embedder])

    def test_polling_stops_when_the_run_is_over_or_the_option_is_off(self):
        scheduled = []
        with mock.patch.object(embed, "find_window", return_value=4242) as find:
            embed.wait_for_window(1, "Sim.exe", lambda ms, fn: scheduled.append(fn), lambda e: None, lambda: False)
            scheduled.pop(0)()
        find.assert_not_called()
        self.assertEqual(scheduled, [])


class Flying(unittest.TestCase):
    """freecam.step: where the keys and mouse take the free camera."""

    START = freecam.CameraPose(0.0, 0.0, -20.0)

    def test_it_flies_where_it_looks(self):
        ahead = freecam.step(self.START, 1.0, 1, 0, 0, False, 0, 0)
        self.assertAlmostEqual(ahead.x, freecam.SPEED_M_S)
        fast = freecam.step(self.START, 1.0, 1, 0, 0, True, 0, 0)
        self.assertAlmostEqual(fast.x, freecam.SPEED_M_S * freecam.FAST_FACTOR)
        east = freecam.step(freecam.CameraPose(0.0, 0.0, -20.0, yaw=90.0), 1.0, 1, 0, 0, False, 0, 0)
        self.assertAlmostEqual(east.y, freecam.SPEED_M_S)
        right = freecam.step(self.START, 1.0, 0, 1, 0, False, 0, 0)
        self.assertAlmostEqual(right.y, freecam.SPEED_M_S)
        up = freecam.step(self.START, 1.0, 0, 0, 1, False, 0, 0)
        self.assertAlmostEqual(up.z, -20.0 - freecam.SPEED_M_S)               # NED: up is -z
        down_the_view = freecam.step(freecam.CameraPose(0.0, 0.0, -20.0, pitch=-90.0), 1.0, 1, 0, 0, False, 0, 0)
        self.assertGreater(down_the_view.z, -20.0)

    def test_the_wheel_speeds_it_up_and_down_within_limits_and_speed_scales_the_flight(self):
        self.assertAlmostEqual(freecam.wheel_speed(4.0, 1), 4.0 * freecam.WHEEL_STEP)
        self.assertAlmostEqual(freecam.wheel_speed(4.0, -1), 4.0 / freecam.WHEEL_STEP)
        self.assertEqual(freecam.wheel_speed(freecam.MAX_SPEED_M_S, 5), freecam.MAX_SPEED_M_S)
        self.assertEqual(freecam.wheel_speed(freecam.MIN_SPEED_M_S, -5), freecam.MIN_SPEED_M_S)
        self.assertAlmostEqual(freecam.step(self.START, 1.0, 1, 0, 0, False, 0, 0, speed=12.0).x, 12.0)

    def test_the_mouse_turns_it_and_it_never_looks_past_straight_up_or_down(self):
        turned = freecam.step(self.START, 0.0, 0, 0, 0, False, 100, 0)
        self.assertAlmostEqual(turned.yaw, 100 * freecam.LOOK_DEG_PER_PX)
        self.assertEqual(freecam.step(self.START, 0.0, 0, 0, 0, False, 0, 10_000).pitch, -freecam.PITCH_LIMIT_DEG)
        self.assertEqual(freecam.step(self.START, 0.0, 0, 0, 0, False, 0, 0), self.START)  # nothing held: no move


@unittest.skipUnless(embed.available(), "the window is only embedded on Windows")
class EmbedderOnWindows(unittest.TestCase):
    """What Embedder asks of Windows, with user32 replaced: no real window is touched."""

    STYLE, EX_STYLE, PLACE = 0x16CF0000, 0x00040100, (10, 20, 800, 600)

    def setUp(self):
        self.calls = {}
        for name in ("SetWindowLongPtrW", "SetParent", "SetWindowPos", "ShowWindow", "GetClientRect", "EnableWindow"):
            patch = mock.patch.object(embed.user32, name)
            self.calls[name] = patch.start()
            self.addCleanup(patch.stop)
        styles = {embed.GWL_STYLE: self.STYLE, embed.GWL_EXSTYLE: self.EX_STYLE}
        for patch in (mock.patch.object(embed.user32, "GetWindowLongPtrW", side_effect=lambda hwnd, which: styles[which]),
                      mock.patch.object(embed.user32, "IsWindow", return_value=1),
                      mock.patch.object(embed, "window_rect", return_value=self.PLACE)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_attaching_takes_the_frame_off_and_makes_the_window_a_child(self):
        embedder = embed.Embedder(1)
        embedder.attach(99)
        self.assertEqual(embedder.child, 99)
        style = self.calls["SetWindowLongPtrW"].call_args_list[0].args
        self.assertEqual(style[:2], (99, embed.GWL_STYLE))
        self.assertFalse(style[2] & embed.FRAME_STYLES)
        self.assertTrue(style[2] & embed.WS_CHILD)
        ex_style = self.calls["SetWindowLongPtrW"].call_args_list[1].args
        self.assertEqual(ex_style, (99, embed.GWL_EXSTYLE, self.EX_STYLE & ~embed.FRAME_EX_STYLES))
        self.calls["SetParent"].assert_called_once_with(99, 1)
        self.calls["SetWindowPos"].assert_called_once()  # made the size of the frame
        self.calls["EnableWindow"].assert_called_once_with(99, False)  # display only: no mouse or keyboard for Unreal

    def test_releasing_gives_the_window_back_as_it_was_and_where_it_was(self):
        embedder = embed.Embedder(1)
        embedder.attach(99)
        for call in self.calls.values():
            call.reset_mock()
        embedder.release()
        self.assertIsNone(embedder.child)
        self.calls["SetParent"].assert_called_once_with(99, None)
        self.calls["EnableWindow"].assert_called_once_with(99, True)
        self.assertEqual([c.args for c in self.calls["SetWindowLongPtrW"].call_args_list],
                         [(99, embed.GWL_STYLE, self.STYLE), (99, embed.GWL_EXSTYLE, self.EX_STYLE)])
        self.assertEqual(self.calls["SetWindowPos"].call_args.args[2:6], self.PLACE)

    def test_the_window_in_front_is_named_by_its_top_level_window(self):
        # Windows can name the embedded simulator (a child once moved in) as the foreground window: its top-level
        # ancestor, the launcher, is what counts
        with mock.patch.object(embed.user32, "GetForegroundWindow", return_value=99), \
                mock.patch.object(embed.user32, "GetAncestor", return_value=1) as ancestor:
            self.assertEqual(embed.foreground_window(), 1)
        ancestor.assert_called_once_with(99, embed.GA_ROOT)
        with mock.patch.object(embed.user32, "GetForegroundWindow", return_value=None):
            self.assertEqual(embed.foreground_window(), 0)

    def test_a_window_that_is_gone_is_simply_let_go(self):
        embedder = embed.Embedder(1)
        embedder.child = 99
        with mock.patch.object(embed.user32, "IsWindow", return_value=0):
            self.assertFalse(embedder.attached)
            embedder.release()                        # nothing to give back, and no error
        self.assertIsNone(embedder.child)
        self.calls["SetParent"].assert_not_called()


@unittest.skipUnless(GUI, NEEDS_GUI)
class Panel(WindowTest):
    def setUp(self):
        super().setUp()
        self.panel = self.app.simulator
        self.view = self.panel.view

    def pending(self):
        return set(self.root.tk.splitlist(self.root.tk.call("after", "info")))

    def watch_without_unreal(self):
        """Start watching as a run does, while Unreal's window never appears."""
        with mock.patch.object(embed, "available", return_value=True), mock.patch.object(embed, "find_window", return_value=None):
            self.panel.watch(lambda: True, lambda: None)
        return self.view._timers["poll"]

    def test_it_starts_with_its_note_and_no_buttons_and_the_option_in_run_settings_is_on(self):
        self.assertEqual(self.app.dock.layout.area_of("simulator"), "center")
        self.assertTrue(self.app.run_settings.show_sim.get())
        self.assertIsNone(self.view.embedder)
        self.assertTrue(self.panel.note.winfo_manager())
        self.assertFalse([w for w in self.panel.winfo_children() + self.view.winfo_children()
                          if w.winfo_class() == "TButton"])

    def test_with_the_option_off_nothing_is_watched(self):
        self.app.run_settings.show_sim.set(False)
        self.select("takeoff_land.py")
        started = []
        with mock.patch.object(self.app.controller, "_start", side_effect=started.append), \
                mock.patch.object(embed, "wait_for_window") as wait:
            self.app.controller.run()
        wait.assert_not_called()
        self.assertNotIn("--no-sim-window", started[0])  # the launcher shows it in a window of its own
        self.app.controller.set_idle("Ready")

    def test_with_the_option_on_a_run_watches_for_the_window_of_the_configured_exe(self):
        self.select("takeoff_land.py")
        started = []
        with mock.patch.object(self.app.controller, "_start", side_effect=started.append), \
                mock.patch.object(embed, "available", return_value=True), \
                mock.patch.object(embed, "wait_for_window") as wait:
            self.app.controller.run()
        wait.assert_called_once()
        self.assertEqual(wait.call_args.args[:2], (self.view.winfo_id(), self.app.cfg.unreal.exe.name))
        self.assertIn("--no-sim-window", started[0])     # shown here, not in a launcher window too
        self.app.controller.set_idle("Ready")

    def test_a_second_run_replaces_the_first_runs_watching(self):
        first = self.watch_without_unreal()
        second = self.watch_without_unreal()
        self.assertNotEqual(first, second)
        self.assertNotIn(first, self.pending())
        self.assertIn(second, self.pending())

    def test_release_and_closing_the_window_stop_every_timer(self):
        poll = self.watch_without_unreal()
        self.panel.release()
        self.assertNotIn(poll, self.pending())
        poll = self.watch_without_unreal()
        self.root.destroy()
        self.assertEqual(self.view._timers, {})
        self.assertNotIn(poll, self.pending())

    def test_attaching_shows_the_panel_hides_the_note_and_tells_the_run(self):
        told = []
        embedder = mock.Mock(attached=True)
        self.assertFalse(self.app.dock.is_showing("simulator"))  # Run settings shows in the center at the start
        with mock.patch.object(freecam, "Link"):
            self.view._attached(embedder, lambda: self.panel._attached(lambda: told.append("attached")))
        self.assertIs(self.view.embedder, embedder)
        self.assertEqual(told, ["attached"])
        self.assertTrue(self.app.dock.is_showing("simulator"))
        self.assertFalse(self.panel.note.winfo_manager())
        self.assertIn("keep_size", self.view._timers)  # the window is kept the panel's size
        self.assertIn("fly", self.view._timers)        # and the camera keys are read
        self.panel.release()
        embedder.release.assert_called_once()
        self.assertTrue(self.panel.note.winfo_manager())
        self.assertEqual(self.view._timers, {})

    def showing(self):
        """A simulator in the panel (a stand-in for Unreal's window), on screen, with the scene loader's link faked."""
        self.link = mock.Mock()
        self.link.reply.return_value = None
        patch = mock.patch.object(freecam, "Link", return_value=self.link)
        patch.start()
        self.addCleanup(patch.stop)
        self.view._attached(mock.Mock(attached=True), lambda: self.panel._attached(lambda: None))
        self.root.deiconify()
        for _ in range(8):
            self.root.update()

    def give_keys(self):
        """The simulator was clicked, in the window the user works in."""
        self.view.focus_force()
        self.root.update()
        patch = mock.patch.object(embed, "foreground_window", return_value=int(self.root.wm_frame(), 16))
        patch.start()
        self.addCleanup(patch.stop)

    def sent(self):
        return [c.args[0] for c in self.link.send.call_args_list]

    def test_a_closed_simulator_panel_opens_again_where_it_was_when_the_simulator_arrives(self):
        self.app.dock.move("simulator", "right")
        self.app.dock.close("simulator")
        self.showing()
        self.assertEqual(self.app.dock.layout.area_of("simulator"), "right")
        self.assertTrue(self.app.dock.is_showing("simulator"))
        self.panel.release()

    def test_closing_the_panel_keeps_the_simulator_inside_it(self):
        self.showing()
        embedder = self.view.embedder
        self.app.dock.close("simulator")
        embedder.release.assert_not_called()                                    # hidden, not given back
        self.assertIs(self.view.embedder, embedder)
        self.panel.release()

    def test_tab_and_shift_tab_cycle_the_cameras_and_ctrl_changes_nothing(self):
        self.showing()
        self.give_keys()
        for sequence in ("<Tab>", "<Shift-Tab>", "<Control-Tab>", "<Control-Shift-Tab>"):
            self.view.event_generate(sequence)
        self.assertEqual(self.sent(), [{"cmd": "cycle", "step": 1}, {"cmd": "cycle", "step": -1},
                                       {"cmd": "cycle", "step": 1}, {"cmd": "cycle", "step": -1}])
        self.assertEqual(str(self.root.tk.call("focus")), str(self.view))   # Tab never moves the focus off it
        self.assertFalse([w for w in self.view.winfo_children() if isinstance(w, tk.Toplevel)])  # nothing is shown

    def test_the_keys_act_only_after_the_simulator_is_clicked(self):
        self.showing()
        self.assertEqual(self.view.cycle(1), "break")
        self.assertEqual(self.sent(), [])                                    # not clicked: Tab does nothing to it
        self.give_keys()
        self.view.cycle(1)
        self.assertEqual(len(self.sent()), 1)
        self.app.toolbar.event_generate("<ButtonPress-1>")                     # a click anywhere else gives them back
        self.root.update()
        self.assertNotEqual(str(self.root.tk.call("focus")), str(self.view))
        self.view.cycle(1)
        self.assertEqual(len(self.sent()), 1)

    def test_ctrl_and_its_letters_do_not_reach_the_windows_shortcuts(self):
        self.showing()
        self.give_keys()
        with mock.patch.object(self.app.vehicles_tab, "save") as save:
            self.view.event_generate("<Control-s>")
        save.assert_not_called()

    def answer(self, *answers):
        self.link.reply.side_effect = list(answers) + [None] * 1000

    def test_held_keys_fly_free_camera_only_and_ctrl_flies_faster(self):
        self.showing()
        self.give_keys()
        held = {view_module.VK_W}
        with mock.patch.object(embed, "key_down", side_effect=lambda vk: vk in held):
            self.view._fly()                                                    # Chase camera: the keys do nothing
            self.assertEqual(self.sent(), [])
            self.answer({"mode": "free", "pose": [0, 0, -20, 0, 0, 0]})
            self.view._last_tick -= 0.05
            self.view._fly()                                                    # Free camera, starting behind the drone
            slow = self.sent()[-1]["pose"][0]
            self.assertGreater(slow, 0)                                         # forward is +x at yaw 0
            held.add(view_module.VK_CONTROL)
            self.view.camera = freecam.CameraPose(0, 0, -20)
            self.view._last_tick -= 0.05
            self.view._fly()
            self.assertGreater(self.sent()[-1]["pose"][0], slow * 2)            # Ctrl: faster
            self.link.send.reset_mock()
            self.answer({"mode": "drone"})
            self.view._fly()
            self.assertEqual(self.sent(), [])                                   # Drone camera: not flown

    def test_keys_typed_in_another_window_do_not_fly_it(self):
        self.showing()
        self.give_keys()
        self.answer({"mode": "free", "pose": [0, 0, -20, 0, 0, 0]})
        with mock.patch.object(embed, "key_down", return_value=True), \
                mock.patch.object(embed, "foreground_window", return_value=0):
            self.view._fly()
        self.assertEqual(self.sent(), [])

    def test_the_scroll_wheel_sets_the_speed_only_in_free_camera(self):
        self.showing()
        self.give_keys()
        self.assertIsNone(self.view._on_wheel(mock.Mock(delta=120)))
        self.assertEqual(self.view.speed, freecam.SPEED_M_S)
        self.answer({"mode": "free", "pose": [0, 0, -20, 0, 0, 0]})
        self.view._fly()
        self.assertEqual(self.view._on_wheel(mock.Mock(delta=240)), "break")
        self.assertAlmostEqual(self.view.speed, freecam.SPEED_M_S * freecam.WHEEL_STEP ** 2)
        for _ in range(100):
            self.view._on_wheel(mock.Mock(delta=-120))
        self.assertEqual(self.view.speed, freecam.MIN_SPEED_M_S)

    def test_the_end_of_a_run_starts_the_next_on_chase_camera(self):
        self.showing()
        self.answer({"mode": "free", "pose": [0, 0, -20, 0, 0, 0]})
        self.view._fly()
        self.assertEqual(self.view.mode, "free")
        self.panel.release()
        self.assertEqual((self.view.mode, self.view.camera), ("chase", None))

    def test_the_simulator_fills_the_panel(self):
        self.app.dock.activate("simulator")
        self.root.deiconify()
        for _ in range(8):
            self.root.update()
        self.assertEqual((self.view.winfo_width(), self.view.winfo_height()),
                         (self.panel.winfo_width(), self.panel.winfo_height()))


if __name__ == "__main__":
    unittest.main()
