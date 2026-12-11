"""JSON payload builders for the local web UI. Pure functions, no tkinter, no HTTP."""
from dataclasses import dataclass, field
from typing import Callable, Optional

from report import _nonempty_segments, _segment_total

DEFAULT_GROUP = "Umum"


@dataclass
class WebContext:
    """Everything the web layer may read, plus the one thing it may change."""
    session: object                      # SessionState
    store: object                        # PeakStore
    timeline: object                     # TimelineTracker
    segments: list                       # live reference to segments.SEGMENTS
    sources: list                        # active source labels
    is_running: Callable[[], bool] = field(default=lambda: True)
    report_builder: Optional[Callable] = None   # () -> Path, may raise NoDataError
    tiktok: object = None                # TikTokHub, or None when unavailable
    all_sources: list = field(default_factory=list)  # every source label, linked or not


def group_of(name: str) -> str:
    """'Match 1 - Game #1 In Game' -> 'Match 1'; names without ' - ' -> 'Umum'."""
    head, sep, _ = name.partition(" - ")
    return head.strip() if sep and head.strip() else DEFAULT_GROUP


def build_state(ctx: WebContext) -> dict:
    segments = list(ctx.segments)
    index, name = ctx.session.snapshot()
    peaks = ctx.store.snapshot().get(name, {})
    viewers = ctx.timeline.latest()
    health = ctx.timeline.statuses()
    return {
        "segment": name,
        "index": index,
        "total": len(segments),
        "segments": [{"name": s, "group": group_of(s)} for s in segments],
        "sources": list(ctx.sources),
        "viewers": {src: viewers.get(src) for src in ctx.sources},
        "peaks": {src: peaks.get(src, 0) for src in ctx.sources},
        "health": {src: health.get(src, "ok") for src in ctx.sources},
        "running": bool(ctx.is_running()),
    }


def build_summary(ctx: WebContext) -> dict:
    peaks = ctx.store.snapshot()
    sources = list(ctx.sources)
    rows = []
    known = [s for s in ctx.segments if s in peaks]  # list is swapped before the store
    for seg in _nonempty_segments(peaks, sources, known):
        rows.append({
            "name": seg,
            "peaks": {src: peaks[seg].get(src, 0) for src in sources},
            "total": _segment_total(peaks, sources, seg),
        })
    return {"sources": sources, "segments": rows}


def build_timeline(ctx: WebContext, since: int) -> dict:
    points, nxt = ctx.timeline.history(since)
    return {"sources": list(ctx.sources), "points": points, "next": nxt}


def apply_segment(ctx: WebContext, body) -> tuple:
    """Returns (valid, changed). Only names present in the segment list are accepted."""
    if not isinstance(body, dict):
        return False, False
    name = body.get("name")
    action = body.get("action")
    if isinstance(name, str):
        if name not in ctx.segments:
            return False, False
        return True, ctx.session.set_by_name(name)
    if action == "next":
        return True, ctx.session.next()
    if action == "prev":
        return True, ctx.session.prev()
    return False, False


# --- TikTok LIVE ------------------------------------------------------------

def build_tiktok(ctx: WebContext) -> dict:
    hub = ctx.tiktok
    if hub is None:
        return {"enabled": False, "sources": []}
    links = hub.links()
    monitors = hub.snapshot()
    return {
        "enabled": True,
        "sources": [
            {"source": src, "username": links.get(src), "monitor": monitors.get(src)}
            for src in list(ctx.all_sources)
        ],
    }


def build_tiktok_history(ctx: WebContext, source: str, since: int):
    """Samples for one monitored source, or None when it has no monitor."""
    monitor = ctx.tiktok.monitor(source) if ctx.tiktok is not None else None
    if monitor is None:
        return None
    points, nxt = monitor.history(since)
    return {"source": source, "points": points, "next": nxt}


def tiktok_export_path(ctx: WebContext, source: str):
    if ctx.tiktok is None:
        return None
    path = ctx.tiktok.export_path(source)
    return path if path is not None and path.is_file() else None


def apply_tiktok(ctx: WebContext, body) -> Optional[str]:
    """Start/stop monitoring a source. Returns None on success, else an error code."""
    if ctx.tiktok is None or not isinstance(body, dict):
        return "invalid_action"
    action = body.get("action")
    if action not in ("start", "stop"):
        return "invalid_action"
    source = body.get("source")
    if not isinstance(source, str) or source not in ctx.all_sources:
        return "invalid_source"
    if action == "stop":
        ctx.tiktok.stop(source)
        return None
    try:
        ctx.tiktok.start(source, body.get("username"))
    except ValueError:
        return "invalid_username"
    return None
