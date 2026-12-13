"""GUI wiring: a TikTok-fed source becomes active without calibration and skips OCR."""
import tkinter as tk

import pytest

import main
from tests.test_tiktok_hub import FakeMonitor
from tiktok_hub import TikTokHub

pytestmark = pytest.mark.gui

if len(main.SOURCES) < 2:
    pytest.skip("needs two sources", allow_module_level=True)
OCR_SRC, TT_SRC = main.SOURCES[0], main.SOURCES[1]


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = tk.Tk()
    root.withdraw()
    monkeypatch.setattr(main, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(main, "TIKTOK_LINKS_FILE", tmp_path / "links.json")
    monkeypatch.setattr(main, "TikTokHub", lambda out, links, on_change: TikTokHub(
        out, links, on_change=on_change, monitor_factory=FakeMonitor))
    ocr_calls = []
    monkeypatch.setattr(main, "capture_all", lambda regions: ocr_calls.append(dict(regions)) or {
        s: 111 for s in regions})
    application = main.PeakViewApp(root, {OCR_SRC: {"left": 0, "top": 0, "width": 10, "height": 10}})
    application.ocr_calls = ocr_calls
    yield application
    application._stop.set()
    application.thread.join(timeout=2)
    root.destroy()


def test_tiktok_source_activates_and_bypasses_ocr(app):
    assert app.active_sources == [OCR_SRC]
    app.tiktok.start(TT_SRC, "someone")
    app.tiktok.monitor(TT_SRC).value = 4321
    app._on_tiktok_changed()
    assert app.active_sources == [OCR_SRC, TT_SRC]
    assert set(app.live_labels) == {OCR_SRC, TT_SRC}

    app.ocr_calls.clear()
    # The capture thread hops onto Tk via after(), which needs a running mainloop.
    ticks = [0]

    def check():
        ticks[0] += 1
        if app.live.get(TT_SRC) == 4321 and app.ocr_calls or ticks[0] > 60:
            app._stop.set()
        # Leave the mainloop only once the capture thread has ended: its after() raises when no mainloop runs.
        if app._stop.is_set() and not app.thread.is_alive():
            app.root.quit()
        else:
            app.root.after(50, check)

    app.root.after(50, check)
    app.root.mainloop()
    assert app.live[TT_SRC] == 4321, (app.status.get(), app.live)
    assert app.live[OCR_SRC] == 111
    assert all(TT_SRC not in regions for regions in app.ocr_calls)

    app._render()
    assert app.live_labels[TT_SRC].cget("text").startswith(f"{TT_SRC}*")

    app.tiktok.stop(TT_SRC)
    app._on_tiktok_changed()
    assert TT_SRC in app.active_sources          # stays on screen after Stop
    app._render()
    assert not app.live_labels[TT_SRC].cget("text").startswith(f"{TT_SRC}*")
