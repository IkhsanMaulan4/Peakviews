"""TXT, timeline CSV and Excel from one controlled dataset, compared value by value.

Drives PeakStore and TimelineTracker with a scripted clock; no screen, no real data. Add --excel to
also open the workbook in Microsoft Excel (ask the user first): excel_render.ps1 does that.
"""

import argparse
import csv
import re
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from _common import Results, app_copy, evidence_dir, use_app

parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--excel", action="store_true")
args = parser.parse_args()
use_app(app_copy())

import openpyxl  # noqa: E402

import report  # noqa: E402
import segments  # noqa: E402
import storage  # noqa: E402
import timeline  # noqa: E402

OUT = evidence_dir("export", args.out)
R = Results("export", OUT)
SOURCES = ["Kanal Ünï-YT", 'B, "kutip"', "Mati-YT"]
SEGMENTS = ["Pembukaan – Köln", "Match 1 - Game #1 ✓", "Kosong"]
segments.SOURCES[:] = SOURCES
segments.SEGMENTS[:] = SEGMENTS


class Clock:
    """Stands in for the time module inside timeline.py."""

    now = 1000.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1_800_000_000 + self.now


class WallClock:
    """Stands in for datetime inside timeline.py, so row timestamps follow the script too."""

    @staticmethod
    def now():
        return datetime.fromtimestamp(clock.time())


clock = Clock()
timeline.time = clock
timeline.datetime = WallClock
store = storage.PeakStore()
tracker = timeline.TimelineTracker(OUT, "controlled", SOURCES)


def run(segment, seconds, first, second):
    """One capture cycle per second. The third source never reads anything."""
    for _ in range(seconds):
        clock.now += 1
        raw = {SOURCES[0]: first, SOURCES[1]: second, SOURCES[2]: None}
        tracker.feed(segment, raw)
        for name, value in raw.items():
            store.update(segment, name, value)


run(SEGMENTS[0], 20, 1200, 850)
run(SEGMENTS[0], 20, None, 850)  # outage of the first source only
run(SEGMENTS[0], 15, 1300, 850)
run(SEGMENTS[1], 20, 1_250_000, 400)

# The store gates every peak on 7 agreeing reads: segment 2 first adopts the carried-over buffer.
expected = {SEGMENTS[0]: [1300, 850, 0], SEGMENTS[1]: [1_250_000, 850, 0], SEGMENTS[2]: [0, 0, 0]}
peaks = store.snapshot()
R.check("peaks.as-scripted", {s: [peaks[s][n] for n in SOURCES] for s in SEGMENTS} == expected, peaks)

txt = store.export_txt(OUT).read_text(encoding="utf-8").splitlines()
want = ["\t".join(["Segmen", *SOURCES, "TOTAL"])]
want += ["\t".join([s, *map(str, expected[s]), str(sum(expected[s]))]) for s in SEGMENTS]
R.check("txt.exact-content", txt == want, txt)

with tracker.path.open(newline="", encoding="utf-8") as f:
    table = list(csv.reader(f))
header, rows = table[0], table[1:]
stamps = [datetime.fromisoformat(r[0]) for r in rows]
R.check(
    "csv.timestamps-5s-apart",
    all((b - a).total_seconds() == 5 for a, b in zip(stamps, stamps[1:], strict=False)),
    [stamps[0], stamps[-1]],
)
R.check("csv.header", header == ["timestamp", "segment", *SOURCES, "flags"], header)
R.check("csv.row-every-5s", len(rows) == 15, f"{len(rows)} rows for 75 s")
# Rows at t=1,6,..71 s: warm-up, 1200, held at 21 s, three blank rows once silent 5 s, recovery.
first_column = ["", "", "1200", "1200", "1200", "", "", "", "1200", "1300", "1300"]
R.check(
    "csv.outage-is-blank",
    [r[2] for r in rows[:11]] == first_column
    and all(f"{SOURCES[0]}:gap" in r[5] for r in rows[5:8])
    and f"{SOURCES[0]}:held" in rows[4][5],
    [r[2] for r in rows],
)
R.check("csv.dead-source-never-filled", all(r[4] == "" for r in rows), "third column")
R.check(
    "csv.segments-in-order",
    [r[1] for r in rows] == sorted((r[1] for r in rows), key=SEGMENTS.index),
    sorted({r[1] for r in rows}, key=SEGMENTS.index),
)

xlsx = report.generate_report(peaks, SOURCES, SEGMENTS, OUT / "controlled.xlsx", tracker.path)
with zipfile.ZipFile(xlsx) as archive:
    R.check("xlsx.zip-integrity", archive.testzip() is None, "all members pass CRC")
    charts = [archive.read(n).decode() for n in sorted(archive.namelist()) if re.match(r"xl/charts/chart\d+", n)]
book = openpyxl.load_workbook(xlsx)
R.check("xlsx.sheets", book.sheetnames == ["Ringkasan", "Detail", "Timeline"], book.sheetnames)
detail = [[c.value for c in row] for row in book["Detail"].iter_rows()]
R.check(
    "xlsx.detail-values",
    detail == [["Segmen", *SOURCES, "TOTAL"]] + [[s, *expected[s], sum(expected[s])] for s in SEGMENTS[:2]],
    detail,
)
summary = {row[0].value: row[1].value for row in book["Ringkasan"].iter_rows() if row[0].value}
R.check(
    "xlsx.highlight",
    summary["Peak tertinggi keseluruhan"] == f"1.250.000 (segmen {SEGMENTS[1]}, {SOURCES[0]})",
    summary["Peak tertinggi keseluruhan"],
)
sheet = book["Timeline"]
plotted = [[c.value for c in row] for row in sheet.iter_rows(min_row=2)]
kept = [n for i, n in enumerate(SOURCES) if any(r[2 + i] for r in rows)]
R.check("xlsx.timeline-columns", [c.value for c in sheet[1]] == ["Waktu", "Segmen", *kept], kept)
R.check(
    "xlsx.timeline-matches-csv",
    [[r[1], *[int(v) if v else None for v in r[2:4]]] for r in rows] == [p[1:] for p in plotted],
    f"{len(plotted)} rows",
)
R.check("xlsx.timeline-timestamps", [p[0].isoformat() for p in plotted] == [r[0] for r in rows], plotted[0][0])
references = [ref for chart in charts for ref in re.findall(r"<(?:c:)?f>([^<]+)<", chart)]
R.check(
    "xlsx.chart-references",
    len(charts) == 3
    and f"'Detail'!$E$2:$E${len(detail)}" in references
    and f"'Timeline'!$D$2:$D${len(rows) + 1}" in references,
    references,
)
R.check("xlsx.gaps-not-bridged", any('dispBlanksAs val="gap"' in chart for chart in charts), "line chart")

if args.excel:
    done = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(Path(__file__).with_name("excel_render.ps1")),
            str(xlsx),
            str(OUT),
        ],
        capture_output=True,
        text=True,
        timeout=180,
    )
    pictures = sorted(OUT.glob("chart-*.png"))
    R.check(
        "excel.opens-and-renders",
        done.returncode == 0 and len(pictures) == 3,
        (done.stdout + done.stderr).strip()[-600:],
    )
sys.exit(R.finish())
