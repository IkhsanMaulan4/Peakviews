"""Does every widget of the main window fit inside it? No window is visible and nothing is captured."""

import argparse
import json
import subprocess
import sys

from _common import Results, app_copy, evidence_dir, use_app

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--measure", nargs=2, metavar=("SOURCES", "AWARE"), help="internal: one measurement")
args = parser.parse_args()


def measure(count: int, dpi_aware: bool) -> dict:
    app_path = app_copy()
    names = [f"SRC-{i + 1}" for i in range(count)]
    (app_path / "sources.json").write_text(json.dumps(names), encoding="utf-8")
    use_app(app_path)
    import tkinter as tk

    import main
    import screen_utils

    if dpi_aware:
        screen_utils.enable_dpi_awareness()
    main.capture_all = lambda regions: {}  # no screen capture
    root = tk.Tk()
    root.attributes("-alpha", 0.0)  # mapped, so it has a real size, but not visible
    app = main.PeakViewApp(root, {name: [0, 0, 1, 1] for name in names})
    root.update()
    sizes = {
        "sources": count,
        "need": [root.winfo_reqwidth(), root.winfo_reqheight()],
        "have": [root.winfo_width(), root.winfo_height()],
        "pixels_per_inch": round(root.winfo_fpixels("1i")),
    }
    app._stop.set()
    root.destroy()
    return sizes


if args.measure:
    print(json.dumps(measure(int(args.measure[0]), args.measure[1] == "1")))
    sys.exit(0)

OUT = evidence_dir("layout", args.out)
R = Results("layout", OUT)
# DPI awareness is per process, so each case runs in its own. Unaware = what 100% scaling looks like.
for aware, label in (("0", "100-percent"), ("1", "system-dpi")):
    for count in (2, 5, 8):
        done = subprocess.run(
            [sys.executable, __file__, "--measure", str(count), aware], capture_output=True, text=True, timeout=60
        )
        if done.returncode:
            R.check(f"layout.{label}.{count}-sources", False, done.stderr[-300:])
            continue
        sizes = json.loads(done.stdout.splitlines()[-1])
        fits = sizes["need"][0] <= sizes["have"][0] and sizes["need"][1] <= sizes["have"][1]
        R.check(f"layout.{label}.{count}-sources", fits, sizes)
sys.exit(R.finish())
