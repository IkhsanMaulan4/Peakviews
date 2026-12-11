"""Background TikTok LIVE connection for one username (no tkinter).

A TikTokMonitor owns a daemon thread running its own asyncio loop. It keeps
reconnecting until stop(): offline users are polled every OFFLINE_RETRY seconds
(so monitoring can start before a scheduled live begins), dropped connections
and errors retry with BACKOFF. The ViewerSession survives every reconnect.

The network layer is the `runner` coroutine, injected so tests never touch TikTok.
"""
import asyncio
import threading
from pathlib import Path
from typing import Callable, Optional

from tiktok_metrics import SAMPLE_INTERVAL, ViewerSession

CONNECTING = "connecting"
LIVE = "live"
RECONNECTING = "reconnecting"
OFFLINE = "offline"
ERROR = "error"
STOPPED = "stopped"

OFFLINE_RETRY = 30.0                # seconds between "is it live yet?" checks
BACKOFF = (2.0, 4.0, 8.0, 15.0, 30.0, 60.0)
STOP_TIMEOUT = 5.0

# The sign server (Euler Stream) is only hit when a connection opens. When it
# answers "rate limited", retrying early just extends the block, so wait as told.
RATE_LIMIT_DEFAULT = 120.0
RATE_LIMIT_MIN = 15.0
RATE_LIMIT_MAX = 900.0
_EPOCH_THRESHOLD = 1_000_000_000   # header values above this are unix timestamps


class StreamOffline(Exception):
    """The user exists but is not live right now."""


class RateLimited(Exception):
    """The sign server refused the connection; retry after `wait` seconds."""

    def __init__(self, wait: float):
        super().__init__(f"Rate limit sign server, coba lagi dalam {int(wait)} detik")
        self.wait = wait


def rate_limit_wait(headers, now: float) -> float:
    """Seconds to wait from a 429 response's headers, clamped to a sane range.

    RateLimit-Reset may be seconds-until-reset or a unix timestamp; Retry-After is seconds.
    """
    for name in ("RateLimit-Reset", "Retry-After"):
        raw = headers.get(name) if headers is not None else None
        if raw is None:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value > _EPOCH_THRESHOLD:
            value -= now
        return min(RATE_LIMIT_MAX, max(RATE_LIMIT_MIN, value))
    return RATE_LIMIT_DEFAULT


async def tiktok_runner(username: str, on_connected: Callable[[], None],
                        on_viewers: Callable[[int], None]) -> bool:
    """Connect via TikTokLive and stream until disconnected.

    Returns True when the host ended the live. Raises StreamOffline when the user
    is not live, any other exception on failure.
    """
    import time

    from TikTokLive import TikTokLiveClient
    from TikTokLive.client.errors import SignatureRateLimitError, UserOfflineError
    from TikTokLive.events import ConnectEvent, LiveEndEvent, RoomUserSeqEvent

    client = TikTokLiveClient(unique_id=username)
    ended = False

    async def handle_connect(_event):
        on_connected()

    async def handle_viewers(event):
        # RoomUserSeqEvent.total is the live viewer count (verified 2026-11 against
        # TikTok's room_info.user_count; the documented `viewer_count` is gone).
        try:
            on_viewers(int(event.total))
        except (TypeError, ValueError):
            pass

    async def handle_end(_event):
        nonlocal ended
        ended = True

    client.add_listener(ConnectEvent, handle_connect)
    client.add_listener(RoomUserSeqEvent, handle_viewers)
    client.add_listener(LiveEndEvent, handle_end)
    try:
        task = await client.start()
        await task
    except UserOfflineError as exc:
        raise StreamOffline() from exc
    except SignatureRateLimitError as exc:
        headers = exc.response.headers if exc.response is not None else {}
        raise RateLimited(rate_limit_wait(headers, time.time())) from exc
    finally:
        try:
            await client.disconnect(close_client=True)
        except Exception:
            pass
    return ended


