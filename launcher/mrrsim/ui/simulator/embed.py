"""Show the simulator's (Unreal's) window inside a frame of the MRRSimulator window (Windows only).

Unreal opens its own top-level window. `Embedder` finds it by the name of its program, takes the title bar and borders
off it and makes it a child of a tkinter frame (SetParent), then keeps it the size of that frame. Giving the window back
(`release`) puts the borders on again and makes it a top-level window, so closing the frame does not close the sim.

Everything here is ctypes on user32; on other systems `available()` is False and nothing is attempted.
"""
from __future__ import annotations

import os
from typing import Callable

from ...runtime import winproc

IS_WINDOWS = os.name == "nt"

GWL_STYLE = -16
GWL_EXSTYLE = -20
GWLP_HWNDPARENT = -8  # a top-level window's owner
WS_CHILD, WS_VISIBLE = 0x40000000, 0x10000000
WS_POPUP, WS_CAPTION, WS_THICKFRAME, WS_SYSMENU = 0x80000000, 0x00C00000, 0x00040000, 0x00080000
WS_MINIMIZEBOX, WS_MAXIMIZEBOX, WS_BORDER, WS_DLGFRAME = 0x00020000, 0x00010000, 0x00800000, 0x00400000
WS_CLIPCHILDREN, WS_CLIPSIBLINGS = 0x02000000, 0x04000000
WS_EX_APPWINDOW, WS_EX_WINDOWEDGE, WS_EX_CLIENTEDGE, WS_EX_DLGMODALFRAME, WS_EX_STATICEDGE = 0x40000, 0x100, 0x200, 0x1, 0x20000
WS_EX_LAYERED, WS_EX_TRANSPARENT, WS_EX_NOACTIVATE = 0x80000, 0x20, 0x08000000
SWP_NOZORDER, SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x0004, 0x0010, 0x0020, 0x0040
SWP_NOSIZE, SWP_NOMOVE = 0x0001, 0x0002
DWMWA_USE_IMMERSIVE_DARK_MODE, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE = 20, 34, 0xFFFFFFFE
SW_SHOW = 5
FRAME_STYLES = WS_CAPTION | WS_THICKFRAME | WS_SYSMENU | WS_MINIMIZEBOX | WS_MAXIMIZEBOX | WS_BORDER | WS_DLGFRAME | WS_POPUP
FRAME_EX_STYLES = WS_EX_APPWINDOW | WS_EX_WINDOWEDGE | WS_EX_CLIENTEDGE | WS_EX_DLGMODALFRAME | WS_EX_STATICEDGE

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.GetParent.argtypes = [wintypes.HWND]
    user32.GetParent.restype = wintypes.HWND
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.EnableWindow.argtypes = [wintypes.HWND, wintypes.BOOL]
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.MonitorFromRect.argtypes = [ctypes.POINTER(wintypes.RECT), wintypes.DWORD]
    user32.MonitorFromRect.restype = wintypes.HMONITOR
GA_ROOT = 2
MONITOR_DEFAULTTONULL = 0


def available() -> bool:
    """Can the simulator be shown inside the window here? (Windows only.)"""
    return IS_WINDOWS


def find_window(exe_name: str) -> int | None:
    """The handle of the main window of the running program called `exe_name`: a visible top-level window (or one we
    already made a child) of that program with a real size. None if there is none."""
    found: list[int] = []
    names: dict[int, str] = {}

    def visit(hwnd, _lparam):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value not in names:
            names[pid.value] = winproc.image_name(pid.value) or ""
        if names[pid.value].lower() == exe_name.lower() and user32.IsWindowVisible(hwnd) and not user32.GetParent(hwnd):
            rect = wintypes.RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            if rect.right - rect.left >= 100 and rect.bottom - rect.top >= 100:
                found.append(int(hwnd))
        return True

    user32.EnumWindows(WNDENUMPROC(visit), 0)
    return found[0] if found else None


def key_down(vk: int) -> bool:
    """Is this key (a Windows virtual-key code) held right now, whichever window has the keyboard?"""
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def cursor_pos() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def set_cursor_pos(x: int, y: int) -> None:
    user32.SetCursorPos(x, y)


def foreground_window() -> int:
    """The top-level window the user is working in. (Windows can name the embedded simulator itself, a child window
    once it is moved in, so its top-level ancestor is what is returned.)"""
    hwnd = user32.GetForegroundWindow()
    return int(user32.GetAncestor(hwnd, GA_ROOT) or 0) if hwnd else 0


def window_rect(hwnd: int) -> tuple[int, int, int, int]:
    """Where a window is on the screen: (left, top, width, height)."""
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def click_through(hwnd: int) -> None:
    """The mouse passes through this window."""
    if IS_WINDOWS:
        ex_style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, ex_style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE)


def _dwm_set(hwnd: int, attribute: int, value: int) -> bool:
    """Set a window attribute the desktop window manager draws by; False where Windows has no such attribute."""
    if not IS_WINDOWS:
        return False
    data = ctypes.c_uint(value)
    try:
        return ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), attribute, ctypes.byref(data),
                                                          ctypes.sizeof(data)) == 0
    except (OSError, AttributeError):
        return False


