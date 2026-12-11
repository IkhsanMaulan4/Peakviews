"""Drive the real PeakView GUI against counter windows this script owns.

Opens windows on the desktop and captures their screen rectangles: ask the user before running.
The user must leave mouse and keyboard alone while it runs (about 3 minutes).
"""

import argparse
import ctypes
import json
import subprocess
import sys
import time
import tkinter as tk
import urllib.request
from ctypes import wintypes

from _common import Results, app_copy, evidence_dir, use_app

parser = argparse.ArgumentParser()
parser.add_argument("--out")
args = parser.parse_args()

APP = app_copy()
(APP / "sources.json").write_text(json.dumps(["A-YT", "B-YT"]), encoding="utf-8")
(APP / "segments.json").write_text(json.dumps(["Seg Satu", "Seg Dua", "Seg Tiga"]), encoding="utf-8")
use_app(APP)

import mss  # noqa: E402
from PIL import Image  # noqa: E402

import capture  # noqa: E402
import main  # noqa: E402
import screen_utils  # noqa: E402

OUT = evidence_dir("gui", args.out)
R = Results("gui", OUT)
screen_utils.enable_dpi_awareness()
user32 = ctypes.windll.user32

root = tk.Tk()
root.withdraw()
COUNTER_W, COUNTER_H, COUNTER_X = 420, 80, 140
counters: dict = {}
prompts: list = []
errors: list = []


def add_counter(name, text):
    win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.attributes("-topmost", True)
    win.geometry(f"{COUNTER_W}x{COUNTER_H}+{COUNTER_X}+{260 + 130 * len(counters)}")
    label = tk.Label(win, text=text, bg="#0f0f0f", fg="white", font=("Arial", 26))
    label.pack(fill="both", expand=True)
    win.update()
    counters[name] = label
    return label


def region(name):
    label = counters[name]
    label.update()
    return [label.winfo_rootx(), label.winfo_rooty(), label.winfo_width(), label.winfo_height()]


def show(**values):
    for name, text in values.items():
        counters[name.replace("_", "-")].config(text=text)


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


def csv_rows():
    rows = []
    for path in sorted((APP / "output").glob("timeline_*.csv")):
        rows += path.read_text(encoding="utf-8").splitlines()
    return rows


def startup_smoke():
    """The real entry point, in its own process, from first window to window close."""
    if peak_view_windows():
        R.check("start.no-other-instance", False, "a Peak View window already exists; not touching it")
        raise SystemExit(R.finish())
    (APP / "calibration.json").write_text(json.dumps({name: region(name) for name in counters}), encoding="utf-8")
    started = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, str(APP / "main.py")], cwd=APP, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
    )
    windows = []
    while time.monotonic() - started < 30 and not windows and proc.poll() is None:
        pump(0.2)
        windows = peak_view_windows()
    R.check("start.window-appears", windows, f"after {time.monotonic() - started:.1f}s")
    pump(9)
    data = [row for row in csv_rows() if not row.startswith("timestamp")]
    R.check("start.captures-without-clicks", any(",1200,850," in row for row in data), data[-2:])
    for hwnd in windows:
        user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE, the title bar close button
    try:
        _, stderr = proc.communicate(timeout=15)
        R.check(
            "start.close-exits-cleanly",
            proc.returncode == 0 and "Traceback" not in stderr,
            f"exit={proc.returncode} stderr={stderr[-300:]!r}",
        )
    except subprocess.TimeoutExpired:
        proc.kill()  # our own child process
        R.check("start.close-exits-cleanly", False, "still running 15s after WM_CLOSE")


def grab(name, window):
    window.update()
    box = {
        "left": window.winfo_rootx(),
        "top": window.winfo_rooty(),
        "width": window.winfo_width(),
        "height": window.winfo_height(),
    }
    with mss.mss() as sct:
        raw = sct.grab(box)
    Image.frombytes("RGB", raw.size, raw.rgb).save(OUT / f"{name}.png")


def toplevel(title):
    for child in root.winfo_children():
        if isinstance(child, tk.Toplevel) and child.winfo_exists() and child.title() == title:
            return child
    return None


def widgets(parent, kind):
    for child in parent.winfo_children():
        if isinstance(child, kind):
            yield child
        yield from widgets(child, kind)


def button(parent, text):
    return next(w for w in widgets(parent, tk.Button) if w.cget("text") == text)


def press(text):
    button(root, text).invoke()


