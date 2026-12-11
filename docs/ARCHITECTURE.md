# PeakView Architecture

Baseline: 2026-12-09, branch `feat/tiktok-live`, with the TikTok LIVE work still uncommitted. Line references are to that working tree and drift as code changes. Statements marked *inferred* come from code comments or commit messages, not from a design record.

## Overview

One Python process, four kinds of threads:

- **GUI thread**: Tk main loop (`main.py`).
- **Capture thread**: `PeakViewApp._capture_loop` (`main.py:159`), one cycle per `POLL_INTERVAL` = 0.3 s plus OCR time.
- **Web handler threads**: `ThreadingHTTPServer`, at most 32 (`webserver.py:22`).
- **TikTok monitor threads**: one per monitored source, each running an asyncio client (`tiktok_live.py:189`).

```
 screen regions ─► capture.py ─┐ (mss grab, RapidOCR rec-only, ≤5 worker threads)
                               ▼
 TikTokHub.values() ──────► results {source: int|None}      (TikTok-fed sources skip OCR)
                               │
          ┌────────────────────┼─────────────────────┐
          ▼                    ▼                     ▼
   TimelineTracker        PeakStore             PeakViewApp.live
   (SeriesCleaner,        (median + agreement   (labels, render via
    CSV every 5 s)         + spike guard)        root.after)
          │                    │
          └──────────┬─────────┘
                     ▼
        WebContext (shared refs) ◄── webserver.py ◄── browser / phone
                     │
                     └─► report.py (xlsx) · storage.export (txt)

 TikTokHub ─► TikTokMonitor (thread, asyncio) ─► ViewerSession (samples, CSV, WIB)
```

## Components

| Component | Responsibility | Files |
|---|---|---|
| Composition root | Tk window, capture loop, wiring, dialogs launch, export and report actions | `main.py` |
| OCR capture | Screen grab, RapidOCR (detection off, recognition only), number parsing (`1.2K`, `2 jt`, `850 rb`) | `capture.py` |
| Calibration | Fullscreen box drawing, persisted regions, DPI and multi-monitor handling | `calibration.py`, `screen_utils.py` |
| Sources and segments | Lists loaded from JSON with defaults, shared in place | `segments.py`, `source_editor.py`, `segment_editor.py` |
| Peak store | Per segment and source peak, 7-sample median, ±5% agreement, spike guard, TSV export | `storage.py` |
| Timeline | Cleaned series per source, CSV every 5 s, OCR health status (ok, warn, error) | `timeline.py` |
| Session | Active segment index, subscribers, atomic edits | `session.py` |
| Report | Excel workbook: summary, detail, timeline sheets and charts | `report.py` |
| TikTok | Username parsing, viewer session metrics, monitor thread with backoff and rate limits, hub that maps sources to monitors and persists links | `tiktok_metrics.py`, `tiktok_live.py`, `tiktok_hub.py`, `tiktok_dialog.py` |
| Web | Token-protected HTTP API and static pages, state builders, start and stop control, QR dialog | `webserver.py`, `web_api.py`, `web_launcher.py`, `qr_dialog.py`, `web/` |
| Debug | Live view of OCR crops and vote tallies | `debug_window.py` |
| Packaging | PyInstaller spec, setup, run and build scripts | `PeakView.spec`, `setup.bat`, `run.bat`, `build.bat`, `dist-README.txt` |

## Data flow

1. Each cycle takes the calibrated regions, minus sources currently fed by TikTok (`main.py:166-167`).
2. `capture_all` grabs all regions sequentially (mss is not thread-safe), then OCRs them in parallel. The ONNX call itself is serialized by `_ENGINE_LOCK` (`capture.py:91`).
3. TikTok values are merged in. A stale or offline TikTok source yields `None`, never a held-over number (`main.py:164-165`).
4. `TimelineTracker.feed` cleans each series and writes a CSV row every 5 s. `PeakStore.update` raises the segment peak only after the filter agrees.
5. The GUI re-renders through `root.after`. Every 10 cycles the peak TSV is auto-saved to `output/`.
6. Web handlers read the same `PeakStore`, `TimelineTracker`, `SessionState` and `TikTokHub` through `WebContext`. The web can change the active segment and start or stop TikTok monitoring. Calibration, editing and capture control stay in the GUI.

State lives in memory plus files in `app_dir()`: `calibration.json`, `sources.json`, `segments.json`, `tiktok_links.json` and `output/` (`peak_*.txt`, `timeline_*.csv`, `tiktok_*.csv`, `laporan_peak_*.xlsx`).

## Dependency relationships

Measured with a grep of top-level imports between the 22 local modules, on 2026-12-09.

- **No import cycles.**
- `main` imports 16 local modules and nothing imports `main`.
- Core logic (`storage`, `timeline`, `session`, `report`, `tiktok_metrics`, `tiktok_live`, `tiktok_hub`) has no Tk import. Chains: `tiktok_hub → tiktok_live → tiktok_metrics`, `webserver → web_api → report`, `web_launcher → web_api, webserver`, `storage → segments → paths`.
- Dialogs depend on `screen_utils` (placement). `tiktok_dialog` depends on the hub, live and metrics modules.
- `capture`, `debug_window`, `report`, `session`, `timeline`, `tiktok_metrics` import no local module.

