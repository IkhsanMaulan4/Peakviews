"""tiktok_runner against the real TikTokLive 7.0.1 event and error classes, with a fake client.

No network, no credentials and no live stream. The fake client replaces TikTokLiveClient only, so the runner is
exercised with the genuine RoomUserSeqEvent, ConnectEvent, LiveEndEvent, UserOfflineError and
SignatureRateLimitError types. The opt-in live test in test_tiktok_integration.py stays the only network test.
"""

import asyncio
import importlib.metadata
import inspect
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import TikTokLive
from TikTokLive.client.errors import SignatureRateLimitError, UserOfflineError
from TikTokLive.events import ConnectEvent, LiveEndEvent, RoomUserSeqEvent

import tiktok_live
from tiktok_live import RateLimited, StreamOffline, tiktok_runner

# --- fake client ---------------------------------------------------------------------------------------------


class FakeClient:
    """Records listeners, then runs `script(client)` as the connection task."""

    script = None
    start_error = None
    disconnect_error = None
    instances = []

    def __init__(self, unique_id):
        self.unique_id = unique_id
        self.listeners = {}
        self.disconnect_calls = []
        FakeClient.instances.append(self)

    def add_listener(self, event_type, callback):
        self.listeners[event_type] = callback

    async def start(self):
        if FakeClient.start_error is not None:
            raise FakeClient.start_error

        async def run():
            if FakeClient.script is not None:
                await FakeClient.script(self)

        return asyncio.ensure_future(run())

    async def disconnect(self, close_client=False):
        self.disconnect_calls.append(close_client)
        if FakeClient.disconnect_error is not None:
            raise FakeClient.disconnect_error

    async def emit(self, event):
        await self.listeners[type(event)](event)


@pytest.fixture
def fake_client(monkeypatch):
    FakeClient.script = None
    FakeClient.start_error = None
    FakeClient.disconnect_error = None
    FakeClient.instances = []
    monkeypatch.setattr(TikTokLive, "TikTokLiveClient", FakeClient)
    return FakeClient


def run(username="someone"):
    seen = SimpleNamespace(connected=0, viewers=[])
    result = asyncio.run(
        tiktok_runner(username, lambda: setattr(seen, "connected", seen.connected + 1), seen.viewers.append)
    )
    return result, seen


def connect_event():
    return ConnectEvent(unique_id="someone", room_id=1)


# --- behavior ------------------------------------------------------------------------------------------------


def test_connect_and_viewer_events_reach_the_callbacks(fake_client):
    async def script(client):
        await client.emit(connect_event())
        await client.emit(RoomUserSeqEvent(total=120))
        await client.emit(RoomUserSeqEvent(total=150))

    fake_client.script = script
    ended, seen = run("someone")
    assert seen.connected == 1
    assert seen.viewers == [120, 150]
    assert ended is False
    assert fake_client.instances[0].unique_id == "someone"


def test_the_host_ending_the_live_is_reported_as_ended(fake_client):
    async def script(client):
        await client.emit(RoomUserSeqEvent(total=10))
        await client.emit(LiveEndEvent())

    fake_client.script = script
    ended, _ = run()
    assert ended is True


@pytest.mark.parametrize("bad_total", [None, "n/a", object()])
def test_an_unreadable_viewer_total_is_dropped_and_the_stream_goes_on(fake_client, bad_total):
    async def script(client):
        await client.listeners[RoomUserSeqEvent](SimpleNamespace(total=bad_total))
        await client.emit(RoomUserSeqEvent(total=77))

    fake_client.script = script
    _, seen = run()
    assert seen.viewers == [77]


def test_an_offline_user_is_reported_as_offline_not_as_an_error(fake_client):
    fake_client.start_error = UserOfflineError("not live")
    with pytest.raises(StreamOffline):
        run()


def test_the_client_is_closed_after_a_normal_run_and_after_a_failure(fake_client):
    run()
    assert fake_client.instances[0].disconnect_calls == [True]

    fake_client.start_error = RuntimeError("boom")
    with pytest.raises(RuntimeError, match="boom"):
        run()
    assert fake_client.instances[1].disconnect_calls == [True]


def test_an_error_while_closing_the_client_is_ignored(fake_client):
    fake_client.disconnect_error = RuntimeError("already closed")
    ended, _ = run()
    assert ended is False


def test_a_failure_inside_the_connection_task_propagates_to_the_monitor(fake_client):
    async def script(client):
        raise ConnectionError("socket dropped")

    fake_client.script = script
    with pytest.raises(ConnectionError, match="socket dropped"):
        run()


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        pytest.param({"Retry-After": "60"}, 60, id="seconds-from-retry-after"),
        pytest.param({"Retry-After": "1"}, tiktok_live.RATE_LIMIT_MIN, id="too-short-is-raised-to-the-minimum"),
        pytest.param({"Retry-After": "99999"}, tiktok_live.RATE_LIMIT_MAX, id="too-long-is-cut-to-the-maximum"),
        pytest.param({}, tiktok_live.RATE_LIMIT_DEFAULT, id="no-header-uses-the-default"),
    ],
)
def test_a_rate_limited_sign_server_asks_the_monitor_to_wait(fake_client, headers, expected):
    # The library formats its message from RateLimit-Remaining, so a real 429 always carries that header.
    response = httpx.Response(429, headers={"RateLimit-Remaining": "0", **headers})
    fake_client.start_error = SignatureRateLimitError(None, "Rate limited, retry in %s", response=response)
    with pytest.raises(RateLimited) as caught:
        run()
    assert caught.value.wait == pytest.approx(expected)


# --- dependency contract -------------------------------------------------------------------------------------


def test_installed_tiktoklive_matches_the_pinned_version():
    pinned = next(
        line.split("==")[1].strip()
        for line in (Path(__file__).resolve().parent.parent / "requirements.txt").read_text().splitlines()
        if line.lower().startswith("tiktoklive==")
    )
    assert importlib.metadata.version("TikTokLive") == pinned


def test_the_symbols_and_signatures_the_runner_relies_on_still_exist():
    """Fails loudly if a TikTokLive upgrade changes what tiktok_runner calls, before any live stream does."""
    client_cls = TikTokLive.TikTokLiveClient
    assert "unique_id" in inspect.signature(client_cls.__init__).parameters
    assert callable(client_cls.add_listener)
    assert inspect.iscoroutinefunction(client_cls.start)
    assert inspect.iscoroutinefunction(client_cls.disconnect)
    assert "close_client" in inspect.signature(client_cls.disconnect).parameters
    assert "total" in RoomUserSeqEvent.__dataclass_fields__
    assert issubclass(SignatureRateLimitError, Exception)
    assert issubclass(UserOfflineError, Exception)
    assert "response" in inspect.signature(SignatureRateLimitError.__init__).parameters
