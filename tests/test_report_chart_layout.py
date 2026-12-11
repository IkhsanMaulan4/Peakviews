"""Excel draws an axis title over the tick labels unless the file says it must not overlay."""

import zipfile
from xml.etree import ElementTree

from report import generate_report
from tests.webfixtures import make_context, warm

CHART = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def test_axis_titles_do_not_overlay_the_plot(tmp_path, monkeypatch):
    ctx = make_context(tmp_path, monkeypatch)
    warm(ctx)
    path = generate_report(
        ctx.store.snapshot(), list(ctx.sources), list(ctx.segments), tmp_path / "r.xlsx", ctx.timeline.path
    )

    overlays = []
    with zipfile.ZipFile(path) as book:
        for name in book.namelist():
            if not name.startswith("xl/charts/chart"):
                continue
            root = ElementTree.fromstring(book.read(name))
            for axis in ("catAx", "valAx"):
                for title in root.iterfind(f".//{CHART}{axis}/{CHART}title"):
                    overlay = title.find(f"{CHART}overlay")
                    overlays.append(None if overlay is None else overlay.get("val"))

    assert overlays == ["0", "0", "0"]  # segment peak axis, timeline viewer and time axes