## External integrations

| Integration | Use | Notes |
|---|---|---|
| RapidOCR (onnxruntime) | Read digits from screenshots | Local, models bundled by pip |
| TikTokLive 7.0.1 | Viewer count of a live room | Unofficial. Needs internet. Uses the third-party Euler Stream sign server (`tiktok_live.py:28`). Only the username is sent |
| mss | Screen capture | `mss.mss` is deprecated in 10.2.0 (`screen_utils.py:40,47`) |
| openpyxl, segno | Excel report, QR code | Local |
| Local web server | Phone and laptop access | Plain HTTP. Default binds all interfaces (`web_launcher.py:39`) |
| PyInstaller | exe packaging | `PeakView.spec` also pulls the TikTok packages and `web/` |

## Architecture decisions (inferred)

- **Recognition-only OCR on tight crops.** Detection and angle classification are off because calibrated boxes are already digit crops (`capture.py:21-26`).
- **Serialize ONNX inference** for correctness over throughput (`capture.py:12-15`).
- **Layered anti-spike filtering** on every OCR read: median of 7, ±5% agreement of 5, spike guard needing 3 confirmations for a jump above 1.3x (`storage.py:10-23`, `timeline.py:15-19`).
- **No stale numbers.** A source with no valid read for 5 s turns yellow and is reported as missing by `latest()`, the chart history, the CSV and the web state; after 15 s it turns red. Shorter dropouts keep the last accepted value, flagged `held`. The stored peak is not affected (`timeline.py`).
- **State lives beside the exe**, so a PyInstaller build and a source run behave the same (`paths.py`).
- **Local web is token-gated.** 128-bit random token, constant-time compare, `HttpOnly; SameSite=Strict` cookie, `Host` must be an IP literal or `localhost`, JSON-only POST capped at 1 KiB, CSP and no URL logging (`webserver.py`).
- **Notify subscribers outside locks** to avoid deadlocks (commit `7720848`).
- **TikTok is a source type, not a separate pipeline.** A TikTok-fed source replaces OCR input and reuses peaks, timeline and reports (`main.py:164-174`).

## Known limitations

IDs match the improvement plan in the Phase 2A report.

| ID | Limitation | Evidence |
|---|---|---|
| T1 | 59 Tesseract files (73 MB) are tracked and unused. No source, spec or script references them | `vendor/tesseract/`, `git ls-files vendor` |
| T2 | OCR number parsing has no direct tests. `capture.py` is at 17% coverage, `calibration.py` 6% | coverage run 2026-12-09 |
| T3 | No `logging`. 33 `except Exception` blocks, many silent. OCR failures become `None` with no trace | `capture.py:93,148,180`, `main.py:300-330,470-478` |
| T4 | Anti-spike constants and logic exist twice | `storage.py:10-23`, `timeline.py:15-19,35-87` |
| T5 | The capture thread calls `root.after` directly. Tkinter does not document this as thread-safe | `main.py:171,180,184,186` |
| T6 | `main.py` mixes GUI, orchestration and source and segment edit logic, 46% covered | `main.py:296-440` |
| T7 | `capture_all` and `capture_all_with_debug` duplicate grab and pool code. The `bin_inv` slot is always `None` but is still rendered | `capture.py:131-195`, `debug_window.py:40,76-85` |
| T8 | Shared module-level lists rely on in-place mutation and the GIL | `segments.py:27-30,58-65`, `main.py:62` |
| T9 | Mixed time conventions: TikTok CSV uses fixed UTC+7, other files use local time | `tiktok_metrics.py:17`, `main.py:53` |
| T10 | Web is plain HTTP, binds all interfaces by default, no limit on failed token attempts. Documented in README, token strength mitigates | `web_launcher.py:39`, `webserver.py` |
| T11 | Dependencies use lower bounds except TikTokLive. `pyinstaller` is in runtime requirements | `requirements.txt` |
| T12 | Build depends on an Anaconda layout (`Library/bin`). The venv is based on `anaconda3` | `PeakView.spec:6-8`, `peakview-env/pyvenv.cfg` |
| T13 | `webserver._make_handler` is one 227-line closure | `webserver.py:120-343` |
| T14 | Stale docs: `docs/web-integration-prd.md` still says "belum ada implementasi" | line 3 |
| T15 | Git warns that LF will become CRLF on 11 files. No `.gitattributes` | `git diff` output |

## Source references

Entry point `main.py:503` (`main()`), capture loop `main.py:159`, OCR `capture.py:83`, peaks `storage.py:45`, cleaner `timeline.py:35`, segment state `session.py:14`, report `report.py:118`, auth `webserver.py:158-186`, TikTok runner `tiktok_live.py:67`, TikTok monitor `tiktok_live.py:117`, spec `PeakView.spec`.
