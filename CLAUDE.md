# PeakView

Windows desktop tool (Tkinter) for live-event operators. It reads the viewer count of several livestream sources, by OCR of screen regions (RapidOCR) or straight from TikTok LIVE (TikTokLive), keeps the peak per event segment behind an anti-spike filter, and exports TXT, CSV and Excel. A token-protected local web page mirrors the state and controls segments from a phone.

Global Engineering Mode, Pstack, ECC and security rules apply. This file only adds what is specific to PeakView.

## Stack

Python 3.13 in the venv `peakview-env` (based on Anaconda). Tkinter GUI, `mss` + RapidOCR (onnxruntime) + Pillow/numpy, `openpyxl`, `segno`, `TikTokLive==7.0.1` (unofficial), stdlib `http.server`, vanilla JS in `web/`, PyInstaller 6 for the exe, pytest. Ruff 0.17.6 is the only quality tool (lint and format, pinned in `requirements-dev.txt`, configured in `pyproject.toml`). There is no type checker.

## Commands

Run from the repo root. Validated on 2026-12-09 unless marked otherwise.

| Task | Command |
|---|---|
| Setup venv and deps | `setup.bat` (not executed: installs packages) |
| Run the app | `run.bat` or `peakview-env\Scripts\python main.py` (not executed: opens GUI and captures the screen) |
| All tests | `peakview-env\Scripts\python -m pytest` (404 collected, about 40 s; 7 are `gui` and need a desktop) |
| One file / one test | `... -m pytest tests\test_session.py -q`, `... -m pytest tests\test_webserver.py::test_idle_connection_is_dropped` |
| By keyword | `... -m pytest -k spike` |
| Coverage | `... -m pytest --cov=.` (writes `.coverage`, now gitignored) |
| Live TikTok test (opt-in, needs a live account and internet) | `$env:PEAKVIEW_LIVE_TEST="<user>"; ... -m pytest tests\test_tiktok_integration.py` |
| Package exe | `build.bat` (not executed: rewrites `build/` and `dist/`) |
| Install dev tools | `peakview-env\Scripts\python -m pip install -r requirements-dev.txt` |
| Ruff version | `... -m ruff --version` (expect 0.17.6) |
| **Lint, blocking** (whole project, must exit 0) | `... -m ruff check` |
| Lint one file | `... -m ruff check main.py` |
| Lint, advisory (shows legacy debt, exit 0) | `... -m ruff check --exit-zero --select I,S110,BLE001 --statistics` |
| Format check, no writes | `... -m ruff format --check <files>` (whole project fails today, see below) |
| Format selected files | `... -m ruff format <files you created or edit on purpose>` |
| Type check | unavailable |

## Layout

- `main.py`: Tk window and composition root. It owns the capture thread and wires everything else.
- Core logic, no Tk: `storage.py` (peaks), `timeline.py` (cleaned series, CSV), `session.py` (active segment), `segments.py` (source and segment lists), `report.py` (Excel), `tiktok_metrics.py`, `tiktok_live.py`, `tiktok_hub.py`.
- Capture: `capture.py` (mss grab, RapidOCR, number parsing), `calibration.py`, `screen_utils.py`.
- Dialogs: `source_editor.py`, `segment_editor.py`, `debug_window.py`, `qr_dialog.py`, `tiktok_dialog.py`.
- Web: `webserver.py` (HTTP, auth), `web_api.py` (state bridge), `web_launcher.py`, assets in `web/`.
- `tests/`: pytest suite. `docs/`: design history in `docs/superpowers/` and `docs/web-integration-*.md`.
- Runtime state beside the exe or repo root: `calibration.json`, `sources.json`, `segments.json`, `tiktok_links.json`, `output/`. All gitignored.
- `vendor/tesseract/` is unused legacy (see ARCHITECTURE.md, T1). Do not build on it.

## Conventions and boundaries

- Core modules must not import `tkinter` or `main`. `main.py` is the only composition root. Web threads reach app state only through `WebContext` in `web_api.py`.
- Resolve runtime files with `paths.app_dir()`, never the current directory.
- `SOURCES` and `SEGMENTS` are shared lists. Change them in place (`lst[:] = ...`, see `segments.py`), never rebind, because the web context holds the same reference.
- Every class that shares state across threads guards it with its own lock. Call listeners and callbacks outside the lock.
- Touch Tk widgets only from the main thread, through `root.after`.
- Clock and timers are injectable in logic classes (`mono=`, `wall=`). Use that for tests instead of sleeping.
- New web endpoint: go through `_authorized()` and the host check, keep `MAX_BODY`, require `application/json`, never log URLs or tokens.
- OCR number parsing and anti-spike thresholds are accuracy-critical. Change them only with tests that show the misread they fix.
- User-facing text and README are Indonesian. Code and comments are English.

## Lint and format

- Blocking rules (`E4, E7, E9, F, B`): `ruff check` passes today and must stay at exit 0.
- Advisory rules (`I`, `S110`, `BLE001`): 66 legacy hits, reported but not blocking. New code should add none.
- There are no `per-file-ignores`. Do not add one to silence a finding.
- Never run `ruff format .` or `ruff check --fix` on the whole project. 31 of 39 Python files differ from Ruff style, so a bulk run would rewrite most of the code and mix with the uncommitted TikTok work. Format only files you create or touch on purpose, and review the diff.
- Details and rationale: [docs/ENGINEERING_STANDARDS.md](docs/ENGINEERING_STANDARDS.md).

## CI

`.github/workflows/ci.yml` runs Ruff, the tests and a build check. Gates, test-count floors, dependency constraints and failure handling: [docs/CI.md](docs/CI.md).

## Runtime verification

Run `/verify` after a behaviour change. It reads [docs/FEATURE_MAP.md](docs/FEATURE_MAP.md) (feature status and proof) and uses the scripts in `.claude/skills/verify/scripts/`, which work on a temporary copy of the app. Ask the user before `gui_check.py` (opens windows, captures the screen) and `--excel`. Keep the map's status honest: PASS only after a runtime run.

## Testing and Definition of Done

Follow [docs/ENGINEERING_STANDARDS.md](docs/ENGINEERING_STANDARDS.md). In short: full `pytest` run green (only the live TikTok test may skip; any other skip fails the run), a regression test for every bug fix, runtime check for GUI or web changes, docs updated, and a report that states what ran and what did not.

The default test run must never reach the network. The TikTok runner is injectable and the live test is opt-in.

## References

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/ENGINEERING_STANDARDS.md](docs/ENGINEERING_STANDARDS.md), [README.md](README.md), `docs/web-integration-prd.md`, `docs/superpowers/`.
