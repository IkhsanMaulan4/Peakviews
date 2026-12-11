import asyncio
import threading
import time

import pytest

import tiktok_live
from tiktok_live import (
    CONNECTING, ERROR, LIVE, OFFLINE, RECONNECTING, StreamOffline, TikTokMonitor,
)


def wait_for(predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


@pytest.fixture(autouse=True)
def fast_timings(monkeypatch):
    monkeypatch.setattr(tiktok_live, "OFFLINE_RETRY", 0.05)
    monkeypatch.setattr(tiktok_live, "BACKOFF", (0.02, 0.04))


class ScriptedRunner:
    """Each call pops the next step: 'offline', an exception, or a list of viewer counts
    (connect, emit them, then disconnect). 'hold' stays connected until cancelled."""

    def __init__(self, steps):
        self.steps = list(steps)
        self.calls = 0
        self.cancelled = threading.Event()

    async def __call__(self, username, on_connected, on_viewers):
        self.calls += 1
        step = self.steps.pop(0) if self.steps else "hold"
        if step == "offline":
            raise StreamOffline()
        if isinstance(step, Exception):
            raise step
        on_connected()
        if step == "hold":
            try:
                await asyncio.sleep(3600)
            except asyncio.CancelledError:
                self.cancelled.set()
                raise
        for value in step:
            on_viewers(value)
            await asyncio.sleep(0)
        return step == [] or False


def make(tmp_path, runner, **kw):
    return TikTokMonitor("someone", tmp_path, runner=runner, sample_interval=0.02, **kw)


def test_connects_and_reports_live_viewers(tmp_path):
    runner = ScriptedRunner([[100, 250], "hold"])
    mon = make(tmp_path, runner)
    mon.start()
    try:
        assert wait_for(lambda: mon.status == LIVE and mon.snapshot()["peak"] == 250)
        assert mon.fresh_value() == 250
    finally:
        mon.stop()


def test_reconnect_keeps_session_history(tmp_path):
    runner = ScriptedRunner([[500], [300], "hold"])
    mon = make(tmp_path, runner)
    mon.start()
    try:
        assert wait_for(lambda: runner.calls >= 3 and mon.status == LIVE)
        snap = mon.snapshot()
        assert snap["peak"] == 500          # data from before the drop survives
        assert snap["current"] == 300
    finally:
        mon.stop()


def test_offline_user_is_polled_until_live(tmp_path):
    runner = ScriptedRunner(["offline", "offline", [42], "hold"])
    seen = []
    mon = make(tmp_path, runner, on_change=lambda: seen.append(mon.status))
    assert mon.status == CONNECTING
    mon.start()
    try:
        assert wait_for(lambda: mon.snapshot()["current"] == 42)
        assert seen[0] == OFFLINE
        assert LIVE in seen
    finally:
        mon.stop()


def test_errors_are_reported_and_retried(tmp_path):
    runner = ScriptedRunner([RuntimeError("sign server down"), "hold"])
    seen = []
    mon = make(tmp_path, runner, on_change=lambda: seen.append((mon.status, mon.snapshot()["error"])))
    mon.start()
    try:
        assert wait_for(lambda: mon.status == LIVE)
        assert (ERROR, "sign server down") in seen
        assert mon.snapshot()["error"] is None   # cleared once live again
    finally:
        mon.stop()


def test_disconnect_after_live_shows_reconnecting(tmp_path):
    runner = ScriptedRunner([[10], "hold"])
    seen = []
    mon = make(tmp_path, runner, on_change=lambda: seen.append(mon.status))
    mon.start()
    try:
        assert wait_for(lambda: runner.calls >= 2 and mon.status == LIVE)
        assert RECONNECTING in seen
    finally:
        mon.stop()


def test_stop_cancels_connection_and_is_idempotent(tmp_path):
    runner = ScriptedRunner(["hold"])
    mon = make(tmp_path, runner)
    mon.start()
    assert wait_for(lambda: mon.status == LIVE)
    mon.stop()
    assert runner.cancelled.is_set()
    assert not mon.running
    assert mon.fresh_value() is None
    mon.stop()


def test_samples_are_written_while_monitoring(tmp_path):
    runner = ScriptedRunner([[77], "hold"])
    mon = make(tmp_path, runner)
    mon.start()
    try:
        assert wait_for(lambda: any(p["viewers"] == 77 for p in mon.history(0)[0]))
    finally:
        mon.stop()
    assert mon.session.path.exists()


NOW = 1_800_000_000.0   # a realistic unix time


@pytest.mark.parametrize("headers, expected", [
    ({"RateLimit-Reset": "120"}, 120),                    # seconds until reset
    ({"RateLimit-Reset": str(int(NOW) + 300)}, 300),      # unix timestamp
    ({"Retry-After": "45"}, 45),
    ({}, tiktok_live.RATE_LIMIT_DEFAULT),
    ({"RateLimit-Reset": "garbage"}, tiktok_live.RATE_LIMIT_DEFAULT),
    ({"RateLimit-Reset": "1"}, tiktok_live.RATE_LIMIT_MIN),
    ({"RateLimit-Reset": "99999"}, tiktok_live.RATE_LIMIT_MAX),
])
def test_rate_limit_wait_reads_headers(headers, expected):
    assert tiktok_live.rate_limit_wait(headers, now=NOW) == expected


def test_rate_limit_waits_as_told_before_retrying(tmp_path, monkeypatch):
    monkeypatch.setattr(tiktok_live, "BACKOFF", (0.0,))
    runner = ScriptedRunner([tiktok_live.RateLimited(0.3), "hold"])
    seen = []
    mon = make(tmp_path, runner, on_change=lambda: seen.append((mon.status, mon.snapshot()["error"])))
    mon.start()
    try:
        assert wait_for(lambda: runner.calls == 1 and mon.status == ERROR)
        time.sleep(0.15)
        assert runner.calls == 1          # still waiting out the limit, not hammering
        assert wait_for(lambda: mon.status == LIVE)
        assert any(s == ERROR and "rate limit" in (e or "").lower() for s, e in seen)
    finally:
        mon.stop()


def test_gap_samples_name_the_real_status(tmp_path):
    runner = ScriptedRunner(["offline", "offline", "offline", "hold"])
    mon = make(tmp_path, runner)
    mon.start()
    try:
        assert wait_for(lambda: any(p["flag"] == OFFLINE for p in mon.history(0)[0]))
    finally:
        mon.stop()
    flags = {p["flag"] for p in mon.history(0)[0]}
    assert flags <= {CONNECTING, OFFLINE, "ok", LIVE}
    assert "stale" not in flags
