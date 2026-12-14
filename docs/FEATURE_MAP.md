# PeakView Feature Map

What the app does, what must stay true, and how each feature is proven on the real artifact. The [verify skill](../.claude/skills/verify/SKILL.md) reads this file. Last runtime verification: Phase 2D, 2026-12-10 and 11, Windows 11, one 1920x1080 monitor at 125% (120 DPI).

Status: **PASS** the runtime check ran and held. **FAIL** the runtime check ran and found a defect. **BLOCKED** could not run. **NOT TESTED** nobody ran it. **AUTOMATED ONLY** only mocked or offline tests cover it.

Scripts live in `.claude/skills/verify/scripts/`. Evidence is written outside the repo and is temporary, so each entry records the observed result.

## Summary

| ID | Feature | Status |
|---|---|---|
| PV-01 | Startup and shutdown | PASS |
| PV-02 | Source management | PASS |
| PV-03 | Screen calibration | PASS (one monitor) |
| PV-04 | OCR recognition | PASS (tight boxes only) |
| PV-05 | Number normalization | PASS |
| PV-06 | Multi-source capture and failure isolation | PASS |
| PV-07 | Peak tracking | PASS |
| PV-08 | Anti-spike filter | PASS |
| PV-09 | Timeline and dropout recovery | PASS |
| PV-10 | Segment management | PASS |
| PV-11 | TikTok LIVE monitoring | AUTOMATED ONLY |
| PV-12 | Web dashboard | PASS |
| PV-13 | Web authentication and exposure | PASS (loopback only) |
| PV-14 | TXT, CSV and Excel export | PASS |
| PV-15 | Configuration persistence | PASS |
| PV-16 | Executable packaging | PASS (this machine only) |
| PV-17 | Main window layout | PASS (100% and 125%) |
| PV-18 | OCR debug window | PASS |

## PV-01 Startup and shutdown

- **Purpose:** open the app, start reading without further clicks, close without leftovers.
- **Source files:** `main.py`, `paths.py`, `screen_utils.py`, `run.bat`.
- **Behaviour:** with a saved calibration, capture starts at once. Without one, the calibration overlay opens first. Closing stops capture, web server and TikTok monitors.
- **Invariants:** `enable_dpi_awareness()` runs before the first Tk window. Runtime files resolve through `paths.app_dir()`.
- **Failure and recovery:** invalid config files fall back to defaults.
- **Automated:** `test_smoke.py`, `test_main_tiktok.py`.
- **Verify:** `gui_check.py`. **Needs:** user approval, a desktop session.
- **Evidence:** window after 1.0 s, values 1200 and 850 in the CSV with no clicks, close exit code 0 with empty stderr, capture thread and web server stopped.
- **Status:** PASS. First start with no calibration (standalone overlay) was not run.

## PV-02 Source management

- **Purpose:** add, rename and remove the counters being read.
- **Source files:** `source_editor.py`, `segments.py`, `main.py`, `storage.py`, `tiktok_hub.py`.
- **Behaviour:** Save persists `sources.json`. A rename keeps calibration, peak and TikTok link.
- **Invariants:** `SOURCES` is changed in place. Names are non-empty and unique.
- **Failure and recovery:** a new source stays uncalibrated and the status bar says so.
- **Automated:** `test_calibration.py`, `test_tiktok_hub.py`, `test_antispike_behavior.py`.
- **Verify:** `gui_check.py`. **Needs:** approval.
- **Evidence:** added `C-YT` through the dialog, calibrated it, renamed to `C-TT`, peak 3000 kept.
- **Status:** PASS. Remove and the duplicate-name error were not driven.

## PV-03 Screen calibration

- **Purpose:** mark where each viewer count is on screen.
- **Source files:** `calibration.py`, `screen_utils.py`.
- **Behaviour:** drag one box per source, Enter saves, Esc cancels, S skips. Edit Boxes resizes or redraws.
- **Invariants:** saved coordinates are physical virtual-desktop pixels, the same space `mss` grabs.
- **Failure and recovery:** a missing or corrupt file means not calibrated.
- **Automated:** `test_calibration.py` (load, save, scale). The drag itself is not unit tested.
- **Verify:** `gui_check.py` sends mouse events to the real overlay. **Needs:** approval.
- **Evidence:** boxes saved within 2 px of the three counters, Edit Boxes then Enter kept them, values survived a second process.
- **Status:** PASS on one monitor at 125%. NOT TESTED: second monitor, mixed DPI, Esc, S, resize handles, a human drag.

## PV-04 OCR recognition

