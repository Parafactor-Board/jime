"""Monitors of the desktop (Windows), so the map window can be put on a chosen one, e.g. the table screen."""

import ctypes
import sys
from ctypes import wintypes


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD), ("szDevice", wintypes.WCHAR * 32)]


def monitors():
    """-> [{"device", "x", "y", "w", "h", "work": (x, y, w, h), "primary"}], primary first, then left to right.

    Coordinates are in the same (DPI virtualised) space as Tk's window geometry, since both run in this process.
    """
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    found = []

    def collect(hmon, _hdc, _rect, _data):
        info = _MonitorInfo()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
            r, wk = info.rcMonitor, info.rcWork
            found.append({"device": info.szDevice, "x": r.left, "y": r.top, "w": r.right - r.left,
                          "h": r.bottom - r.top, "work": (wk.left, wk.top, wk.right - wk.left, wk.bottom - wk.top),
                          "primary": bool(info.dwFlags & 1)})
        return 1

    proc = ctypes.WINFUNCTYPE(ctypes.c_int, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(wintypes.RECT),
                              wintypes.LPARAM)(collect)
    user32.EnumDisplayMonitors(None, None, proc, 0)
    found.sort(key=lambda m: (not m["primary"], m["x"], m["y"]))
    return found


_GWL_STYLE = -16
_WS_FRAME = 0x00C00000 | 0x00040000              # caption + sizing border
_SWP_FRAMECHANGED, _SWP_NOZORDER, _SWP_NOMOVE, _SWP_NOSIZE = 0x0020, 0x0004, 0x0002, 0x0001


def cover(hwnd, mon):
    """Full screen on any monitor: drop the window frame and stretch it over the monitor. -> previous style.

    (Tk's own -fullscreen always goes to the primary monitor on Windows.)
    """
    user32 = ctypes.windll.user32
    user32.GetWindowLongW.restype = ctypes.c_long
    style = user32.GetWindowLongW(hwnd, _GWL_STYLE)
    user32.SetWindowLongW(hwnd, _GWL_STYLE, style & ~_WS_FRAME)
    user32.SetWindowPos(hwnd, 0, mon["x"], mon["y"], mon["w"], mon["h"], _SWP_FRAMECHANGED | _SWP_NOZORDER)
    return style


def uncover(hwnd, style):
    user32 = ctypes.windll.user32
    user32.SetWindowLongW(hwnd, _GWL_STYLE, style)
    user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, _SWP_FRAMECHANGED | _SWP_NOZORDER | _SWP_NOMOVE | _SWP_NOSIZE)


_WS_CHILD, _WS_POPUP = 0x40000000, 0x80000000
_WS_CHROME = _WS_FRAME | 0x00080000 | 0x00020000 | 0x00010000   # + system menu, minimise / maximise box
_SWP_SHOWWINDOW = 0x0040


def _user32():
    """A private handle with 64-bit-safe signatures (the shared ctypes.windll.user32 is left untouched)."""
    u = ctypes.WinDLL("user32")
    u.GetWindowLongW.restype = ctypes.c_long
    u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    u.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    u.SetParent.restype = wintypes.HWND
    u.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
    u.GetWindow.restype = wintypes.HWND
    u.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [ctypes.c_uint]
    u.IsWindow.argtypes = [wintypes.HWND]
    return u


def process_window(pid):
    """The visible, unowned top-level window of a process (e.g. the Godot view), else None."""
    if sys.platform != "win32":
        return None
    u = _user32()
    found = []

    def check(hwnd, _data):
        owner = wintypes.DWORD()
        u.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(wintypes.HWND(hwnd)) and not u.GetWindow(hwnd, 4):  # GW_OWNER
            found.append(hwnd)
            return 0
        return 1

    proc = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, wintypes.LPARAM)(check)
    u.EnumWindows(proc, 0)
    return found[0] if found else None


def embed(child, parent):
    """Another process's window into ours (e.g. into a canvas): frameless child window filling the parent."""
    u = _user32()
    style = u.GetWindowLongW(child, _GWL_STYLE)
    u.SetWindowLongW(child, _GWL_STYLE, (style & ~(_WS_CHROME | _WS_POPUP)) | _WS_CHILD)
    u.SetParent(child, parent)
    fit(child, parent)


def fit(child, parent):
    """Stretch an embedded window over its parent's client area; False if it is gone."""
    u = _user32()
    if not u.IsWindow(child):
        return False
    r = wintypes.RECT()
    u.GetClientRect(parent, ctypes.byref(r))
    u.SetWindowPos(child, None, 0, 0, r.right, r.bottom, _SWP_FRAMECHANGED | _SWP_NOZORDER | _SWP_SHOWWINDOW)
    return True


def label(index, mon):
    return f"{index + 1}: {mon['w']}×{mon['h']}" + (" (elsődleges)" if mon["primary"] else "") + f"  {mon['device']}"


def find(device):
    """The monitor with this device name, the primary one if it is gone; None if none was chosen."""
    if not device:
        return None
    mons = monitors()
    for mon in mons:
        if mon["device"] == device:
            return mon
    return mons[0] if mons else None


def containing(x, y, mons=None):
    """The monitor this point is on (e.g. the centre of a window), else None."""
    for mon in monitors() if mons is None else mons:
        if mon["x"] <= x < mon["x"] + mon["w"] and mon["y"] <= y < mon["y"] + mon["h"]:
            return mon
    return None
