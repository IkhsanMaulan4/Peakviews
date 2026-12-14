# CI and merge quality gates

Workflow: [.github/workflows/ci.yml](../.github/workflows/ci.yml). It runs on pull requests, on pushes to `main`, and by hand (`workflow_dispatch`, available once the file is on the default branch).

**Hosted status: VERIFIED** on 2026-12-13. All four jobs passed on their first attempt in both runs:

| Run | Event | Commit |
|---|---|---|
| [49096915844](https://github.com/IkhsanMaulan4/Peakviews/actions/runs/49096915844) | pull request 1 | `a9c9f21` |
| [49099266060](https://github.com/IkhsanMaulan4/Peakviews/actions/runs/49099266060) | push of the merge commit to `main` | `b805de0` |

Read from the public API: run, job and step results, no annotations, and that both test-report artifacts exist (their contents need a login). A passing count step means at least 396 offline and 7 GUI tests ran with no failure or skip, and a passing bundle step means every required entry was present. The exact figures, read by the owner in the job logs of the first run: 396 and 7 passed, 0 skipped, 21/21 entries.

The red paths have only been exercised locally (2026-12-12): lint, lost tests, skips, a regression and a broken build each turned the job red.

## Development machine and hosted runner

| | Development machine | Runner (`windows-2025`) |
|---|---|---|
| Windows | 11 desktop | Server 2025, image `windows-2025-vs2026` |
| Python | 3.13.5, Anaconda, in a venv | 3.13.5 from `actions/setup-python`, no venv |
| Packages | long-lived venv | fresh install from `constraints.txt` in each job |
| Shell | PowerShell 5.1 | `pwsh` 7 |
| Display | one 1920x1080 monitor at 125% | not measured. The window test sets its own Tk scaling |
| Offline selection, 396 tests | 42 s (2026-12-14) | step: 22 to 23 s |
| GUI selection, 7 tests | 11 s (2026-12-14) | step: 9 s |
| PyInstaller build | 99 s (2026-12-12) | step: 40 to 49 s |
| Whole job | not comparable | 67 to 153 s, of which Python setup is 38 to 51 s |

A green build on the runner shows the bundle can be produced without Anaconda. It does not show that the executable starts.

## Checks

| Check name | What it runs | Merge gate |
|---|---|---|
| `Lint (ruff)` | `ruff check` (blocking rules). Advisory rules are printed and never fail. | **Required** |
| `Tests (offline)` | every test without a `gui` or `live_tiktok` mark, at least 396 | **Required** |
| `Tests (GUI)` | the `gui` tests, at least 7 | Informational for now. Passed 2 of 2 hosted runs; make it required once it has stayed green over more changes |
| `Build (PyInstaller)` | builds on a clean runner and checks the bundle contents | Informational for now. Passed 2 of 2 hosted runs; same condition |

No job uses `continue-on-error` or retries. An informational check that fails still shows red: read it.

## How tests cannot disappear quietly

- pytest exit status fails the job. An empty selection is exit 5.
- A skip without the `live_tiktok` mark fails the run, including a module-level skip (`tests/conftest.py`).
- `.github/scripts/check_tests.py` reads the JUnit report and fails below the minimum count, or on any skip. When you remove tests on purpose, lower `--min` in the workflow in the same change and say why. When you add tests, raise it. It counts, it does not name: with a stale floor, one test can replace another unnoticed.
- `live_tiktok` is deselected in CI. There are no TikTok credentials and no real connection.

Expected skips: none in CI. A local run of the whole suite has exactly one, the live TikTok test. The `gui` tests depend on the environment: they need a Windows desktop session with Tcl/Tk.

Test names, durations, warnings and skip reasons are in the job log (`-rA --durations=25`). The JUnit XML is kept for 30 days as the `test-results-offline` and `test-results-gui` artifacts.

## Failure handling

1. Read the job log and the JUnit artifact before doing anything else.
2. Reproduce locally with the command below.
3. Fix the cause. Do not add retries, sleeps, skips or `continue-on-error`.
4. Re-run a job once only to learn whether a failure repeats, and report both runs.

## Dependencies

CI installs the exact versions in [.github/constraints.txt](../.github/constraints.txt) on Python 3.13.5.

- Keep Python on 3.13. `rapidocr-onnxruntime` newer than 1.2.3 does not allow 3.13, so another Python version gets a different OCR package.
- After upgrading a package, refresh the file from `pip freeze`, keep the header, and run the full suite and `ocr_corpus.py`.
- No hashes are pinned. `protobuf3-to-dict` ships only as source and is built during install.

Actions are pinned to commit SHAs with the release in a comment. Update them by hand and check the SHA against the release tag.

## Manual verification (not in CI)

| Before a release, or when the change touches it | How |
|---|---|
| Capture, calibration, GUI behaviour | `gui_check.py` (opens windows, captures the screen) |
| The packaged program starts and reads | build to a temporary folder, then `exe_check.py` |
| Excel rendering | `export_check.py --excel` |
| OCR accuracy | `ocr_corpus.py`, with real screenshots through `--images` |
| Web dashboard in a browser | `web_serve.py`, then drive the page |
| TikTok LIVE | `PEAKVIEW_LIVE_TEST` with a live account. Status today: AUTOMATED ONLY |

Release prerequisites: all four checks green, every affected [Feature Map](FEATURE_MAP.md) entry verified on the real program, the executable built and passing `exe_check.py`, and the untested items in the map accepted in writing (real TikTok connection, second monitor, 150% scaling, phone over LAN, a PC without Python).

CI publishes no executable and makes no release.

## Branch protection

The ruleset `Main Quality Gates` (ID 29440728) is active on the default branch since 2026-12-14. It:

- requires a pull request, with 0 approvals;
- requires the status checks `Lint (ruff)` and `Tests (offline)`, on a branch that is up to date with `main`;
- blocks force pushes and branch deletion.

Read from the public API on 2026-12-14. The bypass list is not public; the owner reports no bypass actors. Classic branch protection is not used, so the branch API shows `protected: true` with its own `protection.enabled: false`.

`Tests (GUI)` and `Build (PyInstaller)` are not required: a red result there does not block a merge. Merge commit, squash and rebase are all allowed; use a merge commit to keep atomic commits.

## Needs the owner's approval

Commit, push, opening or merging a pull request, changing repository settings, `gui_check.py`, `exe_check.py`, `export_check.py --excel`, a live TikTok connection, and installing tools or Python.

The repository is public: a push publishes every commit the remote does not have yet, so review them first. A push to a feature branch starts no run; opening a pull request to `main` does.

## Run the same checks locally

From the repo root, in PowerShell:

```powershell
peakview-env\Scripts\python -m ruff check
```

```powershell
peakview-env\Scripts\python -m pytest -m "not gui and not live_tiktok" -rA --durations=25 --junitxml="$env:TEMP\peakview-ci\offline.xml"
```

```powershell
peakview-env\Scripts\python .github\scripts\check_tests.py "$env:TEMP\peakview-ci\offline.xml" --min 396
```

```powershell
peakview-env\Scripts\python -m pytest -m gui -rA --durations=25 --junitxml="$env:TEMP\peakview-ci\gui.xml"
```

```powershell
peakview-env\Scripts\python .github\scripts\check_tests.py "$env:TEMP\peakview-ci\gui.xml" --min 7
```

```powershell
peakview-env\Scripts\python -m PyInstaller PeakView.spec --noconfirm --distpath "$env:TEMP\peakview-ci\dist" --workpath "$env:TEMP\peakview-ci\build"
```

```powershell
peakview-env\Scripts\python .github\scripts\check_build.py "$env:TEMP\peakview-ci\dist\PeakView"
```
