# PeakView Engineering Standards

Project-specific rules. Global workflow, review, security and approval rules come from the user's Engineering Mode and Pstack setup and are not repeated here. Architecture is in [ARCHITECTURE.md](ARCHITECTURE.md). Commands are in [CLAUDE.md](../CLAUDE.md).

## Conventions

- Keep modules small and single-purpose, as they are today. Put pure logic in a module with no Tk import, so it can be tested without a window.
- Name thresholds as constants with the unit in a comment (`POLL_INTERVAL = 0.3  # seconds`). Do not scatter magic numbers.
- Make time injectable (`mono=`, `wall=`) in logic that depends on the clock.
- Do not add a pattern, layer or dependency unless the change in front of you needs it. Delete dead code in its own change, before adding new code.
- Comments explain why, not what. Keep the existing English-in-code, Indonesian-in-UI split.
- One data shape per concept. Source and segment names are plain strings in shared lists, and renames travel as a `rename_map`.

## Error handling

- Validate at the edges: OCR text, HTTP bodies, JSON files, usernames, TikTok headers. Trust internal types after that.
- A broad `except Exception` is allowed only at a thread or request boundary that must survive (capture loop, HTTP handler, OCR worker). It must record the failure, not swallow it. Today most do not (T3), so new code must not add more silent ones.
- Prefer narrow exceptions inside logic (`ValueError`, `OSError`, `json.JSONDecodeError`).
- OCR failure means "no reading" (`None`). Never invent or carry over a number. A stale source shows empty and its status colour changes.
- User-facing errors are short Indonesian messages in the GUI status line or a dialog. Details belong in a log, once logging exists.
- Never put tokens, full URLs with tokens, or cookies into logs, status text, exceptions or files.

## Configuration

- Runtime state (`calibration.json`, `sources.json`, `segments.json`, `tiktok_links.json`, `output/`) lives in `paths.app_dir()` and stays gitignored.
- Tunable behaviour lives in named module constants next to the code that uses it. Do not add a config file or environment switch until a user needs to change a value.
- Files read at startup must tolerate a missing or invalid file and fall back to defaults, as `segments.load_segments` and `calibration.load_calibration` do.
- Secrets: none exist today. The web token is generated per run and never stored. Keep it that way.
- Dependencies: runtime ones go in `requirements.txt`, test ones in `requirements-dev.txt`. Any dependency change needs separate approval and a full test run.

## Testing expectations

- Test observable behaviour (peaks, flags, HTTP responses, CSV rows), not private helpers.
- Pure logic: unit tests with an injected clock. Web: the real server on port 0 through `tests/webfixtures.py`. TikTok: the injectable runner, never the network. GUI: only what `tests/test_main_tiktok.py` already does (headless wiring), not pixel checks.
- Accuracy-critical code needs a test for every change: `capture.normalize_number`, `storage.PeakStore`, `timeline.SeriesCleaner`. Use a real misread as the test case.
- The live TikTok test stays opt-in (`PEAKVIEW_LIVE_TEST`).
- Fix the code, not the test, unless the test is wrong. Never delete or weaken a test to get green.
- Baseline on 2026-12-09 before Phase 2C: 182 collected, 181 passed, 1 skipped (live TikTok), 0 failed, about 36 s, 72% line coverage. After Phase 2C.1: 346 collected, 345 passed, 1 skipped, 0 xfail, 0 failed, about 40 to 55 s. After the parser contract follow-up: 395 collected, 394 passed, 1 skipped. After Phase 2E on 2026-12-12: 404 collected, 403 passed, 1 skipped, about 25 to 55 s. No coverage target is enforced.

### Test organization (Phase 2C)

| File | Protects | Notes |
|---|---|---|
| `tests/test_ocr_numbers.py` | `normalize_number`, `_extract_numbers` | Cases are labelled CONFIRMED (documented), CHARACTERIZATION (current behaviour, not a decision) or regression. |
| `tests/test_antispike_behavior.py` | `PeakStore` and `SeriesCleaner` | Observable behaviour only. The two classes differ on purpose (peak never drops, cleaner follows drops), so no test ties them together. |
| `tests/test_ocr_capture.py` | voting, confidence tie-break, error isolation in `capture.py` | Fake engine and fake `mss`. Verifies PeakView's logic, not OCR accuracy. |
| `tests/test_timeline_staleness.py` | a source that stops being read shows as missing in `latest()`, chart history, CSV, web payloads and Excel | Fake clock, no sleeping. |
| `tests/test_calibration.py` | load/save, overlay scale | `CALIBRATION_FILE` redirected to `tmp_path`. The drag GUI is not covered. |
| `tests/test_tiktok_runner.py` | `tiktok_runner`, TikTokLive 7.0.1 contract | Real library event and error classes, fake client, no network. |

