"""Which PeakView source is fed by which TikTok username (no tkinter).

A source with a running monitor takes its value from TikTok instead of OCR. A
stopped monitor keeps its session so its numbers stay visible and exportable,
and its source stays on screen, but OCR (if calibrated) takes over again. Usernames are remembered per source in
tiktok_links.json so the UI can prefill them; nothing auto-starts on launch.
"""
import json
import threading
from pathlib import Path
from typing import Callable, Optional

from tiktok_live import STOPPED, TikTokMonitor
from tiktok_metrics import parse_username


class TikTokHub:
    def __init__(self, output_dir: Path, links_path: Path,
                 on_change: Optional[Callable[[], None]] = None,
                 monitor_factory=TikTokMonitor):
        self._output_dir = Path(output_dir)
        self._links_path = Path(links_path)
        self._on_change = on_change
        self._factory = monitor_factory
        self._lock = threading.RLock()
        self._links = self._load_links()
        self._monitors: dict = {}

    # --- queries ------------------------------------------------------------

    def links(self) -> dict:
        with self._lock:
            return dict(self._links)

    def monitor(self, source: str):
        with self._lock:
            return self._monitors.get(source)

    def monitored_sources(self) -> list:
        with self._lock:
            return list(self._monitors)

    def values(self) -> dict:
        """{source: live viewer count or None} for sources TikTok feeds right now.

        Stopped monitors are left out, so a calibrated source falls back to OCR."""
        with self._lock:
            monitors = dict(self._monitors)
        return {src: mon.fresh_value() for src, mon in monitors.items() if mon.status != STOPPED}

    def snapshot(self) -> dict:
        with self._lock:
            monitors = dict(self._monitors)
        return {src: mon.snapshot() for src, mon in monitors.items()}

    def export_path(self, source: str):
        mon = self.monitor(source)
        return mon.session.path if mon is not None else None

    # --- commands -----------------------------------------------------------

    def start(self, source: str, raw_username) -> str:
        """(Re)start monitoring `source`. Raises ValueError for a bad username."""
        username = parse_username(raw_username)
        monitor = self._factory(username, self._output_dir, on_change=self._notify)
        with self._lock:
            old = self._monitors.get(source)
            self._monitors[source] = monitor
            self._links[source] = username
            self._save_links()
        if old is not None:
            old.stop()
        monitor.start()
        self._notify()
        return username

    def stop(self, source: str) -> None:
        mon = self.monitor(source)
        if mon is not None:
            mon.stop()
            self._notify()

    def stop_all(self) -> None:
        with self._lock:
            monitors = list(self._monitors.values())
        for mon in monitors:
            mon.request_stop()
        for mon in monitors:
            mon.join()

    def reconfigure(self, new_sources: list, rename_map: Optional[dict] = None) -> None:
        """Follow the source editor: renames carry links/monitors, removals stop them."""
        rename_map = rename_map or {}
        inv = {new: old for old, new in rename_map.items()}
        with self._lock:
            new_links, new_monitors = {}, {}
            for src in new_sources:
                old = inv.get(src, src)
                if old in self._links:
                    new_links[src] = self._links[old]
                if old in self._monitors:
                    new_monitors[src] = self._monitors[old]
            dropped = [m for s, m in self._monitors.items() if m not in new_monitors.values()]
            self._links, self._monitors = new_links, new_monitors
            self._save_links()
        for mon in dropped:
            mon.stop()

    # --- internals ----------------------------------------------------------

    def _notify(self) -> None:
        if self._on_change is not None:
            try:
                self._on_change()
            except Exception:
                pass

    def _load_links(self) -> dict:
        try:
            data = json.loads(self._links_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        links = {}
        for src, raw in data.items():
            try:
                links[str(src)] = parse_username(raw)
            except ValueError:
                continue
        return links

    def _save_links(self) -> None:
        """Caller holds the lock."""
        try:
            self._links_path.write_text(json.dumps(self._links, indent=2), encoding="utf-8")
        except OSError:
            pass