- **Purpose:** read the count inside a box.
- **Source files:** `capture.py`.
- **Behaviour:** RapidOCR, recognition only, no text detection. The whole box is read as one line.
- **Invariants:** an unreadable box gives no reading, never zero or a guess.
- **Failure and recovery:** a failed grab or engine error blanks that source only.
- **Automated:** `test_ocr_capture.py` (fake engine; says nothing about accuracy).
- **Verify:** `ocr_corpus.py`. **Needs:** nothing.
- **Evidence, generated images** (32 strings with a count, 17 conditions): all conditions 500/544 correct, 5 wrong, 39 missing. Excluding the loose box: no wrong values.
- **Evidence, real YouTube crops** (58 images, about 20 distinct strings, English only, light and dark): 58/58 correct.
- **Limits:**
  - A box much larger than the text is dangerous: 11/32 correct, **5 wrong**, 16 missing. Observed `1.2K` read as 12000, `1.5M` as 15000000, `850 rb` as 8501. A steady wrong value passes the anti-spike filter.
  - Counts of one or two digits were often missing (`7` in every condition, `45` in about half).
  - Not real-world accuracy: no TikTok screenshot, no Indonesian YouTube interface, no video overlay behind the digits.
- **Status:** PASS for tight and moderately padded boxes.

## PV-05 Number normalization

