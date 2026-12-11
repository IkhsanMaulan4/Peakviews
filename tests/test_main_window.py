"""The main window must be big enough for its own widgets at 125% display scaling."""

import pytest

tk = pytest.importorskip("tkinter")

import main  # noqa: E402
import storage  # noqa: E402
from tests.test_tiktok_hub import FakeMonitor  # noqa: E402
from tiktok_hub import TikTokHub  # noqa: E402

NAMES = [f"SOURCE-{i}-YT" for i in range(8)]


@pytest.fixture(scope="module")
def interpreter():
    """One Tcl interpreter for the module: starting one fails now and then on this setup."""
    try:
        master = tk.Tk()
    except tk.TclError as exc:
        pytest.skip(f"Tk unavailable: {str(exc)[:120]}")
    master.withdraw()
    master.tk.call("tk", "scaling", 120 / 72)  # fonts as on a 120 DPI (125%) display
    yield master
    master.destroy()


@pytest.fixture
def root(interpreter):
    window = tk.Toplevel(interpreter)
    window.attributes("-alpha", 0.0)  # mapped, so it has a real size, but not visible
    yield window
    window.destroy()


@pytest.fixture
def make_app(root, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "OUTPUT_DIR", tmp_path / "out")
    monkeypatch.setattr(main, "TIKTOK_LINKS_FILE", tmp_path / "links.json")
    monkeypatch.setattr(main, "SOURCES", list(NAMES))
    monkeypatch.setattr(storage, "SOURCES", list(NAMES))
    monkeypatch.setattr(main.PeakViewApp, "_capture_loop", lambda self: None)  # layout only
    monkeypatch.setattr(
        main, "TikTokHub", lambda out, links, on_change: TikTokHub(out, links, on_change, monitor_factory=FakeMonitor)
    )
    apps = []

    def build(count):
        application = main.PeakViewApp(root, {name: [0, 0, 1, 1] for name in NAMES[:count]})
        apps.append(application)
        return application

    yield build
    for application in apps:
        application._stop.set()
        application.thread.join(timeout=2)


def _assert_fits(root):
    root.update()
    assert root.winfo_width() >= root.winfo_reqwidth()
    assert root.winfo_height() >= root.winfo_reqheight()


@pytest.mark.parametrize("count", [2, 5, 8])
def test_window_fits_its_widgets(root, make_app, count):
    make_app(count)
    _assert_fits(root)


def test_window_grows_when_sources_are_added(root, make_app):
    app = make_app(2)
    app.regions = {name: [0, 0, 1, 1] for name in NAMES}
    app._set_active_sources(app._compute_active_sources())
    app._render()
    _assert_fits(root)
