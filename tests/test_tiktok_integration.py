"""Real TikTok connection. Opt-in: it needs internet and a user who is live now.

    $env:PEAKVIEW_LIVE_TEST = "pubgmobile.esports.id"
    peakview-env\\Scripts\\python -m pytest tests/test_tiktok_integration.py -v
"""
import os
import time

import pytest

from tiktok_live import LIVE, OFFLINE, TikTokMonitor

USERNAME = os.environ.get("PEAKVIEW_LIVE_TEST")

pytestmark = [
    pytest.mark.live_tiktok,
    pytest.mark.skipif(not USERNAME, reason="set PEAKVIEW_LIVE_TEST=<live username>"),
]


def test_real_live_stream_reports_actual_viewer_count(tmp_path):
    mon = TikTokMonitor(USERNAME, tmp_path, sample_interval=1.0)
    mon.start()
    try:
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            snap = mon.snapshot()
            if snap["status"] == OFFLINE:
                pytest.skip(f"@{USERNAME} is not live right now")
            if snap["status"] == LIVE and snap["current"]:
                break
            time.sleep(0.5)
        snap = mon.snapshot()
        assert snap["status"] == LIVE, snap
        assert isinstance(snap["current"], int) and snap["current"] > 0
        assert snap["peak"] >= snap["current"]
        time.sleep(2.5)
        assert any(p["viewers"] for p in mon.history(0)[0])
    finally:
        mon.stop()
    assert mon.session.path.exists()