def dark_title_bar(hwnd: int) -> None:
    """Draw this top-level window's title bar dark (Windows 10 20H1 and later)."""
    if _dwm_set(hwnd, DWMWA_USE_IMMERSIVE_DARK_MODE, 1):
        # a window already shown keeps its light title bar until its frame is drawn again
        user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)


def no_border(hwnd: int) -> None:
    """No frame line around this pop-up window: Windows 11 draws a thin light one around every window (Windows 10 has
    none to remove)."""
    _dwm_set(hwnd, DWMWA_BORDER_COLOR, DWMWA_COLOR_NONE)


def keep_in_front_of(hwnd: int, owner: int) -> None:
    """Make the top-level window `hwnd` owned by `owner`, so Windows always keeps it in front of it, while it keeps
    its minimize and maximize buttons and its own taskbar button (Tk's `wm transient` takes both away)."""
    if not IS_WINDOWS:
        return
    user32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, owner)
    user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE) | WS_EX_APPWINDOW)
    user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED)


def on_a_monitor(x: int, y: int, width: int, height: int) -> bool:
    """Is any part of this screen rectangle on a monitor that is connected now?"""
    if not IS_WINDOWS:
        return True
    rect = wintypes.RECT(x, y, x + width, y + height)
    return bool(user32.MonitorFromRect(ctypes.byref(rect), MONITOR_DEFAULTTONULL))


class Embedder:
    """Keeps one foreign window inside a parent window. Create it, call `attach(child)` once the window exists, `resize`
    whenever the parent changes size, `release` to give the window back."""

    def __init__(self, parent_hwnd: int) -> None:
        self.parent = parent_hwnd
        self.child: int | None = None
        # the child's style, extended style and place before it was attached, for `release`
        self._saved: tuple[int, int, tuple[int, int, int, int]] | None = None

    @property
    def attached(self) -> bool:
        """Is a window attached, and does it still exist?"""
        return self.child is not None and bool(user32.IsWindow(self.child))

    def attach(self, child_hwnd: int) -> None:
        """Make the window a borderless child of the parent and fill the parent with it (how it looked, and where it
        was, are kept for `release`)."""
        style, ex_style = user32.GetWindowLongPtrW(child_hwnd, GWL_STYLE), user32.GetWindowLongPtrW(child_hwnd, GWL_EXSTYLE)
        self._saved = (style, ex_style, window_rect(child_hwnd))
        user32.SetWindowLongPtrW(child_hwnd, GWL_STYLE,
                                 (style & ~FRAME_STYLES) | WS_CHILD | WS_VISIBLE | WS_CLIPCHILDREN | WS_CLIPSIBLINGS)
        user32.SetWindowLongPtrW(child_hwnd, GWL_EXSTYLE, ex_style & ~FRAME_EX_STYLES)
        user32.SetParent(child_hwnd, self.parent)
        user32.EnableWindow(child_hwnd, False)  # display only: Unreal gets no mouse or keyboard (the window reads them)
        self.child = child_hwnd
        self.resize()

    def resize(self, width: int | None = None, height: int | None = None) -> None:
        """Make the child fill the parent's client area (or the given size)."""
        if not self.attached:
            return
        if width is None or height is None:
            rect = wintypes.RECT()
            user32.GetClientRect(self.parent, ctypes.byref(rect))
            width, height = rect.right - rect.left, rect.bottom - rect.top
        user32.SetWindowPos(self.child, None, 0, 0, max(width, 1), max(height, 1),
                            SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW)

    def release(self) -> None:
        """Give the window back to the desktop with its borders, where it was (if it still exists)."""
        if not self.attached or self._saved is None:
            self.child = None
            return
        style, ex_style, (left, top, width, height) = self._saved
        user32.EnableWindow(self.child, True)
        user32.ShowWindow(self.child, SW_SHOW)
        user32.SetParent(self.child, None)
        user32.SetWindowLongPtrW(self.child, GWL_STYLE, style)
        user32.SetWindowLongPtrW(self.child, GWL_EXSTYLE, ex_style)
        user32.SetWindowPos(self.child, None, left, top, width, height, SWP_NOZORDER | SWP_FRAMECHANGED | SWP_SHOWWINDOW)
        self.child = None


def wait_for_window(parent_hwnd: int, exe_name: str, schedule: Callable[[int, Callable[[], None]], object],
                    on_attached: Callable[[Embedder], None], is_wanted: Callable[[], bool], poll_ms: int = 400) -> None:
    """Poll (with `schedule(ms, fn)`, like tkinter's `after`) until the window of the program `exe_name` appears while
    `is_wanted()`, then embed it and call `on_attached(embedder)`."""
    def poll() -> None:
        if not is_wanted():
            return
        hwnd = find_window(exe_name)
        if hwnd is None:
            schedule(poll_ms, poll)
            return
        embedder = Embedder(parent_hwnd)
        embedder.attach(hwnd)
        on_attached(embedder)

    schedule(poll_ms, poll)