def calibrate_on_overlay(names):
    """Drag a box over each counter on the real calibration overlay, then press Enter."""
    overlay = toplevel("Calibration")
    if overlay is None:
        errors.append("calibration overlay did not open")
        return
    canvas = next(widgets(overlay, tk.Canvas))
    left, top, _, _ = screen_utils.virtual_screen()
    for name in names:
        x, y, w, h = region(name)
        overlay.lift()
        canvas.event_generate("<ButtonPress-1>", x=x - left, y=y - top)
        canvas.event_generate("<B1-Motion>", x=x - left + w, y=y - top + h, state=0x100)
        canvas.event_generate("<ButtonRelease-1>", x=x - left + w, y=y - top + h)
    canvas.focus_force()
    canvas.update()
    canvas.event_generate("<KeyPress-Return>")


def press_enter_on(title):
    overlay = toplevel(title)
    if overlay is None:
        errors.append(f"{title} did not open")
        return
    canvas = next(widgets(overlay, tk.Canvas))
    canvas.focus_force()
    canvas.update()
    canvas.event_generate("<KeyPress-Return>")


def edit_list(title, add=None, rename=None):
    dialog = toplevel(title)
    if dialog is None:
        errors.append(f"{title} did not open")
        return
    entries = list(widgets(dialog, tk.Entry))
    if rename:
        entry = next(e for e in entries if e.get() == rename[0])
        entry.delete(0, "end")
        entry.insert(0, rename[1])
    if add:
        button(dialog, "+ Add Source" if title == "Edit Sources" else "+ Add Segment").invoke()
        list(widgets(dialog, tk.Entry))[-1].insert(0, add)
    button(dialog, "Save").invoke()