- **Purpose:** turn OCR text into an integer.
- **Source files:** `capture.py`.
- **Behaviour and invariants:** the contract table in [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md#viewer-count-number-contract-capturepy). A wrong number is worse than none.
- **Failure and recovery:** unknown size gives no reading.
- **Automated:** `test_ocr_numbers.py`, `test_ocr_capture.py`.
- **Verify:** `ocr_corpus.py`. **Needs:** nothing.
- **Evidence:** blank, `--`, `LIVE`, `menonton`, `1.5` gave no reading in all 17 conditions.
- **Limits:** `45mmenonton` gives 45000000 (the corpus never produced a doubled letter from real input). A box holding other numbers is not rejected: `12:34` gives 12, `1 234` gives 1, `1. 5` gives 1, because the first number in a line wins.
- **Status:** PASS against the documented contract.

## PV-06 Multi-source capture and failure isolation

- **Purpose:** read every source each 0.3 s; one failure must not affect the others.
- **Source files:** `capture.py`, `main.py`.
- **Invariants:** OCR failure is `None` for that source only.
- **Failure and recovery:** if the screen API fails, the status bar shows `Capture err: ...`. Readings resume by themselves.
- **Automated:** `test_ocr_capture.py`.
- **Verify:** `gui_check.py`. **Needs:** approval.
- **Evidence:** three counters read together; one blanked while the other kept updating; both failure paths injected and recovered.
- **Limits:** when every region fails to grab, the status bar stays `Ready`; only the labels turn gold then red. `Capture err` remains on the status bar after recovery.
- **Status:** PASS.

## PV-07 Peak tracking

- **Purpose:** keep the highest confirmed count per segment and source.
- **Source files:** `storage.py`, `main.py`.
- **Invariants:** a peak never decreases. Missing and non-positive reads are ignored.
- **Failure and recovery:** peaks survive outages and segment switches. They are not reloaded after a restart; the auto-saved TXT is the record.
- **Automated:** `test_antispike_behavior.py`, `test_store_snapshot.py`.
- **Verify:** `gui_check.py`, `export_check.py`.
- **Evidence:** rise to 1350 recorded, fall to 900 kept 1350, outage of 16 s kept every peak.
- **Note:** the 7-read buffer is shared across segments, so a segment's first peak can be the count from about 2 s before the switch. Tested behaviour, not an accident.
- **Status:** PASS.

## PV-08 Anti-spike filter

- **Purpose:** ignore brief misreads, follow real changes.
- **Source files:** `storage.py`, `timeline.py`.
- **Invariants:** a jump over 1.3x is believed only after it persists. Thresholds match in both files.
- **Automated:** `test_antispike_behavior.py`, `test_timeline_history.py`.
- **Verify:** `gui_check.py`.
- **Evidence:** 85000 shown for 0.7 s left peak and timeline at 850; 2000 held for 6 s was accepted.
- **Limits:** the GUI source label shows the raw read, so it can flash a spike the peak ignores. A consistent misread is accepted (see PV-04).
- **Status:** PASS.

## PV-09 Timeline and dropout recovery

- **Purpose:** a cleaned series every 5 s, with honest gaps.
- **Source files:** `timeline.py`, `main.py`, `web_api.py`, `report.py`.
- **Invariants:** after 5 s without a read the value is blank everywhere and the label is gold; red after 15 s. The stored peak stays.
- **Failure and recovery:** values return on the next accepted read.
- **Automated:** `test_timeline_staleness.py`, `test_timeline_history.py`.
- **Verify:** `gui_check.py`, `web_serve.py`, `export_check.py`.
- **Evidence:** web held the value under 5 s, then null with `warn`, then `error`; chart line stopped; CSV cells blank with `gap`; recovery restored it.
- **Limits:** during the first 5 s the web shows the held value as healthy, while the GUI shows `--` at once. A TikTok value goes blank after 15 s stale plus these 5 s.
- **Status:** PASS.

## PV-10 Segment management

- **Purpose:** switch, edit and reset event segments.
- **Source files:** `session.py`, `segments.py`, `segment_editor.py`, `storage.py`, `main.py`, `web_api.py`.
- **Behaviour:** Prev, Next and web jump. Editing keeps the peaks of renamed segments. Deleting one with data asks first.
- **Invariants:** `SEGMENTS` is changed in place; the active segment follows its name.
- **Automated:** `test_session.py`, `test_web_api.py`, `test_antispike_behavior.py`.
- **Verify:** `gui_check.py`, `web_serve.py`.
- **Evidence:** Next and Prev kept separate peaks, Reset Current worked, rename plus add through the dialog kept peaks, web next and jump matched the server.
- **Status:** PASS. Delete-with-data confirmation was not driven.

## PV-11 TikTok LIVE monitoring

- **Purpose:** take a source's count straight from TikTok instead of OCR.
- **Source files:** `tiktok_live.py`, `tiktok_hub.py`, `tiktok_metrics.py`, `tiktok_dialog.py`, `web/tiktok.js`, `web_api.py`.
- **Invariants:** a stale or offline value is `None`. A stopped monitor hands the source back to OCR. Nothing connects on launch.
- **Failure and recovery:** offline is polled every 30 s, errors back off, rate limits wait as told.
- **Automated:** `test_tiktok_*.py` (fake client, no network).
- **Verify offline:** `web_serve.py` (fake runner). **Live:** manual, below. **Needs:** approval, an account that is live now.
- **Evidence, offline:** start showed Live and 500 on card and state, CSV downloaded, bad username refused, stop worked. The GUI dialog opened without connecting.
- **Limit:** a stopped source with no calibration stays on screen with the red "OCR tidak terbaca" status.
- **Status:** AUTOMATED ONLY. The real connection is **NOT TESTED**.

Manual live checklist:

1. Approve the target account. Use one that is live now.
2. `$env:PEAKVIEW_LIVE_TEST="<user>"; peakview-env\Scripts\python -m pytest tests\test_tiktok_integration.py`
3. In the app open TikTok, Start that account, compare the count with the phone for 5 minutes.
4. Disconnect the network for 30 s: expect Reconnecting, a blank value, then recovery.
5. Stop: the source returns to OCR. Check the `tiktok_*.csv`.

## PV-12 Web dashboard

- **Purpose:** mirror the state and switch segments from a phone.
- **Source files:** `web/`, `webserver.py`, `web_api.py`, `web_launcher.py`, `qr_dialog.py`.
- **Invariants:** web threads reach the app only through `WebContext`.
- **Failure and recovery:** an invalid session shows "Sesi tidak valid".
- **Automated:** `test_webserver.py`, `test_web_api.py`, `test_web_launcher.py`, `test_report_via_web.py`.
- **Verify:** `web_serve.py` plus Playwright. **Needs:** nothing beyond loopback.
- **Evidence:** cards and table matched `/api/state`; outage and recovery drawn as a gap; Excel and CSV downloads worked; no horizontal overflow at 375 px.
- **Limits:** the chart line is slightly smoothed (`tension: 0.15`). NOT TESTED: a real phone, LAN access, scanning the QR code, losing the server while the page is open.
- **Status:** PASS.

## PV-13 Web authentication and exposure

- **Purpose:** only holders of the per-run token read or control.
- **Source files:** `webserver.py`, `web_launcher.py`.
- **Invariants:** token or `HttpOnly`, `SameSite=Strict` cookie on every API call; IP or localhost `Host` only; JSON POSTs of at most 1 KiB; URLs never logged.
- **Automated:** `test_webserver.py`, `test_tiktok_web.py`.
- **Verify:** `web_serve.py`.
- **Evidence:** no token, wrong token, foreign Host and tokenless POST got 403; non-JSON POST 415; traversal 403; login redirected to `/` with the cookie.
- **Not covered:** LAN mode binds `0.0.0.0` over plain HTTP, so anyone sniffing the network can read the token. Not reviewed as security in Phase 2D.
- **Refused POSTs:** the reply is sent, then up to 1 MiB of the unread body is discarded for at most 2 s, so Windows does not reset the connection. 900 oversized requests got 900 replies of 413. A body over 1 MiB can still lose the reply.
- **Limit:** a refused POST can hold one of the 32 connection slots for up to 2 s. A stalled header line already holds one for 10 s.
- **Status:** PASS on loopback.

## PV-14 TXT, CSV and Excel export

- **Purpose:** hand over peaks and the viewer curve.
- **Source files:** `storage.py`, `timeline.py`, `report.py`, `tiktok_metrics.py`, `main.py`, `webserver.py`.
- **Invariants:** missing values stay blank; all-zero data raises `NoDataError`; timeline cells equal the CSV.
- **Automated:** `test_report_via_web.py`, `test_timeline_staleness.py`.
- **Verify:** `export_check.py` (add `--excel` with approval).
- **Evidence:** 17 checks on non-ASCII names, quotes and commas: exact TXT, CSV gaps, sheet values, chart ranges, `dispBlanksAs=gap`. Excel 16 opened the file and exported 3 charts.
- **Layout:** axis titles set `overlay=0`; the Excel export shows them clear of the tick labels (`test_report_chart_layout.py`).
- **Status:** PASS.

## PV-15 Configuration persistence

- **Purpose:** remember calibration, sources, segments and TikTok links.
- **Source files:** `calibration.py`, `segments.py`, `tiktok_hub.py`, `paths.py`.
- **Failure and recovery:** invalid files fall back to defaults.
- **Automated:** `test_calibration.py`, `test_tiktok_hub.py`.
- **Verify:** `gui_check.py`.
- **Evidence:** calibration read back by a second process; `sources.json` and `segments.json` held the edits.
- **Status:** PASS. Corrupt-file fallback and TikTok links are covered by tests only.

## PV-16 Executable packaging

- **Purpose:** run on a PC without Python.
- **Source files:** `PeakView.spec`, `build.bat`, `dist-README.txt`.
- **Verify:** build into a temporary directory, then `exe_check.py <dir>`. **Needs:** PyInstaller from the venv; approval to start the exe. `build.bat` overwrites `dist/`.
- **Automated:** `.github/scripts/check_build.py <dir>` checks that the bundle holds its files. It does not start the exe, so it does not change the status below ([CI.md](CI.md)). Passed on a GitHub `windows-2025` runner with non-Anaconda Python on 2026-12-13 (runs 49096915844 and 49099266060, all required entries present).
- **Evidence:** PyInstaller 6.20.0 built in 99 s, 239 MB, with `web/`, the three OCR models and Tcl/Tk bundled. The exe showed its window after 1.8 s, read `4,321` with its bundled OCR into the timeline, and exited 0 on close.
- **Limits:** `upx` is not installed, so nothing was compressed. NOT TESTED: a PC without Python or Anaconda, the web dashboard and TikTok from the exe, `build.bat` itself.
- **Status:** PASS on the build machine.

## PV-17 Main window layout

- **Purpose:** every control visible in the main window.
- **Source files:** `main.py`.
- **Behaviour:** the window is 540x360 or larger. It grows, never shrinks, when display scaling or more sources need room.
- **Automated:** `test_main_window.py` (125% font scaling, 2, 5 and 8 sources).
- **Verify:** `layout_check.py`. **Needs:** nothing.
- **Evidence:** 96 DPI stays 540x360; 120 DPI opens 562x360 for 2 and 5 sources and 562x436 for 8.
- **Limits:** NOT TESTED at 150% or higher, or when moved to a monitor with another scaling. Nothing caps the height to the screen.
- **Status:** PASS.

## PV-18 OCR debug window

- **Purpose:** show the crop and votes per source.
- **Source files:** `debug_window.py`, `screen_utils.py`, `main.py`, `capture.py`.
- **Invariants:** the window never appears in the app's own captures, wherever it is.
- **Failure and recovery:** before Windows 10 2004 it cannot be excluded; move it off the counters.
- **Automated:** `test_debug_window.py`.
- **Verify:** `gui_check.py`. **Needs:** approval.
- **Evidence:** open at +50+50 over two counters, all three were still read (900, 800, 3000) and the votes shown.
- **Note:** it is also missing from the user's own screenshots and screen sharing.
- **Status:** PASS.