class TikTokMonitor:
    def __init__(self, username: str, output_dir: Path, runner=tiktok_runner,
                 on_change: Optional[Callable[[], None]] = None,
                 sample_interval: float = SAMPLE_INTERVAL):
        self.username = username
        self.session = ViewerSession(username, output_dir)
        self._runner = runner
        self._on_change = on_change
        self._sample_interval = sample_interval
        self._lock = threading.Lock()
        self._status = CONNECTING
        self._error: Optional[str] = None
        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._stopping = threading.Event()

    # --- public, any thread ---------------------------------------------

    @property
    def status(self) -> str:
        with self._lock:
            return self._status

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        """One-shot: a stopped monitor is replaced, not restarted (see TikTokHub.start)."""
        if self.running or self._stopping.is_set():
            return
        self._thread = threading.Thread(
            target=self._thread_main, name=f"tiktok-{self.username}", daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self.request_stop()
        self.join()

    def request_stop(self) -> None:
        """Ask the thread to disconnect without waiting (stop many monitors in parallel)."""
        self._stopping.set()
        self.session.end()
        loop, event = self._loop, self._stop_event
        if loop is not None and event is not None:
            try:
                loop.call_soon_threadsafe(event.set)
            except RuntimeError:
                pass  # loop already closed
        self._set_status(STOPPED)

    def join(self) -> None:
        if self._thread is not None:
            self._thread.join(timeout=STOP_TIMEOUT)

    def fresh_value(self):
        return self.session.fresh_value(self.status == LIVE)

    def snapshot(self) -> dict:
        with self._lock:
            status, error = self._status, self._error
        snap = self.session.snapshot(status == LIVE)
        snap.update(status=status, error=error)
        return snap

    def history(self, since: int = 0):
        return self.session.history(since)

    # --- monitor thread --------------------------------------------------

    def _thread_main(self) -> None:
        try:
            asyncio.run(self._main())
        except Exception as exc:  # never let the thread die silently
            self._set_status(ERROR, str(exc) or type(exc).__name__)

    async def _main(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._stop_event = asyncio.Event()
        if self._stopping.is_set():
            return
        sampler = asyncio.create_task(self._sample_loop())
        try:
            await self._connect_loop()
        finally:
            sampler.cancel()
            await asyncio.gather(sampler, return_exceptions=True)

    async def _sample_loop(self) -> None:
        while True:
            await asyncio.sleep(self._sample_interval)
            status = self.status
            self.session.sample(status == LIVE, down_flag=status)

    async def _connect_loop(self) -> None:
        failures = 0
        while not self._stop_event.is_set():
            try:
                ended = await self._run_once()
            except StreamOffline:
                self._set_status(OFFLINE)
                failures = 0
                await self._pause(OFFLINE_RETRY)
                continue
            except asyncio.CancelledError:
                return
            except RateLimited as exc:
                self._set_status(ERROR, str(exc))
                await self._pause(exc.wait)
                continue
            except Exception as exc:
                self._set_status(ERROR, str(exc) or type(exc).__name__)
                await self._pause(BACKOFF[min(failures, len(BACKOFF) - 1)])
                failures += 1
                continue
            if self._stop_event.is_set():
                return
            if ended:
                self._set_status(OFFLINE)
                failures = 0
                await self._pause(OFFLINE_RETRY)
            else:
                self._set_status(RECONNECTING)
                await self._pause(BACKOFF[min(failures, len(BACKOFF) - 1)])
                failures += 1

    async def _run_once(self):
        """Run the runner until it returns, or until stop() cancels it.

        The status is left as is while connecting: CONNECTING on the first try,
        else OFFLINE / RECONNECTING / ERROR from the previous attempt."""
        task = asyncio.create_task(
            self._runner(self.username, self._on_connected, self._on_viewers)
        )
        stopper = asyncio.create_task(self._stop_event.wait())
        done, _ = await asyncio.wait({task, stopper}, return_when=asyncio.FIRST_COMPLETED)
        if task in done:
            stopper.cancel()
            return task.result()
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise asyncio.CancelledError()

    def _on_connected(self) -> None:
        self._set_status(LIVE)

    def _on_viewers(self, viewers: int) -> None:
        if self._stopping.is_set():
            return
        self.session.record(viewers)
        if self.status != LIVE:
            self._set_status(LIVE)

    async def _pause(self, seconds: float) -> None:
        try:
            await asyncio.wait_for(self._stop_event.wait(), timeout=seconds)
        except asyncio.TimeoutError:
            pass

    def _set_status(self, status: str, error: Optional[str] = None) -> None:
        with self._lock:
            if self._stopping.is_set() and status != STOPPED:
                return  # a late callback must not resurrect a stopped monitor
            if status == STOPPED and self._status == STOPPED:
                return
            if status != ERROR and status != STOPPED:
                error = None
            changed = (status, error) != (self._status, self._error)
            self._status, self._error = status, error
        if changed and self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                pass
