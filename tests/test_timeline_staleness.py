"""A source that stops being read must show as missing, not as its last number (defect D4).

Covers every consumer of the cleaned series: latest(), the live-chart history, the CSV, the web payloads and the
Excel report. The clock is faked, so nothing sleeps.
"""

import csv
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook

import timeline
import web_api
from report import generate_report
from timeline import FLAG_GAP, FLAG_HELD, SeriesCleaner, TimelineTracker


class Clock:
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def time(self):
        return self.now


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(timeline, "time", fake)
    monkeypatch.setattr(timeline, "LOG_INTERVAL", 0.0)  # record every feed
    return fake


@pytest.fixture
def tracker(tmp_path, clock):
    return TimelineTracker(tmp_path, "t", ["A", "B"])


def feed(tracker, clock, a, b=2000, reads=1, step=0.3):
    for _ in range(reads):
        clock.now += step
        tracker.feed("S1", {"A": a, "B": b})


def last_point(tracker):
    points, _ = tracker.history()
    return points[-1]["values"]


def last_row(tracker):
    with tracker.path.open(newline="", encoding="utf-8") as f:
        return list(csv.reader(f))[-1]


# --- the cleaner ---------------------------------------------------------------------------------------------


def test_a_missing_read_is_flagged_as_held():
    cleaner = SeriesCleaner()
    for _ in range(7):
        cleaner.push(1000)
    assert cleaner.push(None) == (1000, FLAG_HELD)


def test_missing_reads_do_not_confirm_a_pending_jump():
    cleaner = SeriesCleaner()
    for _ in range(10):
        cleaner.push(1000)
    for _ in range(5):  # the fifth read makes the jump the window's median: first of three confirmations
        cleaner.push(2000)
    for _ in range(10):
        assert cleaner.push(None)[0] == 1000


# --- every consumer of the series ----------------------------------------------------------------------------


def test_a_brief_dropout_keeps_the_line_continuous(tracker, clock):
    feed(tracker, clock, 1000, reads=10)
    feed(tracker, clock, None, reads=10)  # 3 seconds
    assert tracker.latest()["A"] == 1000
    assert last_point(tracker)["A"] == 1000


def test_after_five_seconds_without_a_read_the_source_is_missing_everywhere(tracker, clock):
    feed(tracker, clock, 1000, reads=10)
    feed(tracker, clock, None, reads=20)  # 6 seconds
    assert tracker.latest() == {"A": None, "B": 2000}
    assert last_point(tracker) == {"A": None, "B": 2000}
    row = last_row(tracker)
    assert row[2:4] == ["", "2000"]
    assert row[4] == f"A:{FLAG_GAP}"


def test_the_value_expires_even_if_the_capture_loop_stops_feeding(tracker, clock):
    feed(tracker, clock, 1000, reads=10)
    clock.now += 60
    assert tracker.latest() == {"A": None, "B": None}


def test_readings_return_after_an_outage_and_a_single_misread_is_still_rejected(tracker, clock):
    feed(tracker, clock, 1000, reads=10)
    feed(tracker, clock, None, reads=30)
    feed(tracker, clock, 900_000)
    assert tracker.latest()["A"] == 1000  # the anti-spike baseline survived the outage
    feed(tracker, clock, 1000, reads=8)
    assert tracker.latest()["A"] == 1000
    assert last_row(tracker)[2] == "1000"


def test_web_payloads_report_the_missing_source_as_null(tracker, clock):
    feed(tracker, clock, 1000, reads=10)
    feed(tracker, clock, None, reads=20)
    ctx = SimpleNamespace(
        segments=["S1"],
        sources=["A", "B"],
        session=SimpleNamespace(snapshot=lambda: (0, "S1")),
        store=SimpleNamespace(snapshot=lambda: {"S1": {"A": 1000, "B": 2000}}),
        timeline=tracker,
        is_running=lambda: True,
    )
    state = web_api.build_state(ctx)
    assert state["viewers"] == {"A": None, "B": 2000}
    assert state["health"]["A"] == "warn"
    assert state["peaks"]["A"] == 1000  # the historical peak is not touched
    assert web_api.build_timeline(ctx, 0)["points"][-1]["values"] == {"A": None, "B": 2000}


def test_the_excel_timeline_leaves_the_outage_blank(tracker, clock, tmp_path):
    feed(tracker, clock, 1000, reads=10)
    feed(tracker, clock, None, reads=30)
    out = generate_report({"S1": {"A": 1000, "B": 2000}}, ["A", "B"], ["S1"], tmp_path / "r.xlsx", tracker.path)
    rows = list(load_workbook(out)["Timeline"].iter_rows(values_only=True))
    final = rows[-1]
    assert None in final
    assert 1000 not in final
    assert 2000 in final
