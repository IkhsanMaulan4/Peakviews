"""Capture logic around the OCR engine, with the engine and the screen replaced by fakes.

These tests check how PeakView turns engine output into one number per source: voting, confidence tie-breaks,
unreadable output, engine failures and error isolation between sources. They do NOT measure OCR accuracy.
No model is loaded and no screen is captured.
"""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

import capture

# --- fakes -----------------------------------------------------------------------------------------------


def engine_lines(*pairs):
    """What RapidOCR returns: a list of [box, text, confidence-as-string] plus the elapsed time."""
    return [[None, text, str(conf)] for text, conf in pairs], 0.0


@pytest.fixture
def engine(monkeypatch):
    """Install a scripted engine. Call set(fn) with fn(array) -> engine output."""
    holder = SimpleNamespace(fn=lambda arr: (None, 0.0), calls=0)

    def fake_engine(arr):
        holder.calls += 1
        return holder.fn(arr)

    monkeypatch.setattr(capture, "_engine", lambda: fake_engine)
    return holder


def crop():
    return Image.new("RGB", (40, 10), "white")


class FakeScreen:
    """Stands in for mss.mss(). Each region gets a solid colour equal to its left edge, so the fake engine
    can tell which source a crop belongs to."""

    def __init__(self, fail_left=()):
        self.fail_left = set(fail_left)
        self.bboxes = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def grab(self, bbox):
        self.bboxes.append(dict(bbox))
        if bbox["left"] in self.fail_left:
            raise RuntimeError("screen grab failed")
        w, h = bbox["width"], bbox["height"]
        return SimpleNamespace(size=(w, h), rgb=bytes([bbox["left"] % 256]) * (3 * w * h))


@pytest.fixture
def screen(monkeypatch):
    holder = SimpleNamespace(instance=None, fail_left=())

    def factory():
        holder.instance = FakeScreen(holder.fail_left)
        return holder.instance

    monkeypatch.setattr(capture.mss, "mss", factory)
    return holder


def text_by_left(mapping):
    """Fake engine: the text depends on the crop colour (= region left edge). A value of None raises."""

    def fn(arr):
        value = mapping[int(arr[0, 0, 0])]
        if value is None:
            raise RuntimeError("engine failed")
        return engine_lines((value, 0.95))

    return fn


# --- one crop -> one number --------------------------------------------------------------------------------


def test_single_line_is_read_as_the_count(engine):
    engine.fn = lambda arr: engine_lines(("1,234", 0.99))
    value, votes, _, used = capture._ocr_image_core(crop())
    assert value == 1234
    assert dict(votes) == {1234: 1}
    assert used.size == (40, 10)


def test_suffix_text_from_the_engine_is_normalized(engine):
    engine.fn = lambda arr: engine_lines(("1.2K", 0.9))
    assert capture._ocr_image_core(crop())[0] == 1200


def test_the_most_repeated_value_wins(engine):
    engine.fn = lambda arr: engine_lines(("1234", 0.9), ("1234", 0.9), ("999", 0.9))
    assert capture._ocr_image_core(crop())[0] == 1234


def test_votes_outrank_confidence(engine):
    """Two weak reads of 111 (total confidence 40) still beat one strong read of 222 (total 99)."""
    engine.fn = lambda arr: engine_lines(("111", 0.20), ("111", 0.20), ("222", 0.99))
    assert capture._ocr_image_core(crop())[0] == 111


def test_equal_votes_are_decided_by_confidence(engine):
    engine.fn = lambda arr: engine_lines(("1234", 0.60), ("5678", 0.90))
    assert capture._ocr_image_core(crop())[0] == 5678


def test_confidence_that_is_not_a_number_still_counts_as_a_vote(engine):
    engine.fn = lambda arr: ([[None, "321", "n/a"]], 0.0)
    assert capture._ocr_image_core(crop())[0] == 321


@pytest.mark.parametrize(
    "output",
    [
        pytest.param((None, 0.0), id="engine-found-nothing"),
        pytest.param(([], 0.0), id="empty-result"),
        pytest.param(engine_lines(("no digits", 0.9)), id="text-without-digits"),
        pytest.param(engine_lines(("0", 0.9)), id="zero-is-not-a-count"),
    ],
)
def test_unreadable_output_gives_no_value(engine, output):
    engine.fn = lambda arr: output
    value, votes, _, _ = capture._ocr_image_core(crop())
    assert value is None
    assert not votes


def test_an_engine_exception_gives_no_value_instead_of_raising(engine):
    def boom(arr):
        raise RuntimeError("onnx failure")

    engine.fn = boom
    value, votes, _, _ = capture._ocr_image_core(crop())
    assert value is None
    assert not votes


def test_the_engine_receives_the_crop_as_an_rgb_array(engine):
    seen = []
    engine.fn = lambda arr: seen.append(arr) or engine_lines(("5", 0.9))
    capture._ocr_image_core(Image.new("L", (8, 4), 7))
    assert isinstance(seen[0], np.ndarray)
    assert seen[0].shape == (4, 8, 3)


