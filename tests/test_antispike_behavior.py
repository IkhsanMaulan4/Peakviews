"""Observable behavior of the anti-spike filters, protecting the viewer-count accuracy.

PeakStore keeps the highest accepted count per segment and source. It never goes down.
SeriesCleaner (timeline.py) turns noisy reads into a series that follows the count both up and down.
They are different on purpose, so these tests do not require them to share code or constants.

The only numbers used are the thresholds the README documents: a median over a short window, and a jump
or drop larger than 1.3x that has to persist before it is believed.
"""

import pytest

import storage
import timeline
from storage import PeakStore
from timeline import FLAG_GAP, FLAG_OK, SeriesCleaner, TimelineTracker

# --- helpers -----------------------------------------------------------------------------------------------


@pytest.fixture
def store(monkeypatch):
    """A PeakStore with its own segment and source lists, independent of the user's local json files."""
    monkeypatch.setattr(storage, "SEGMENTS", ["S1", "S2"])
    monkeypatch.setattr(storage, "SOURCES", ["A", "B"])
    return PeakStore()


def feed(store, value, reads, segment="S1", source="A"):
    for _ in range(reads):
        store.update(segment, source, value)


def peak(store, segment="S1", source="A"):
    return store.get_current(segment)[source]


def warmed_cleaner(value=1000, reads=10):
    cleaner = SeriesCleaner()
    for _ in range(reads):
        cleaner.push(value)
    return cleaner


def push_many(cleaner, value, reads):
    out = None
    for _ in range(reads):
        out = cleaner.push(value)
    return out


# --- PeakStore -----------------------------------------------------------------------------------------------


def test_peak_waits_for_a_full_window_of_reads(store):
    feed(store, 1000, 6)
    assert peak(store) == 0
    feed(store, 1000, 1)
    assert peak(store) == 1000


def test_peak_follows_a_gradual_climb(store):
    for level in (1000, 1100, 1250, 1400, 1700):
        feed(store, level, 10)
        assert peak(store) == level


@pytest.mark.parametrize("spike_reads", [1, 2, 3, 4])
def test_short_burst_of_misreads_never_reaches_the_peak(store, spike_reads):
    feed(store, 1000, 10)
    feed(store, 50_000, spike_reads)
    feed(store, 1000, 10)
    assert peak(store) == 1000


def test_sudden_jump_is_not_believed_at_once_but_is_once_it_persists(store):
    feed(store, 1000, 10)
    feed(store, 2000, 4)
    assert peak(store) == 1000
    feed(store, 2000, 10)
    assert peak(store) == 2000


def test_peak_believes_a_large_jump_on_the_seventh_consistent_read_and_not_before(store):
    """Window fill (5 of 7 must agree) plus three confirming cycles: the delay a real jump pays is 7 reads."""
    feed(store, 1000, 10)
    feed(store, 2000, 6)
    assert peak(store) == 1000
    feed(store, 2000, 1)
    assert peak(store) == 2000


def test_a_jump_of_exactly_the_limit_is_accepted_sooner_than_one_just_above_it(store):
    feed(store, 1000, 10)
    feed(store, 1300, 5)
    assert peak(store) == 1300

    other = PeakStore()
    feed(other, 1000, 10)
    feed(other, 1301, 5)
    assert peak(other) == 1000
    feed(other, 1301, 10)
    assert peak(other) == 1301


def test_peak_never_decreases(store):
    feed(store, 2000, 10)
    feed(store, 500, 30)
    assert peak(store) == 2000


def test_missing_and_invalid_reads_are_ignored(store):
    for value in (1000, None, 1000, 0, 1000, -5, 1000, 1000, 1000, 1000, 1000):
        store.update("S1", "A", value)
    assert peak(store) == 1000


def test_only_missing_reads_leave_the_peak_at_zero(store):
    feed(store, None, 20)
    feed(store, 0, 20)
    assert peak(store) == 0


def test_unknown_segment_or_source_is_ignored_without_error(store):
    feed(store, 1000, 10, segment="not-a-segment")
    feed(store, 1000, 10, source="not-a-source")
    assert store.snapshot() == {"S1": {"A": 0, "B": 0}, "S2": {"A": 0, "B": 0}}


def test_segments_and_sources_keep_separate_peaks(store):
    feed(store, 1000, 10, segment="S1", source="A")
    feed(store, 3000, 10, segment="S2", source="B")
    assert store.snapshot() == {"S1": {"A": 1000, "B": 0}, "S2": {"A": 0, "B": 3000}}