def scenario(app, heartbeat):
    """Yields the number of seconds to wait before the next step."""
    seg = app.session.current_name

    def peaks():
        return app.store.get_current(seg())

    def latest():
        return app.timeline.latest()

    def state(src):
        label = app.live_labels[src]
        return app.live.get(src), label.cget("text"), label.cget("bg")

    yield 5
    R.check("capture.stable", app.live == {"A-YT": 1200, "B-YT": 850}, app.live)
    R.check("peak.initial", peaks() == {"A-YT": 1200, "B-YT": 850}, peaks())
    R.check("timeline.initial", latest() == {"A-YT": 1200, "B-YT": 850}, latest())
    grab("01-stable-app", root)

    show(A_YT="1,350")
    yield 5
    R.check("peak.normal-increase", peaks()["A-YT"] == 1350, peaks())

    show(A_YT="900")
    yield 6
    R.check(
        "peak.decrease-keeps-peak",
        peaks()["A-YT"] == 1350 and latest()["A-YT"] == 900,
        f"peak={peaks()['A-YT']} shown={latest()['A-YT']}",
    )

    show(B_YT="85,000 watching")
    yield 0.7
    seen = app.live.get("B-YT")
    show(B_YT="850 watching")
    yield 4
    R.check(
        "antispike.short-spike-rejected",
        peaks()["B-YT"] == 850 and latest()["B-YT"] == 850,
        f"raw seen={seen} peak={peaks()['B-YT']} shown={latest()['B-YT']}",
    )

    show(B_YT="2,000 watching")
    yield 6
    R.check(
        "antispike.sustained-jump-accepted",
        peaks()["B-YT"] == 2000 and latest()["B-YT"] == 2000,
        f"peak={peaks()['B-YT']} shown={latest()['B-YT']}",
    )

    rows_before = len(csv_rows())
    show(A_YT="")
    yield 2
    R.check(
        "dropout.held-under-5s",
        latest()["A-YT"] == 900 and app.timeline.status("A-YT") == "ok",
        f"shown={latest()['A-YT']} gui={state('A-YT')}",
    )
    yield 4.5
    R.check(
        "dropout.gap-after-5s",
        latest()["A-YT"] is None and app.timeline.status("A-YT") == "warn" and state("A-YT")[2] == "gold",
        f"shown={latest()['A-YT']} gui={state('A-YT')}",
    )
    R.check("dropout.other-source-unaffected", latest()["B-YT"] == 2000, state("B-YT"))
    R.check("dropout.peak-preserved", peaks()["A-YT"] == 1350, peaks())
    grab("02-one-source-warn", root)
    yield 10
    R.check(
        "dropout.error-after-15s", app.timeline.status("A-YT") == "error" and state("A-YT")[2] == "red", state("A-YT")
    )
    new_rows = csv_rows()[rows_before:]
    R.check(
        "dropout.csv-has-gap", any(",Seg Satu,,2000," in row and "A-YT:gap" in row for row in new_rows), new_rows[-2:]
    )
    show(A_YT="1,000")
    yield 3
    R.check(
        "dropout.recovery",
        latest()["A-YT"] == 1000 and state("A-YT")[2] != "red" and peaks()["A-YT"] == 1350,
        f"{state('A-YT')} peak={peaks()['A-YT']}",
    )

    show(A_YT="", B_YT="")
    yield 16
    R.check(
        "dropout.all-sources",
        latest() == {"A-YT": None, "B-YT": None} and state("A-YT")[2] == state("B-YT")[2] == "red",
        f"{state('A-YT')} {state('B-YT')}",
    )
    R.note("dropout.all-sources.status-bar", repr(app.status.get()))
    grab("03-all-sources-error", root)
    show(A_YT="1,000", B_YT="900 watching")
    yield 5
    R.check(
        "dropout.all-recover",
        latest() == {"A-YT": 1000, "B-YT": 900} and peaks()["B-YT"] == 2000,
        f"shown={latest()} peaks={peaks()}",
    )

    # Injected failures: the only two ways a whole capture cycle can fail.
    app.status.set("Ready")
    real_grab = capture._grab

    def broken_grab(sct, rect):
        raise OSError("injected grab failure")

    capture._grab = broken_grab
    yield 6.5
    R.note("capture-failure.every-region", f"status bar={app.status.get()!r} gui={state('A-YT')} {state('B-YT')}")
    grab("04-every-grab-fails", root)
    capture._grab = real_grab
    yield 2
    real_mss = capture.mss.mss

    def broken_mss():
        raise OSError("injected screen capture failure")

    capture.mss.mss = broken_mss
    yield 1.5
    R.check("capture-failure.screen-api-reported", app.status.get().startswith("Capture err"), repr(app.status.get()))
    capture.mss.mss = real_mss
    yield 2
    R.check("capture-failure.recovers", app.live == {"A-YT": 1000, "B-YT": 900}, app.live)
    R.note("capture-failure.status-after-recovery", repr(app.status.get()))

    first_peaks = peaks()
    press("Next >")
    show(A_YT="500", B_YT="400 watching")
    yield 6
    R.check(
        "segment.next-has-own-peaks",
        seg() == "Seg Dua" and app.seg_label.cget("text").endswith("Seg Dua"),
        f"{app.seg_label.cget('text')} peaks={peaks()}",
    )
    R.note("segment.peaks-right-after-switch", f"{peaks()} (live counters 500 and 400)")
    press("Reset Current")
    yield 4
    R.check("segment.reset-current", peaks() == {"A-YT": 500, "B-YT": 400}, peaks())
    press("< Prev")
    show(A_YT="900", B_YT="800 watching")
    yield 1
    R.check(
        "segment.prev-preserves-peaks",
        seg() == "Seg Satu" and peaks() == first_peaks,
        f"{peaks()} before={first_peaks}",
    )

    add_counter("C-YT", "3,000")
    root.after(700, lambda: edit_list("Edit Sources", add="C-YT"))
    press("Sources")
    yield 0.5
    R.check(
        "sources.add",
        json.loads((APP / "sources.json").read_text("utf-8")) == ["A-YT", "B-YT", "C-YT"],
        app.status.get(),
    )
    before = (APP / "calibration.json").read_text("utf-8")
    root.after(800, lambda: calibrate_on_overlay(["A-YT", "B-YT", "C-YT"]))
    press("Recalibrate")
    saved = json.loads((APP / "calibration.json").read_text("utf-8"))
    R.check(
        "calibration.overlay-saves",
        saved != json.loads(before)
        and list(saved) == ["A-YT", "B-YT", "C-YT"]
        and all(abs(saved[n][i] - region(n)[i]) <= 2 for n in saved for i in range(4)),
        saved,
    )
    yield 5
    R.check("capture.three-sources", app.live == {"A-YT": 900, "B-YT": 800, "C-YT": 3000}, app.live)
    grab("05-three-sources", root)

    root.after(800, lambda: press_enter_on("Edit Calibration"))
    press("Edit Boxes")
    after_edit = json.loads((APP / "calibration.json").read_text("utf-8"))
    R.check(
        "calibration.edit-boxes-round-trip",
        all(abs(after_edit[n][i] - saved[n][i]) <= 1 for n in saved for i in range(4)),
        after_edit,
    )

    peak_c = peaks()["C-YT"]
    root.after(700, lambda: edit_list("Edit Sources", rename=("C-YT", "C-TT")))
    press("Sources")
    counters["C-TT"] = counters.pop("C-YT")
    yield 3
    R.check(
        "sources.rename-keeps-calibration-and-peak",
        peaks().get("C-TT") == peak_c and "C-TT" in app.regions,
        f"{peaks()} regions={list(app.regions)}",
    )

    kept = peaks()
    root.after(900, lambda: edit_list("Edit Segments", add="Seg Empat", rename=("Seg Satu", "Seg Awal")))
    press("Segments")
    yield 1
    R.check(
        "segments.rename-and-add",
        seg() == "Seg Awal"
        and peaks() == kept
        and json.loads((APP / "segments.json").read_text("utf-8")) == ["Seg Awal", "Seg Dua", "Seg Tiga", "Seg Empat"],
        f"{seg()} {peaks()}",
    )

    press("Debug")
    yield 2
    debug = app.debug_window
    texts = [w.cget("text") for w in widgets(debug, tk.Label)] if debug else []
    R.check("debug.window-shows-votes", any("final: 900" in t for t in texts), texts[:4])
    R.check("debug.window-does-not-blank-counters", app.live == {"A-YT": 900, "B-YT": 800, "C-TT": 3000}, app.live)
    if debug:
        grab("06-debug", debug)
    press("Debug")

    press("TikTok")
    yield 1
    R.check(
        "tiktok.dialog-opens-without-connecting",
        app.tiktok_dialog is not None and not app.tiktok.monitored_sources(),
        "no monitor started",
    )
    if app.tiktok_dialog is not None:
        grab("07-tiktok-dialog", app.tiktok_dialog)
        app.tiktok_dialog.destroy()
        app.tiktok_dialog = None

    opened = []
    main.webbrowser.open = opened.append  # do not open the user's browser
    app.web.lan = False  # loopback only
    press("Go to web")
    yield 1
    server = app.web.server
    ok = server is not None and server.host == "127.0.0.1" and opened and server.token in opened[0]
    R.check("web.button-starts-loopback-server", ok, f"running={app.web.running}")
    if server is not None:
        request = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/state", headers={"X-Token": server.token})
        payload = json.loads(urllib.request.urlopen(request, timeout=5).read())
        R.check(
            "web.state-mirrors-gui",
            payload["segment"] == "Seg Awal" and payload["peaks"] == peaks(),
            {k: payload[k] for k in ("segment", "peaks", "viewers")},
        )
    if app.web_dialog is not None:
        app.web_dialog.destroy()
        app.web_dialog = None

    press("Export TXT")
    exported = sorted((APP / "output").glob("peak_*.txt"))[-1].read_text("utf-8")
    first = exported.splitlines()[1].split("\t")
    expected = [str(peaks()[s]) for s in ("A-YT", "B-YT", "C-TT")]
    R.check("export.txt-from-gui", first[0] == "Seg Awal" and first[1:4] == expected, first)
    main.messagebox.askyesno = lambda *a, **k: prompts.append(a[0]) or False  # skip "open the file now?"
    press("Report")
    reports = list((APP / "output").glob("laporan_peak_*.xlsx"))
    R.check("export.report-from-gui", reports and prompts, app.status.get())

    R.note(
        "gui.responsiveness",
        f"worst main-loop delay {max(heartbeat) * 1000:.0f} ms over {len(heartbeat)} ticks (modal dialogs included)",
    )
    app._on_close()
    R.check("shutdown.web-stops", not app.web.running)


