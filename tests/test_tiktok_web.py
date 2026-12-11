import pytest

import web_api
from tests.test_tiktok_hub import FakeMonitor
from tests.test_webserver import req, web_dir  # noqa: F401  (fixture)
from tests.webfixtures import SOURCES, make_context
from tiktok_hub import TikTokHub
from webserver import WebServer

ALL_SOURCES = SOURCES + ["CCC-TT"]


class CsvFakeMonitor(FakeMonitor):
    def __init__(self, username, output_dir, **kw):
        super().__init__(username, output_dir, **kw)
        output_dir.mkdir(parents=True, exist_ok=True)
        self.session.path.write_text("timestamp_wib,username,viewers,flag\n", encoding="utf-8")

    def history(self, since=0):
        points = [{"seq": 0, "t": "2026-11-26 13:00:00", "viewers": 10, "flag": "ok"},
                  {"seq": 1, "t": "2026-11-26 13:00:05", "viewers": None, "flag": "stale"}]
        return [p for p in points if p["seq"] >= since], 2


def tiktok_context(tmp_path, monkeypatch):
    ctx = make_context(tmp_path, monkeypatch)
    ctx.tiktok = TikTokHub(tmp_path / "out", tmp_path / "links.json", monitor_factory=CsvFakeMonitor)
    ctx.all_sources = list(ALL_SOURCES)
    return ctx


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    return tiktok_context(tmp_path, monkeypatch)


@pytest.fixture
def server(ctx, web_dir):  # noqa: F811
    srv = WebServer(ctx, web_dir, host="127.0.0.1")
    srv.start()
    yield srv
    srv.stop()


def test_build_tiktok_lists_every_source_with_link_and_monitor(ctx):
    ctx.tiktok.start("CCC-TT", "@someone")
    ctx.tiktok.monitor("CCC-TT").value = 900
    data = web_api.build_tiktok(ctx)
    assert data["enabled"] is True
    rows = {r["source"]: r for r in data["sources"]}
    assert list(rows) == ALL_SOURCES
    assert rows["CCC-TT"]["username"] == "someone"
    assert rows["CCC-TT"]["monitor"]["current"] == 900
    assert rows["AAA-YT"] == {"source": "AAA-YT", "username": None, "monitor": None}


def test_build_tiktok_without_hub_is_disabled(tmp_path, monkeypatch):
    ctx = make_context(tmp_path, monkeypatch)
    assert web_api.build_tiktok(ctx) == {"enabled": False, "sources": []}


def test_apply_tiktok_start_and_stop(ctx):
    assert web_api.apply_tiktok(ctx, {"action": "start", "source": "CCC-TT",
                                      "username": "https://www.tiktok.com/@abc/live"}) is None
    assert ctx.tiktok.links() == {"CCC-TT": "abc"}
    assert web_api.apply_tiktok(ctx, {"action": "stop", "source": "CCC-TT"}) is None
    assert ctx.tiktok.monitor("CCC-TT").stopped


@pytest.mark.parametrize("body, code", [
    ({"action": "start", "source": "NOPE", "username": "abc"}, "invalid_source"),
    ({"action": "start", "source": "CCC-TT", "username": "not a name"}, "invalid_username"),
    ({"action": "start", "source": "CCC-TT"}, "invalid_username"),
    ({"action": "explode", "source": "CCC-TT"}, "invalid_action"),
    ("start", "invalid_action"),
    (None, "invalid_action"),
])
def test_apply_tiktok_rejects_bad_input(ctx, body, code):
    assert web_api.apply_tiktok(ctx, body) == code
    assert ctx.tiktok.monitored_sources() == []


def test_build_tiktok_history(ctx):
    ctx.tiktok.start("CCC-TT", "abc")
    data = web_api.build_tiktok_history(ctx, "CCC-TT", 1)
    assert data == {"source": "CCC-TT", "points": [
        {"seq": 1, "t": "2026-11-26 13:00:05", "viewers": None, "flag": "stale"}], "next": 2}
    assert web_api.build_tiktok_history(ctx, "AAA-YT", 0) is None


# --- over HTTP ----------------------------------------------------------------

@pytest.mark.parametrize("path", ["/api/tiktok", "/api/tiktok/history?source=CCC-TT", "/api/tiktok.csv?source=CCC-TT"])
def test_tiktok_routes_need_token(server, path):
    assert req(server, path, token=None)[0] == 403


def test_tiktok_post_needs_token(server):
    status, _, _ = req(server, "/api/tiktok", "POST", {"action": "start", "source": "CCC-TT", "username": "a"},
                       token=None)
    assert status == 403
    assert server.ctx.tiktok.monitored_sources() == []


def test_tiktok_start_state_history_and_csv_over_http(server):
    status, body, _ = req(server, "/api/tiktok", "POST", {"action": "start", "source": "CCC-TT", "username": "@abc"})
    assert status == 200 and body["ok"] is True
    status, body, _ = req(server, "/api/tiktok")
    assert status == 200
    assert {r["source"]: r["username"] for r in body["sources"]}["CCC-TT"] == "abc"
    status, body, _ = req(server, "/api/tiktok/history?source=CCC-TT&since=0")
    assert status == 200 and body["next"] == 2
    status, data, hdrs = req(server, "/api/tiktok.csv?source=CCC-TT", raw=True)
    assert status == 200
    assert hdrs["Content-Type"].startswith("text/csv")
    assert "attachment" in hdrs["Content-Disposition"]
    assert data.startswith(b"timestamp_wib")


def test_tiktok_bad_post_is_400(server):
    status, body, _ = req(server, "/api/tiktok", "POST", {"action": "start", "source": "CCC-TT", "username": "a b"})
    assert status == 400 and body["error"] == "invalid_username"


def test_tiktok_csv_unknown_source_404(server):
    assert req(server, "/api/tiktok.csv?source=AAA-YT")[0] == 404
    assert req(server, "/api/tiktok/history?source=AAA-YT")[0] == 404
