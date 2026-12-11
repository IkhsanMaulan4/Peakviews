---
name: verify
description: Verify PeakView (Windows Tkinter viewer-counter app with OCR, local web dashboard and Excel export) against the real running artifact. Use after any change to this repo, or when asked to verify, smoke test or prove a PeakView feature works.
---

# Verify PeakView

Proves a change on the real app and reports what was and was not exercised. It does not plan, fix or review: it checks.

Invoke with `/verify`, optionally naming a change or feature: `/verify web dashboard`, `/verify PV-05`.

## Procedure

1. **Find the affected features.** Take the changed files (`git status --porcelain`, `git diff --stat`) or the named feature, and look them up in the "Source files" lines of [docs/FEATURE_MAP.md](../../../docs/FEATURE_MAP.md). A shared file (`main.py`, `timeline.py`, `storage.py`) affects every feature that lists it. Read those entries only: their invariants and "Verify" line are the pass criteria.
2. **Doctor.** `peakview-env\Scripts\python -c "import main, capture, report, webserver"` must succeed, and `PEAKVIEW_LIVE_TEST` must be unset.
3. **Deterministic checks, always:** `peakview-env\Scripts\python -m pytest` and `... -m ruff check`.
4. **Runtime checks** for the affected features (table below). Skip the ones no affected feature names.
5. **Report** (format below).

## Runtime checks

All run from the repo root with `peakview-env\Scripts\python .claude\skills\verify\scripts\<script>`. Each works on a temporary copy of the app, so real calibration, sources, segments and `output/` are never touched. Each writes evidence to `%TEMP%\peakview-verify\...` (or `--out DIR`) and exits 1 on a failed check.

| Change touches | Script | Needs the user's yes? |
|---|---|---|
| OCR, number parsing | `ocr_corpus.py` (real engine; add `--images DIR` for screenshots with a `manifest.json`) | No |
| Exports, peaks, timeline | `export_check.py` | `--excel` only: opens Microsoft Excel |
| Web dashboard, auth, TikTok UI | `web_serve.py`, then drive the browser (below) | No: loopback only |
| Main window size or widgets | `layout_check.py` (no window, no capture) | No |
| Capture, calibration, GUI, segments, sources, startup | `gui_check.py` | **Yes, every time**: it opens windows and captures their rectangles for about 3 minutes |

For the packaged exe, build into a temporary directory, never over `dist/`, then run `exe_check.py <tmp>\dist\PeakView` (**ask first**: it starts the exe and captures a test window):
`peakview-env\Scripts\python -m PyInstaller PeakView.spec --noconfirm --distpath <tmp>\dist --workpath <tmp>\build`

## Driving the dashboard

1. Start `web_serve.py` in the background. It prints the auth results, writes `url.txt`, and reads `control.json` from the same folder: `{"values": {"A-YT": 1200, "B-YT": null}, "tiktok": 500, "stop": false}`. `null` makes a source unreadable.
2. Open the URL with Playwright. Assert on text and `/api/state`, then screenshot. Handles: `#cards`, `#viewer-list li`, `#now-name`, `#btn-prev`, `#btn-next`, `#segment-groups button`, `#btn-report`, `.tt-card`, `#conn`. Chart data: `Chart.getChart(document.getElementById('chart')).data.datasets`.
3. Cover what the affected entry names, including the failure case: warn after 5 s, error after 15 s, gap in the chart, recovery, 403 after clearing cookies.
4. Collect console errors and failed responses. Expected: 404 for the favicon, 403 after clearing cookies.
5. Cleanup: write `{"stop": true}` to `control.json`, close the browser, and delete `.playwright-mcp/` if this run created it.

## Rules

- Never connect to a real TikTok live, expose the server beyond `127.0.0.1`, build over `build/` or `dist/`, or point a script at real user data without the user's explicit approval.
- A script's exit code is evidence for its own checks only. Read screenshots before citing them.
- Known flaky: `Tk()` now and then fails to start under pytest (`init.tcl`, `tk.tcl`, `tcl_findLibrary`) and the Tk tests skip. Run `pytest -rs`, name them, and count a skipped Tk test as not run. Do not treat a failure as flaky.
- A failed check stays failed. Do not rerun until green: rerun once to learn whether it reproduces, and report both runs.
- A feature moves to PASS in the Feature Map only after its runtime check ran in this session. Otherwise write AUTOMATED ONLY, BLOCKED or NOT TESTED.

## Report

For each affected feature: ID, status, what ran (exact command), observed result, evidence path. Then: failures with reproduction, checks skipped and why, and manual checks left for the user.
