"""The OCR debug window floats over the screen, so it must never appear in the app's own captures."""

import ctypes
import sys

import pytest

tk = pytest.importorskip("tkinter")

from debug_window import OcrDebugWindow  # noqa: E402

WDA_EXCLUDEFROMCAPTURE = 0x11


@pytest.mark.skipif(sys.platform != "win32", reason="Windows display affinity")
def test_debug_window_is_excluded_from_screen_capture():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk unavailable: {str(exc)[:120]}")
    try:
        root.withdraw()
        window = OcrDebugWindow(root, ["A"], on_close=lambda: None)
        window.update_idletasks()
        user32 = ctypes.windll.user32
        affinity = ctypes.c_uint(0)
        assert user32.GetWindowDisplayAffinity(user32.GetParent(window.winfo_id()), ctypes.byref(affinity))
        assert affinity.value == WDA_EXCLUDEFROMCAPTURE
    finally:
        root.destroy()
