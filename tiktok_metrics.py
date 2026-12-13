"""Viewer metrics for one TikTok LIVE monitoring session (no network, no tkinter).

Every viewer update from TikTok goes through record(); sample() is called every
SAMPLE_INTERVAL seconds and writes one CSV row. When no update arrived for
STALE_AFTER seconds, or the stream is offline, the sample is an empty gap: the
log never invents numbers for periods TikTok did not report.
"""
import csv
import re
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

WIB = timezone(timedelta(hours=7), "WIB")
SAMPLE_INTERVAL = 5.0   # seconds between recorded samples
STALE_AFTER = 15.0      # seconds without an update before data counts as stale
HISTORY_MAX = 8640      # in-memory samples for the live chart (12h at SAMPLE_INTERVAL)

FLAG_OK = "ok"
FLAG_STALE = "stale"
FLAG_OFFLINE = "offline"

_USERNAME = re.compile(r"[A-Za-z0-9._]{1,24}")
_TIME_FMT = "%Y-%m-%d %H:%M:%S"


def parse_username(raw) -> str:
    """'user', '@user' or a tiktok.com/@user/live URL -> 'user'. Raises ValueError."""
    if not isinstance(raw, str):
        raise ValueError("username kosong")
    text = raw.strip()
    if "/" in text:
        parts = urlsplit(text if "://" in text else f"https://{text}")
        host = (parts.hostname or "").lower()
        if host != "tiktok.com" and not host.endswith(".tiktok.com"):
            raise ValueError("URL bukan tiktok.com")
        segment = next((p for p in parts.path.split("/") if p.startswith("@")), "")
        text = segment
    text = text.removeprefix("@")
    if not _USERNAME.fullmatch(text):
        raise ValueError("username TikTok tidak valid")
    return text


def format_duration(seconds: int) -> str:
    """3725 -> '1:02:05', 65 -> '0:01:05'."""
    seconds = max(0, int(seconds))
    return f"{seconds // 3600}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def _wib_now() -> datetime:
    return datetime.now(WIB)


class ViewerSession:
    """Current / peak / average / duration for one username, plus its CSV log."""

    def __init__(self, username: str, output_dir: Path, mono=time.monotonic, wall=_wib_now):
        self.username = username
        self._mono = mono
        self._wall = wall
        self._lock = threading.Lock()
        self._started_mono = mono()
        self._ended_mono = None
        started = wall()
        self.started_at = started.strftime(_TIME_FMT)
        stamp = started.strftime("%Y-%m-%d_%H%M%S")
        self.path = Path(output_dir) / f"tiktok_{username}_{stamp}.csv"
        self._current = None
        self._peak = None
        self._last_mono = None
        self._last_wall = None
        self._sample_sum = 0
        self._sample_count = 0
        self._history = deque(maxlen=HISTORY_MAX)
        self._next_seq = 0

    def record(self, viewers) -> None:
        """A viewer count received from TikTok."""
        if type(viewers) is not int or viewers <= 0:
            return
        with self._lock:
            self._current = viewers
            self._peak = viewers if self._peak is None else max(self._peak, viewers)
            self._last_mono = self._mono()
            self._last_wall = self._wall()

    def sample(self, live: bool, down_flag: str = FLAG_OFFLINE) -> dict:
        """Record one SAMPLE_INTERVAL point from the latest data and append it to the CSV.

        down_flag names the gap when not live (offline, connecting, reconnecting, error)."""
        with self._lock:
            if not live:
                value, flag = None, down_flag
            elif self._is_stale():
                value, flag = None, FLAG_STALE
            else:
                value, flag = self._current, FLAG_OK
            if value is not None:
                self._sample_sum += value
                self._sample_count += 1
            row = {
                "seq": self._next_seq,
                "t": self._wall().strftime(_TIME_FMT),
                "viewers": value,
                "flag": flag,
            }
            self._next_seq += 1
            self._history.append(row)
        self._append_csv(row)
        return row

    def snapshot(self, live: bool) -> dict:
        with self._lock:
            average = round(self._sample_sum / self._sample_count) if self._sample_count else None
            return {
                "username": self.username,
                "started_at": self.started_at,
                "current": self._current,
                "peak": self._peak,
                "average": average,
                "duration": int((self._ended_mono or self._mono()) - self._started_mono),
                "last_updated": self._last_wall.strftime(_TIME_FMT) if self._last_wall else None,
                "stale": bool(live) and self._is_stale(),
            }

    def end(self) -> None:
        """Monitoring stopped: freeze the duration (first call wins)."""
        with self._lock:
            if self._ended_mono is None:
                self._ended_mono = self._mono()

    def fresh_value(self, live: bool):
        """Latest count if it is live and not stale, else None (never a held-over number)."""
        with self._lock:
            if not live or self._is_stale():
                return None
            return self._current

    def history(self, since: int = 0):
        with self._lock:
            return [dict(p) for p in self._history if p["seq"] >= since], self._next_seq

    def _is_stale(self) -> bool:
        """Caller holds the lock. No update yet is 'waiting', not stale."""
        if self._last_mono is None:
            return False
        return self._mono() - self._last_mono >= STALE_AFTER

    def _append_csv(self, row) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new_file = not self.path.exists()
            with self.path.open("a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                if new_file:
                    writer.writerow(["timestamp_wib", "username", "viewers", "flag"])
                viewers = "" if row["viewers"] is None else row["viewers"]
                writer.writerow([row["t"], self.username, viewers, row["flag"]])
        except OSError:
            pass  # disk hiccup: keep monitoring, the next sample retries