- A newly found defect that is not fixed yet goes in as `xfail(strict=True)` with a reason. A fix turns it into XPASS, strict mode fails it, and the marker is then removed. Never delete the test.
- Critical invariants now under test: a peak never decreases; a single or short burst of misreads never reaches the peak; a real jump of more than 1.3x is believed only on the 7th consistent read; missing or non-positive reads never become values and never confirm a pending jump; after 5 s without a valid read a source is blank everywhere (the stored peak stays); a single K or M followed by more letters is not trusted as a multiplier unless the number before it makes that certain; one failing source never blanks the others (OCR read); an unknown or empty source never comes out of `load_calibration`; a TikTok viewer value that is not an int never reaches the session; the client is always closed.
- Prove a new test can fail: copy the project to a scratch folder, mutate one constant or line there, and expect red. Do not mutate the repo tree.
- Needs a real run, not tests: actual OCR accuracy on a live counter, the calibration drag overlay on several monitors and DPI scales, a live TikTok stream.

### Test categories and skip policy (Phase 2E.1)

| Group | Select with | Needs | May skip |
|---|---|---|---|
| Offline (no mark) | `-m "not gui and not live_tiktok"` | nothing: fake OCR engine, fake `mss`, fake TikTok client, loopback HTTP | no |
| GUI (`gui`) | `-m gui` | Windows desktop session with Tcl/Tk | no |
| Live TikTok (`live_tiktok`) | `-m live_tiktok` | `PEAKVIEW_LIVE_TEST`, internet, a live account | yes |

Real OCR, browser, and packaging checks are not pytest tests. They are the `verify` scripts (`ocr_corpus.py`, `web_serve.py`, `gui_check.py`, `layout_check.py`, `exe_check.py`).

- The default run holds every group. A skip without the `live_tiktok` mark, including a module-level one, fails the run (`tests/conftest.py`). To leave GUI tests out where there is no desktop, pass `-m "not gui"`, which pytest reports as deselected.
- A GUI test lets `Tk()` errors propagate. Do not turn them into skips.
- New GUI test files set `pytestmark = pytest.mark.gui`. The mark also makes `conftest.py` collect garbage on the main thread after each test. Without that, the collector can finalize a Tk object on a worker thread and Tcl aborts the process (`Tcl_AsyncDelete`).
- pytest runs with `--capture=sys` (`pyproject.toml`). The default `fd` capture makes `Tk()` fail at random on Windows. Do not switch it back.
- Keep a full log: `... -m pytest -rA --durations=0 --junitxml=<file>.xml > <file>.log 2>&1`.

## Viewer-count number contract (`capture.py`)

A wrong number is worse than none: a missing read is held back by the filters, a fabricated one can become a peak.

| Input | Result |
|---|---|
| `1234`, `1.234`, `1,234,567` (one separator, groups of three, no leading zero) | the integer |
| `1.5`, `1,5`, `12,34`, `0.500`, `1,234.5`, `1.234,567` (no suffix) | no reading |
| `1.2K`, `1,2K`, `1.5M`, `850 rb`, `2 jt` (any case) | multiplied, rounded to the nearest integer |
| `rb`, `jt` followed by any text | multiplier |
| `k`/`m` that starts a viewer label: `45menonton` | the number alone |
| `k`/`m` then a viewer label: `5Kpenonton`, `5Mmenonton` | multiplier (whole number or 1 to 2 decimals), else no reading |
| `k`/`m` then another word, spaced: `5 kali` | the number alone |
| `k`/`m` then another word, glued: `1,234members` / `1.2Kfoo` / `45members` | 1234 / 1200 / no reading |

Viewer labels (case-insensitive, not followed by a letter): `menonton`, `sedang menonton`, `penonton`, `watching`, `watching now`, `viewer`, `viewers`. The space inside the two-word labels is optional. Add a label only with a test.

Known limits: `45mmenonton` (a doubled letter) reads as 45 million, the same shape as `5Mmenonton`. With a suffix a separator is always a decimal point, so `1,234K` reads as 1234 and `1,234M` as 1,234,000. Digits split by OCR (`1 234`, `1. 5`) and other number-like text (`12:34`) are not rejected: each part is a candidate, and within one line the first wins (`1`, `1`, `12`).

## Definition of Done

Apply what fits the task. Trivial changes do not need expensive checks.

1. Acceptance criteria are met.
2. The full `pytest` run passes. The expected non-passes are the one live-TikTok skip and the strict xfails for known defects. Any other skip fails the run. Any new failure is explained. `ruff check` exits 0, and the advisory command shows no new hits in the files you changed.
3. New or changed behaviour has a test. A bug fix has a regression test that failed before the fix.
4. Runtime behaviour was checked where tests cannot reach it: run the app for GUI, capture or calibration changes, open the web page for web changes, open the file for report or export changes. If it could not be run, the report says so.
5. Layering holds: no Tk in core modules, web state only through `WebContext`, shared lists mutated in place.
6. Security-sensitive changes (web auth, anything binding a port, file paths from requests, subprocess or network calls, new dependencies) get a proportionate review.
7. `README.md`, `dist-README.txt`, `CLAUDE.md` and `docs/` are updated when behaviour, commands or architecture changed.
8. The delivery report lists what ran, the result, what did not run, and the remaining limitations.

## Runtime verification

