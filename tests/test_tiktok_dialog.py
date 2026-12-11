"""Tk smoke test: the dialog builds, renders a monitor snapshot and closes cleanly."""
import pytest

tk = pytest.importorskip("tkinter")

from tests.test_tiktok_hub import FakeMonitor  # noqa: E402
from tiktok_dialog import TikTokDialog  # noqa: E402
from tiktok_hub import TikTokHub  # noqa: E402


class SnapMonitor(FakeMonitor):
    def snapshot(self):
        return {"username": self.username, "status": self.status, "stale": False, "current": 1500,
                "peak": 2000, "average": 1750, "duration": 65, "last_updated": "2026-11-26 13:00:03",
                "error": None, "started_at": "2026-11-26 13:00:00"}


@pytest.fixture
def root():
    try:
        r = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk unavailable: {str(exc)[:120]}")
    r.withdraw()
    yield r
    r.destroy()


def test_dialog_renders_rows_and_metrics(root, tmp_path):
    hub = TikTokHub(tmp_path, tmp_path / "links.json", monitor_factory=SnapMonitor)
    hub.start("B-TT", "someone")
    closed = []
    dlg = TikTokDialog(root, hub, ["A-YT", "B-TT"], on_close=lambda: closed.append(True))
    dlg._refresh_once()
    rows = dlg._rows
    assert rows["A-YT"]["status"].cget("text") == "-"
    assert rows["B-TT"]["status"].cget("text") == "Live"
    text = rows["B-TT"]["metrics"].cget("text")
    assert "@someone" in text and "1.500" in text and "2.000" in text and "0:01:05" in text
    assert rows["B-TT"]["var"].get() == "someone"
    dlg._close()
    assert closed == [True]
