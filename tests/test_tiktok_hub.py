import json

import pytest

from tiktok_hub import TikTokHub
from tiktok_live import LIVE, STOPPED


class FakeMonitor:
    def __init__(self, username, output_dir, **_kw):
        self.username = username
        self.started = False
        self.stopped = False
        self.value = None
        self.session = type("S", (), {"path": output_dir / f"tiktok_{username}.csv"})()

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def request_stop(self):
        self.stopped = True

    def join(self):
        pass

    @property
    def status(self):
        return STOPPED if self.stopped else LIVE

    def fresh_value(self):
        return None if self.stopped else self.value

    def snapshot(self):
        return {"username": self.username, "status": self.status, "current": self.value}

    def history(self, since=0):
        return [], 0


@pytest.fixture
def hub(tmp_path):
    return TikTokHub(tmp_path / "out", tmp_path / "tiktok_links.json", monitor_factory=FakeMonitor)


def test_start_parses_url_links_and_persists(hub, tmp_path):
    username = hub.start("MPL-TT", "https://www.tiktok.com/@pubgmobile.esports.id/live")
    assert username == "pubgmobile.esports.id"
    assert hub.links() == {"MPL-TT": "pubgmobile.esports.id"}
    saved = json.loads((tmp_path / "tiktok_links.json").read_text(encoding="utf-8"))
    assert saved == {"MPL-TT": "pubgmobile.esports.id"}
    assert hub.monitor("MPL-TT").started


def test_links_survive_reload(tmp_path):
    first = TikTokHub(tmp_path, tmp_path / "links.json", monitor_factory=FakeMonitor)
    first.start("A", "@user_a")
    second = TikTokHub(tmp_path, tmp_path / "links.json", monitor_factory=FakeMonitor)
    assert second.links() == {"A": "user_a"}
    assert second.monitored_sources() == []   # nothing auto-starts


def test_corrupt_links_file_is_ignored(tmp_path):
    path = tmp_path / "links.json"
    path.write_text("{not json", encoding="utf-8")
    hub = TikTokHub(tmp_path, path, monitor_factory=FakeMonitor)
    assert hub.links() == {}


def test_invalid_username_raises_and_changes_nothing(hub):
    with pytest.raises(ValueError):
        hub.start("A", "https://example.com/@x/live")
    assert hub.links() == {}
    assert hub.monitored_sources() == []


def test_restart_replaces_previous_monitor(hub):
    hub.start("A", "one")
    old = hub.monitor("A")
    hub.start("A", "two")
    assert old.stopped
    assert hub.monitor("A").username == "two"


def test_values_only_for_monitored_sources(hub):
    hub.start("A", "one")
    hub.monitor("A").value = 1500
    assert hub.values() == {"A": 1500}
    hub.stop("A")
    # Stopped monitors keep their session (for export) and their place on screen,
    # but no longer feed the source, so OCR can take over again.
    assert hub.values() == {}
    assert hub.monitored_sources() == ["A"]


def test_reconfigure_follows_renames_and_drops_removed(hub):
    hub.start("A", "one")
    hub.start("B", "two")
    hub.reconfigure(["A2"], {"A": "A2"})
    assert hub.links() == {"A2": "one"}
    assert hub.monitored_sources() == ["A2"]
    assert hub.monitor("A2").username == "one"


def test_stop_all(hub):
    hub.start("A", "one")
    hub.start("B", "two")
    hub.stop_all()
    assert hub.monitor("A").stopped and hub.monitor("B").stopped


def test_export_path_for_session(hub):
    assert hub.export_path("A") is None
    hub.start("A", "one")
    assert hub.export_path("A").name == "tiktok_one.csv"