def run_app():
    import calibration

    regions = calibration.load_calibration()
    R.check("calibration.persisted-across-process", regions and set(regions) == set(counters), regions)
    app = main.PeakViewApp(root, regions)
    root.deiconify()
    root.report_callback_exception = lambda *exc: errors.append(repr(exc[1]))

    heartbeat, last = [], [time.monotonic()]

    def beat():
        now = time.monotonic()
        heartbeat.append(max(0.0, now - last[0] - 0.1))
        last[0] = now
        root.after(100, beat)

    beat()
    steps = scenario(app, heartbeat)

    def step():
        try:
            delay = next(steps)
        except StopIteration:
            root.quit()
            return
        except Exception as exc:  # noqa: BLE001 - a Tk callback must record the failure, then stop the app
            R.check("harness.scenario", False, repr(exc))
            app._stop.set()
            app.web.stop()
            root.quit()
            return
        root.after(int(delay * 1000), step)

    root.after(0, step)
    root.after(300_000, root.quit)  # never leave windows behind
    root.mainloop()
    # Not a plain join: a capture thread waiting in root.after() only finishes if this
    # thread keeps answering Tcl events, even after the window is destroyed.
    deadline = time.monotonic() + 5
    while app.thread.is_alive() and time.monotonic() < deadline:
        root.tk.dooneevent(2)  # _tkinter.DONT_WAIT
        time.sleep(0.01)
    R.check("shutdown.capture-thread-stops", not app.thread.is_alive())


add_counter("A-YT", "1,200")
add_counter("B-YT", "850 watching")
left, top, width, height = screen_utils.primary_monitor()
R.note(
    "environment",
    f"primary monitor {width}x{height}, monitors={len(mss.mss().monitors) - 1}, system DPI={user32.GetDpiForSystem()}",
)
R.note("harness.stubs", "webbrowser.open and the 'open report now?' prompt are stubbed; capture failures are injected")
startup_smoke()
run_app()
R.check("gui.no-tk-callback-errors", not errors, errors)
sys.exit(R.finish())