Features, their proof method and current status are in [FEATURE_MAP.md](FEATURE_MAP.md). The `verify` skill (`/verify`) picks the affected entries and runs the checks. Its scripts and gates are in `.claude/skills/verify/SKILL.md`, the one place they are listed.

| Check | When |
|---|---|
| Full `pytest` and `ruff check` | Required for every change. |
| The Feature Map "Verify" step of each affected feature | Required for behaviour changes. If it cannot run, report the feature as not verified. |
| `--excel`, real screenshots, exe build, second monitor, real phone, TikTok live | Optional or on request. Report as NOT TESTED when skipped. |

Environments available on the development machine: Windows 11, one 1920x1080 monitor at 125%, Playwright browser, Microsoft Excel, loopback web server. Not available: second monitor, other DPI settings (except the unscaled layout measurement), authorized TikTok live target.

Evidence is the exact command, its exit status, the observed values and, for pictures, a look at the picture. A mocked test or a source reading is not runtime evidence.

The user does these by hand: approving anything that opens windows, captures the screen or starts Excel; live TikTok; a phone over LAN with the QR code; a second monitor or another scaling.

## Regression prevention

- Reproduce first. Write the failing test, watch it fail, then fix the root cause.
- Do not guard around a symptom. Trace it to where state first went wrong.
- Keep anti-spike thresholds identical in `storage.py` and `timeline.py` until they share one definition (T4).
- When a bug cannot be tested cheaply, record the reproduction steps in the commit message.
- Lessons that a tool can check belong in a test or lint rule, not in this file. Correctness rules are in `pyproject.toml`.

## Evidence-based delivery

- Report exact commands and their results: collected, passed, failed, skipped, duration.
- Label each claim as measured, inferred or not verified. Never state a check passed unless it ran.
- Compare against the baseline above. A failure present before the change is reported as pre-existing.
- Do not commit, push, merge or build a release without the owner's explicit approval. Merge gates and the full approval list: [CI.md](CI.md).

## Static analysis and formatting (Ruff 0.17.6)

Config lives in `pyproject.toml`. It has no pytest section on purpose, so test discovery and imports are unchanged. Commands are in [CLAUDE.md](../CLAUDE.md).

### What is enforced and what is not (2026-12-09)

| Check | Rules | Status | Mechanism |
|---|---|---|---|
| Correctness lint | `E4`, `E7`, `E9`, `F`, `B` | **Blocking** | `ruff check` exits 1 on any hit. Run it by hand before reporting done. Nothing runs it automatically yet (no CI, no hook) |
| Import order | `I` | Advisory (13 legacy hits) | `ruff check --select I` only |
| Swallowed exceptions | `S110` (19 hits), `BLE001` (34 hits) | Advisory | `ruff check --select S110,BLE001` only |
| Formatting | Ruff formatter, 120 columns, double quotes | Advisory for old files, expected for new ones | `ruff format --check <file>` |
| Tests | pytest | Blocking | Run by hand |
| Type checking | none | Not available | |

Why these rules: `E4/E7/E9/F/B` find real defects (undefined names, unused names, bad comparisons, mutable defaults) and are clean today. `S110` and `BLE001` match debt T3 but have 53 hits in old code, so they inform and do not block. `I` is a style rule with an automatic fix that would touch 13 files, so it waits. `E501` is not selected because the formatter owns line length.

**Known gap.** Ruff has no "only new violations" mode, and this project adds no baseline file or script. So advisory rules are not enforced on new code. The expectation for new code is stated here and is checked by running the advisory command on the files you add or change and not adding hits. Legacy hits in the same file cannot be told apart by the tool.

**No ignores.** There is no `per-file-ignores` entry. The four legacy hits were removed in Phase 2C.1.

### Safe formatting practice

- Only format files you create or edit on purpose: `ruff format path\to\file.py`. Look at `git diff` afterwards.
- Never run `ruff format .`, `ruff check --fix` or `--unsafe-fixes` across the project, and never mix a formatting pass into a feature or bug-fix change. Make it its own change with its own approval.
- 31 of 39 Python files differ from Ruff style today, so a bulk run would rewrite most of the code, including uncommitted TikTok work.
- `line-ending = "auto"` keeps each file's current LF or CRLF. Do not run `git add --renormalize`.
- Ruff 0.17 also formats Python blocks inside Markdown. Markdown is excluded from formatting in `pyproject.toml`.
- Do not silence a finding with a new ignore. Fix it, or ask. Do not widen `per-file-ignores`.

### Existing lint debt (2026-12-09)

66 advisory hits in project code, plus 3 in the git-ignored local script `verify_report.py`, which is excluded.

| Rule | Hits | Status |
|---|---|---|
| `BLE001` | 34 | Advisory. `main.py` 11, `webserver.py` 4, `tiktok_live.py` 4, 11 more spread over 10 files |
| `S110` | 19 | Advisory. `main.py` 7, `screen_utils.py` 3, 9 more spread over 7 files |
| `I001` | 13 | Advisory. 12 files, 1 or 2 each |

Formatting: 31 of 39 Python files differ from Ruff style.
