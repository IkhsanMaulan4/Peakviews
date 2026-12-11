"""Serve the real web dashboard on loopback, fed by a control file instead of the screen.

The real app (window hidden), capture loop, peak store, timeline and web server run. Only screen
OCR and the TikTok network runner are replaced. Writes OUT/url.txt (a throwaway token) and reads
OUT/control.json about every 300 ms:
    {"values": {"A-YT": 1200, "B-YT": null}, "tiktok": 500, "stop": false}
Run it in the background; set "stop": true to shut it down.
"""

import argparse
import asyncio
import json
import urllib.error
import urllib.request

from _common import app_copy, evidence_dir, use_app

parser = argparse.ArgumentParser()
parser.add_argument("--out")
args = parser.parse_args()

OUT = evidence_dir("web", args.out)
APP = app_copy()
SOURCES = ["A-YT", "B-YT", "C-TT"]
SEGMENTS = ["Pembukaan", "Match 1 - Game #1 In Game", "Match 1 - Game #1 Post Game"]
(APP / "sources.json").write_text(json.dumps(SOURCES), encoding="utf-8")
(APP / "segments.json").write_text(json.dumps(SEGMENTS), encoding="utf-8")
use_app(APP)

CONTROL = OUT / "control.json"
state = {"values": {"A-YT": 1200, "B-YT": 850}, "tiktok": 500, "stop": False}
CONTROL.write_text(json.dumps(state), encoding="utf-8")

import tkinter as tk  # noqa: E402

import main  # noqa: E402
import tiktok_hub  # noqa: E402
import tiktok_live  # noqa: E402


async def fake_runner(username, on_connected, on_viewers):
    on_connected()
    while True:
        if state["tiktok"] is not None:
            on_viewers(int(state["tiktok"]))
        await asyncio.sleep(0.5)


def monitor(username, output_dir, on_change=None):
    return tiktok_live.TikTokMonitor(username, output_dir, runner=fake_runner, on_change=on_change)


class OfflineHub(tiktok_hub.TikTokHub):
    def __init__(self, *a, **k):
        super().__init__(*a, **{**k, "monitor_factory": monitor})


main.TikTokHub = OfflineHub
main.capture_all = lambda regions: {name: state["values"].get(name) for name in regions}

root = tk.Tk()
root.withdraw()
app = main.PeakViewApp(root, {"A-YT": [0, 0, 1, 1], "B-YT": [0, 0, 1, 1]})
server = app.web.ensure_started(lan=False)  # 127.0.0.1 only
(OUT / "url.txt").write_text(app.web.local_url(), encoding="utf-8")


def status_of(headers):
    request = urllib.request.Request(f"http://127.0.0.1:{server.port}/api/state", headers=headers)
    try:
        return urllib.request.urlopen(request, timeout=5).status
    except urllib.error.HTTPError as exc:
        return exc.code


def poll():
    try:
        state.update(json.loads(CONTROL.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass  # file is being rewritten; read it again next tick
    if state["stop"]:
        app._on_close()
        print("stopped cleanly", flush=True)
        return
    root.after(300, poll)


def self_check():
    codes = {
        "no-token": status_of({}),
        "wrong-token": status_of({"X-Token": "wrong"}),
        "foreign-host": status_of({"X-Token": server.token, "Host": "attacker.example"}),
        "valid-token": status_of({"X-Token": server.token}),
    }
    print(f"auth {codes}\nserving on 127.0.0.1:{server.port}; url in {OUT / 'url.txt'}", flush=True)


root.after(100, lambda: __import__("threading").Thread(target=self_check, daemon=True).start())
root.after(0, poll)
root.mainloop()