# --- several sources --------------------------------------------------------------------------------------


REGIONS = {"A": [10, 0, 6, 2], "B": [20, 0, 6, 2], "C": [30, 0, 6, 2]}


def test_each_source_gets_its_own_value(engine, screen):
    engine.fn = text_by_left({10: "1,111", 20: "2,222", 30: "3.3K"})
    assert capture.capture_all(REGIONS) == {"A": 1111, "B": 2222, "C": 3300}


def test_no_regions_means_no_screen_and_no_engine_use(engine, screen):
    assert capture.capture_all({}) == {}
    assert capture.capture_all_with_debug({}) == {}
    assert screen.instance is None
    assert engine.calls == 0


def test_regions_are_grabbed_as_integer_boxes(engine, screen):
    engine.fn = text_by_left({10: "5"})
    capture.capture_all({"A": [10.0, 3.0, 6.0, 2.0]})
    assert screen.instance.bboxes == [{"left": 10, "top": 3, "width": 6, "height": 2}]
    assert all(type(v) is int for v in screen.instance.bboxes[0].values())


def test_one_failing_ocr_does_not_blank_the_other_sources(engine, screen):
    engine.fn = text_by_left({10: "1,111", 20: None, 30: "3,333"})
    assert capture.capture_all(REGIONS) == {"A": 1111, "B": None, "C": 3333}


def test_one_unreadable_source_does_not_affect_the_others(engine, screen):
    engine.fn = text_by_left({10: "1,111", 20: "no digits", 30: "3,333"})
    assert capture.capture_all(REGIONS) == {"A": 1111, "B": None, "C": 3333}


def test_debug_capture_returns_value_votes_and_confidence(engine, screen):
    engine.fn = text_by_left({10: "1,111", 20: "2,222", 30: "3,333"})
    result = capture.capture_all_with_debug(REGIONS)
    assert {label: item["value"] for label, item in result.items()} == {"A": 1111, "B": 2222, "C": 3333}
    assert dict(result["A"]["votes"]) == {1111: 1}
    assert result["A"]["conf"] == {1111: pytest.approx(95.0)}
    assert result["A"]["bin"] is not None


def test_debug_capture_isolates_a_failing_source_too(engine, screen):
    engine.fn = text_by_left({10: "1,111", 20: None, 30: "3,333"})
    result = capture.capture_all_with_debug(REGIONS)
    assert result["A"]["value"] == 1111
    assert result["B"]["value"] is None
    assert result["B"]["votes"] == {}
    assert result["C"]["value"] == 3333


@pytest.mark.parametrize("function", ["capture_all", "capture_all_with_debug"])
def test_a_failed_screen_grab_for_one_source_does_not_lose_the_others(engine, screen, function):
    engine.fn = text_by_left({10: "1,111", 30: "3,333"})
    screen.fail_left = (20,)
    result = getattr(capture, function)(REGIONS)
    values = {k: (v["value"] if isinstance(v, dict) else v) for k, v in result.items()}
    assert values["A"] == 1111
    assert values["C"] == 3333
    assert values.get("B") is None


def test_several_failed_grabs_leave_every_source_listed_in_order_without_values(engine, screen):
    engine.fn = text_by_left({10: "1,111"})
    screen.fail_left = (20, 30)
    assert list(capture.capture_all(REGIONS).items()) == [("A", 1111), ("B", None), ("C", None)]


def test_all_grabs_failing_gives_empty_readings_and_never_runs_the_engine(engine, screen):
    screen.fail_left = (10, 20, 30)
    assert capture.capture_all(REGIONS) == {"A": None, "B": None, "C": None}
    debug = capture.capture_all_with_debug(REGIONS)
    assert [item["value"] for item in debug.values()] == [None, None, None]
    assert engine.calls == 0


def test_a_failed_grab_has_the_same_debug_shape_as_a_good_one(engine, screen):
    engine.fn = text_by_left({10: "1,111", 30: "3,333"})
    screen.fail_left = (20,)
    result = capture.capture_all_with_debug(REGIONS)
    assert set(result["B"]) == set(result["A"])
    assert result["B"]["bin"] is None
    assert result["B"]["conf"] == {}


def test_a_malformed_region_only_affects_its_own_source(engine, screen):
    engine.fn = text_by_left({10: "1,111"})
    assert capture.capture_all({"A": [10, 0, 6, 2], "B": [1, 2]}) == {"A": 1111, "B": None}


@pytest.mark.parametrize(("text", "expected"), [("45menonton", 45), ("5Kpenonton", 5000), ("1,5", None)])
def test_the_number_contract_holds_through_a_capture(engine, text, expected):
    engine.fn = lambda arr: engine_lines((text, 0.9))
    assert capture._ocr_image_core(crop())[0] == expected
