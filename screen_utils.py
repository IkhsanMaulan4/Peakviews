"""Resolution / DPI / multi-monitor helpers shared by the GUI and calibration.

All coordinates here are physical pixels in the Windows *virtual desktop*
(origin = primary monitor top-left, other monitors may be negative). This is
the same space `mss` grabs from, so calibration boxes map 1:1 to captures.
"""
import ctypes
import sys

import mss


def enable_dpi_awareness() -> None:
    """Make this process DPI-aware BEFORE any Tk window is created.

    Without it Windows hands Tk virtualised (scaled) coordinates on displays
    set to 125%/150%, so calibration boxes drift away from what mss captures.
    Safe to call repeatedly; failures are ignored (older Windows / non-Windows).
    """
    if sys.platform != "win32":
        return
    try:  # Per-monitor v2: correct on mixed-DPI dual monitors (Win10 1703+)
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:  # Per-monitor v1 (Win 8.1+)
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return
    except Exception:
        pass
    try:  # System-DPI aware (Vista+)
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def exclude_from_capture(win) -> bool:
    """Keep a Tk window out of screen captures: `mss` then sees what is behind it.

    Returns False where Windows cannot do it (older than 10 version 2004).
    """
    if sys.platform != "win32":
        return False
    win.update_idletasks()  # the top-level wrapper window must exist
    user32 = ctypes.windll.user32
    return bool(user32.SetWindowDisplayAffinity(user32.GetParent(win.winfo_id()), 0x11))  # WDA_EXCLUDEFROMCAPTURE


def virtual_screen() -> tuple[int, int, int, int]:
    """(left, top, width, height) of the bounding box of ALL monitors."""
    with mss.mss() as sct:
        m = sct.monitors[0]
        return m["left"], m["top"], m["width"], m["height"]


def primary_monitor() -> tuple[int, int, int, int]:
    """(left, top, width, height) of the primary monitor."""
    with mss.mss() as sct:
        m = sct.monitors[1]
        return m["left"], m["top"], m["width"], m["height"]


def clamp_geometry(x: int, y: int, w: int, h: int) -> tuple[int, int]:
    """Shift (x, y) so a w*h window stays fully inside the virtual desktop."""
    vl, vt, vw, vh = virtual_screen()
    x = max(vl, min(x, vl + vw - w))
    y = max(vt, min(y, vt + vh - h))
    return x, y


def place_window(win, x: int, y: int, w: int | None = None, h: int | None = None) -> None:
    """Position `win` at (x, y), clamped on-screen. Size is kept as-is unless
    w/h are given (then they are applied too)."""
    win.update_idletasks()
    ww = w or win.winfo_reqwidth()
    wh = h or win.winfo_reqheight()
    x, y = clamp_geometry(int(x), int(y), ww, wh)
    size = f"{w}x{h}" if (w and h) else ""
    win.geometry(f"{size}{x:+d}{y:+d}")


def place_beside(win, parent, w: int | None = None, h: int | None = None) -> None:
    """Open `win` to the right of `parent` (on the same monitor when it fits),
    otherwise to its left, always clamped to the virtual desktop."""
    parent.update_idletasks()
    px, py = parent.winfo_rootx(), parent.winfo_rooty()
    pw = parent.winfo_width()
    win.update_idletasks()
    ww = w or win.winfo_reqwidth()
    vl, _, vw, _ = virtual_screen()
    x = px + pw + 10
    if x + ww > vl + vw:
        x = px - ww - 10
    place_window(win, x, py, w, h)
