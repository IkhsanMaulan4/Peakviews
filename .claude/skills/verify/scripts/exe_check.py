"""Start a built PeakView.exe, let it read one counter window of ours, close it.

Opens windows and captures the counter's rectangle: ask the user before running.
    exe_check.py <folder with PeakView.exe, built into a temporary directory>
The folder gets config files and an output/ folder, so never pass dist/.
"""

import argparse
import ctypes
import json
import subprocess
import sys
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path

from _common import REPO, Results, evidence_dir

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("--out")
args = parser.parse_args()
folder = args.folder.resolve()
if folder.is_relative_to(REPO):
    parser.error("refusing to write into a build inside the repository")
sys.path.insert(0, str(REPO))

import screen_utils  # noqa: E402

OUT = evidence_dir("exe", args.out)
R = Results("exe", OUT)
screen_utils.enable_dpi_awareness()
user32 = ctypes.windll.user32


def peak_view_windows():
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        title = ctypes.create_unicode_buffer(64)
        user32.GetWindowTextW(hwnd, title, 64)
        if title.value == "Peak View" and user32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True

    user32.EnumWindows(visit, 0)
    return found


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        root.update()
        time.sleep(0.02)


if peak_view_windows():
    R.check("exe.no-other-instance", False, "a Peak View window already exists; not touching it")
    sys.exit(R.finish())

root = tk.Tk()
root.overrideredirect(True)
root.attributes("-topmost", True)
root.geometry("420x80+140+260")
label = tk.Label(root, text="4,321 watching", bg="#0f0f0f", fg="white", font=("Arial", 26))
label.pack(fill="both", expand=True)
root.update()

region = [label.winfo_rootx(), label.winfo_rooty(), label.winfo_width(), label.winfo_height()]
(folder / "sources.json").write_text(json.dumps(["EXE-YT"]), encoding="utf-8")
(folder / "calibration.json").write_text(json.dumps({"EXE-YT": region}), encoding="utf-8")

started = time.monotonic()
proc = subprocess.Popen([str(folder / "PeakView.exe")], cwd=folder)
try:
    windows = []
    while time.monotonic() - started < 60 and not windows and proc.poll() is None:
        pump(0.2)
        windows = peak_view_windows()
    R.check("exe.window-appears", windows, f"after {time.monotonic() - started:.1f}s, exit={proc.poll()}")
    pump(12)
    rows = [
        line
        for path in (folder / "output").glob("timeline_*.csv")
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    R.check("exe.bundled-ocr-reads-counter", any(",4321," in row for row in rows), rows[-2:])
    for hwnd in windows:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
    try:
        R.check("exe.close-exits-cleanly", proc.wait(timeout=20) == 0, f"exit={proc.returncode}")
    except subprocess.TimeoutExpired:
        R.check("exe.close-exits-cleanly", False, "still running 20s after WM_CLOSE")
finally:
    if proc.poll() is None:
        proc.kill()  # our own child
sys.exit(R.finish())