def test_a_new_segment_picks_up_the_live_count_on_its_next_read(store):
    """The read window belongs to the source, not the segment, so switching segment does not restart warm-up."""
    feed(store, 1000, 10, segment="S1")
    feed(store, 1000, 1, segment="S2")
    assert peak(store, "S2") == 1000


def test_reset_clears_only_the_chosen_segment(store):
    feed(store, 1000, 10, segment="S1")
    feed(store, 1500, 10, segment="S2")
    store.reset_segment("S1")
    assert store.snapshot() == {"S1": {"A": 0, "B": 0}, "S2": {"A": 1500, "B": 0}}


def test_renamed_segment_keeps_its_peak_and_removed_one_is_dropped(store):
    feed(store, 1000, 10, segment="S1")
    feed(store, 1500, 10, segment="S2")
    store.reconfigure_segments(["Opening", "S3"], rename_map={"S1": "Opening"})
    assert store.snapshot() == {"Opening": {"A": 1000, "B": 0}, "S3": {"A": 0, "B": 0}}


def test_renamed_source_keeps_its_peak_and_new_source_starts_at_zero(store):
    feed(store, 1000, 10, source="A")
    store.reconfigure_sources(["Alpha", "C"], rename_map={"A": "Alpha"})
    assert store.snapshot()["S1"] == {"Alpha": 1000, "C": 0}


# --- SeriesCleaner ------------------------------------------------------------------------------------------


def test_cleaner_reports_a_gap_until_the_window_is_full():
    cleaner = SeriesCleaner()
    first_reads = [cleaner.push(1000) for _ in range(6)]
    assert first_reads == [(None, FLAG_GAP)] * 6
    assert cleaner.push(1000) == (1000, FLAG_OK)


def test_cleaner_ignores_a_single_misread():
    cleaner = warmed_cleaner(1000)
    assert cleaner.push(900_000)[0] == 1000
    assert cleaner.push(1000)[0] == 1000


def test_cleaner_believes_a_sudden_jump_only_once_it_persists():
    cleaner = warmed_cleaner(1000)
    assert push_many(cleaner, 2000, 4)[0] == 1000
    assert push_many(cleaner, 2000, 10)[0] == 2000


def test_cleaner_believes_a_large_jump_on_the_seventh_consistent_read_and_not_before():
    cleaner = warmed_cleaner(1000)
    assert push_many(cleaner, 2000, 6)[0] == 1000
    assert cleaner.push(2000)[0] == 2000


def test_cleaner_follows_a_real_drop_unlike_the_peak():
    cleaner = warmed_cleaner(2000)
    assert push_many(cleaner, 1000, 4)[0] == 2000
    assert push_many(cleaner, 1000, 10)[0] == 1000


@pytest.mark.parametrize(
    ("before", "after", "reads", "expected"),
    [
        pytest.param(1000, 1300, 5, 1300, id="up-exactly-the-limit"),
        pytest.param(1000, 1301, 5, 1000, id="up-just-above-the-limit"),
        pytest.param(1300, 1000, 5, 1000, id="down-exactly-the-limit"),
        pytest.param(1301, 1000, 5, 1301, id="down-just-above-the-limit"),
    ],
)
def test_cleaner_limit_is_the_same_going_up_and_down(before, after, reads, expected):
    cleaner = warmed_cleaner(before)
    assert push_many(cleaner, after, reads)[0] == expected


def test_cleaner_never_outputs_a_missing_or_invalid_read():
    cleaner = warmed_cleaner(1000)
    for value in (None, 0, -1):
        assert cleaner.push(value)[0] == 1000


def test_cleaner_before_any_valid_read_reports_a_gap():
    assert SeriesCleaner().push(None) == (None, FLAG_GAP)


def test_a_long_outage_is_not_reported_as_a_healthy_reading():
    cleaner = warmed_cleaner(1000)
    last = push_many(cleaner, None, 30)
    assert last != (1000, FLAG_OK)


def test_changing_sources_restarts_warm_up(tmp_path, monkeypatch):
    monkeypatch.setattr(timeline, "LOG_INTERVAL", 0.0)
    tracker = TimelineTracker(tmp_path, "t", ["A"])
    for _ in range(10):
        tracker.feed("S1", {"A": 1000})
    assert tracker.latest() == {"A": 1000}
    tracker.set_sources(["A"])
    assert tracker.latest() == {"A": None}
