import csv
from datetime import datetime

import pytest

from tiktok_metrics import (
    STALE_AFTER, WIB, ViewerSession, format_duration, parse_username,
)


@pytest.mark.parametrize("seconds, text", [(0, "0:00:00"), (65, "0:01:05"), (3725, "1:02:05"), (-4, "0:00:00")])
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text


class Clock:
    """Fake monotonic + wall clock that move together."""

    def __init__(self):
        self.mono = 1000.0
        self.wall = datetime(2026, 11, 26, 13, 0, 0, tzinfo=WIB)

    def advance(self, seconds):
        from datetime import timedelta
        self.mono += seconds
        self.wall += timedelta(seconds=seconds)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def session(tmp_path, clock):
    return ViewerSession(
        "pubgmobile.esports.id", tmp_path, mono=lambda: clock.mono, wall=lambda: clock.wall,
    )


@pytest.mark.parametrize("raw, expected", [
    ("pubgmobile.esports.id", "pubgmobile.esports.id"),
    ("@pubgmobile.esports.id", "pubgmobile.esports.id"),
    ("  @Some_User  ", "Some_User"),
    ("https://www.tiktok.com/@pubgmobile.esports.id/live", "pubgmobile.esports.id"),
    ("www.tiktok.com/@pubgmobile.esports.id/live?lang=id", "pubgmobile.esports.id"),
    ("https://m.tiktok.com/@abc.def", "abc.def"),
])
def test_parse_username_accepts_names_and_live_urls(raw, expected):
    assert parse_username(raw) == expected


@pytest.mark.parametrize("raw", ["", "   ", "@", "a b", "https://evil.com/@x/live", "x" * 40, "bad/name", None])
def test_parse_username_rejects_garbage(raw):
    with pytest.raises(ValueError):
        parse_username(raw)


def test_empty_session_has_no_numbers(session):
    snap = session.snapshot(live=False)
    assert snap["current"] is None
    assert snap["peak"] is None
    assert snap["average"] is None
    assert snap["last_updated"] is None
    assert snap["stale"] is False
    assert snap["duration"] == 0


def test_peak_tracks_highest_received_value(session):
    for v in (100, 350, 200):
        session.record(v)
    snap = session.snapshot(live=True)
    assert snap["current"] == 200
    assert snap["peak"] == 350


def test_record_ignores_non_positive_and_non_int(session):
    session.record(500)
    for bad in (0, -3, None, "12", 1.5, True):
        session.record(bad)
    snap = session.snapshot(live=True)
    assert snap["current"] == 500
    assert snap["peak"] == 500


def test_average_is_mean_of_five_second_samples(session, clock):
    session.record(100)
    session.sample(live=True)
    clock.advance(5)
    session.record(300)
    session.sample(live=True)
    assert session.snapshot(live=True)["average"] == 200


def test_stale_after_no_update(session, clock):
    session.record(100)
    clock.advance(STALE_AFTER - 0.1)
    assert session.snapshot(live=True)["stale"] is False
    clock.advance(0.2)
    assert session.snapshot(live=True)["stale"] is True


def test_stale_and_offline_samples_are_gaps_not_filled(session, clock):
    session.record(100)
    session.sample(live=True)
    clock.advance(STALE_AFTER + 1)
    row = session.sample(live=True)
    assert row["viewers"] is None and row["flag"] == "stale"
    row = session.sample(live=False)
    assert row["viewers"] is None and row["flag"] == "offline"
    row = session.sample(live=False, down_flag="reconnecting")
    assert row["viewers"] is None and row["flag"] == "reconnecting"
    # Gaps do not drag the average down.
    assert session.snapshot(live=True)["average"] == 100


def test_samples_are_written_to_csv_with_wib_timestamps(session, clock):
    session.record(1234)
    session.sample(live=True)
    clock.advance(5)
    session.sample(live=False)
    with session.path.open(encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["timestamp_wib", "username", "viewers", "flag"]
    assert rows[1] == ["2026-11-26 13:00:00", "pubgmobile.esports.id", "1234", "ok"]
    assert rows[2] == ["2026-11-26 13:00:05", "pubgmobile.esports.id", "", "offline"]
    assert session.path.name.startswith("tiktok_pubgmobile.esports.id_")


def test_history_returns_points_since_seq(session, clock):
    session.record(10)
    session.sample(live=True)
    clock.advance(5)
    session.sample(live=True)
    points, nxt = session.history(0)
    assert [p["seq"] for p in points] == [0, 1]
    assert nxt == 2
    points, nxt = session.history(1)
    assert [p["seq"] for p in points] == [1]
    assert points[0]["t"] == "2026-11-26 13:00:05"


def test_history_holds_a_twelve_hour_event(session, clock):
    session.record(100)
    samples = int(12 * 3600 / 5)
    for _ in range(samples):
        session.sample(live=True)
    points, nxt = session.history(0)
    assert len(points) == samples and points[0]["seq"] == 0 and nxt == samples


def test_duration_counts_from_session_start(session, clock):
    clock.advance(65)
    assert session.snapshot(live=False)["duration"] == 65


def test_duration_freezes_when_session_ends(session, clock):
    clock.advance(30)
    session.end()
    clock.advance(100)
    session.end()   # second call does not move the end
    assert session.snapshot(live=False)["duration"] == 30


def test_last_updated_is_wib_string(session, clock):
    clock.advance(3)
    session.record(7)
    assert session.snapshot(live=True)["last_updated"] == "2026-11-26 13:00:03"
