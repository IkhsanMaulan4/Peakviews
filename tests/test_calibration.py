"""Calibration storage and overlay geometry, using temp files and a fake Tk root.

The real calibration.json is never touched: CALIBRATION_FILE is redirected to tmp_path in every test.
The drag-and-resize GUI code (run_calibration, run_edit_calibration) is not covered here. It needs a real
display and is listed as runtime-only in the Phase 2C report.
"""

import json

import pytest

import calibration


@pytest.fixture
def cal_file(tmp_path, monkeypatch):
    path = tmp_path / "calibration.json"
    monkeypatch.setattr(calibration, "CALIBRATION_FILE", path)
    monkeypatch.setattr(calibration, "SOURCES", ["A", "B", "C"])
    return path


def test_regions_survive_a_save_and_load_round_trip(cal_file):
    regions = {"A": [10, 20, 300, 40], "B": [-1920, 5, 250, 30]}
    calibration.save_calibration(regions)
    assert calibration.load_calibration() == regions


def test_negative_left_edge_of_a_left_hand_monitor_is_preserved(cal_file):
    calibration.save_calibration({"A": [-1920, -100, 200, 50]})
    assert calibration.load_calibration()["A"] == [-1920, -100, 200, 50]


def test_saving_again_replaces_the_previous_calibration(cal_file):
    calibration.save_calibration({"A": [1, 2, 3, 4], "B": [5, 6, 7, 8]})
    calibration.save_calibration({"C": [9, 9, 9, 9]})
    assert calibration.load_calibration() == {"C": [9, 9, 9, 9]}


def test_missing_file_means_not_calibrated(cal_file):
    assert not cal_file.exists()
    assert calibration.load_calibration() is None


@pytest.mark.parametrize(
    "content",
    ["", "not json", "{", "[1, 2, 3]", "null", '"text"', "{}"],
    ids=["empty", "garbage", "truncated", "list", "null", "string", "empty-object"],
)
def test_unusable_file_content_means_not_calibrated(cal_file, content):
    cal_file.write_text(content, encoding="utf-8")
    assert calibration.load_calibration() is None


def test_sources_that_no_longer_exist_are_dropped(cal_file):
    cal_file.write_text(json.dumps({"A": [1, 2, 3, 4], "Removed": [5, 6, 7, 8]}), encoding="utf-8")
    assert calibration.load_calibration() == {"A": [1, 2, 3, 4]}


def test_only_unknown_sources_means_not_calibrated(cal_file):
    cal_file.write_text(json.dumps({"Old": [1, 2, 3, 4]}), encoding="utf-8")
    assert calibration.load_calibration() is None


def test_sources_without_a_region_are_dropped(cal_file):
    cal_file.write_text(json.dumps({"A": [1, 2, 3, 4], "B": None, "C": []}), encoding="utf-8")
    assert calibration.load_calibration() == {"A": [1, 2, 3, 4]}


def test_a_source_added_later_is_simply_not_calibrated_yet(cal_file):
    """Compatibility: a file saved before a new source was added still loads. The new source is just absent."""
    cal_file.write_text(json.dumps({"A": [1, 2, 3, 4]}), encoding="utf-8")
    loaded = calibration.load_calibration()
    assert "B" not in loaded
    assert loaded == {"A": [1, 2, 3, 4]}


def test_the_file_is_read_as_utf8(cal_file):
    cal_file.write_text(json.dumps({"A": [1, 2, 3, 4]}, ensure_ascii=False), encoding="utf-8")
    assert calibration.load_calibration() == {"A": [1, 2, 3, 4]}


def test_malformed_region_values_are_loaded_without_validation(cal_file):
    """CHARACTERIZATION (ambiguity A3): load_calibration keeps any truthy value, even a short or non-numeric box."""
    cal_file.write_text(json.dumps({"A": [1, 2], "B": ["x", 0, 0, 0]}), encoding="utf-8")
    assert calibration.load_calibration() == {"A": [1, 2], "B": ["x", 0, 0, 0]}


# --- overlay geometry ----------------------------------------------------------------------------------------


class FakeRoot:
    def __init__(self, tk_w, tk_h):
        self._size = (tk_w, tk_h)
        self.calls = []

    def geometry(self, spec):
        self.calls.append(("geometry", spec))

    def overrideredirect(self, flag):
        self.calls.append(("overrideredirect", flag))

    def attributes(self, *args):
        self.calls.append(("attributes", args))

    def configure(self, **kw):
        self.calls.append(("configure", kw))

    def lift(self):
        pass

    def update(self):
        pass

    def winfo_width(self):
        return self._size[0]

    def winfo_height(self):
        return self._size[1]


def test_overlay_covers_the_whole_virtual_desktop_and_reports_unit_scale(monkeypatch):
    monkeypatch.setattr(calibration, "virtual_screen", lambda: (-1920, 0, 3840, 1080))
    root = FakeRoot(3840, 1080)
    result = calibration._open_overlay(root)
    assert result == (-1920, 0, 3840, 1080, 1.0, 1.0)
    assert ("geometry", "3840x1080-1920+0") in root.calls


def test_overlay_reports_the_scale_when_windows_virtualizes_coordinates(monkeypatch):
    monkeypatch.setattr(calibration, "virtual_screen", lambda: (0, 0, 3000, 2000))
    left, top, tk_w, tk_h, scale_x, scale_y = calibration._open_overlay(FakeRoot(2000, 1000))
    assert (tk_w, tk_h) == (2000, 1000)
    assert scale_x == pytest.approx(1.5)
    assert scale_y == pytest.approx(2.0)


def test_overlay_falls_back_to_the_physical_size_if_the_window_never_maps(monkeypatch):
    monkeypatch.setattr(calibration, "virtual_screen", lambda: (0, 0, 1920, 1080))
    result = calibration._open_overlay(FakeRoot(1, 1))
    assert result == (0, 0, 1920, 1080, 1.0, 1.0)


def test_resize_handles_sit_on_the_corners_and_edge_midpoints():
    handles = calibration._handle_positions(0, 0, 100, 40)
    assert handles["nw"] == (0, 0)
    assert handles["se"] == (100, 40)
    assert handles["n"] == (50, 0)
    assert handles["e"] == (100, 20)
    assert handles["s"] == (50, 40)
    assert handles["w"] == (0, 20)
    assert len(handles) == 8


def test_save_failure_is_not_swallowed(tmp_path, monkeypatch):
    """Writing into a missing folder must raise, so the caller can tell the user it was not saved."""
    monkeypatch.setattr(calibration, "CALIBRATION_FILE", tmp_path / "missing-dir" / "calibration.json")
    with pytest.raises(OSError):
        calibration.save_calibration({"A": [1, 2, 3, 4]})
