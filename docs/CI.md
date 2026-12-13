# CI and merge quality gates

Workflow: [.github/workflows/ci.yml](../.github/workflows/ci.yml). It runs on pull requests, on pushes to `main`, and by hand (`workflow_dispatch`, available once the file is on the default branch).

**Hosted status: NOT TESTED.** It has never run on GitHub. On 2026-12-12 each `run` step passed on a development machine (Anaconda-based Python, Windows PowerShell 5.1 instead of `pwsh`), and lint, lost tests, skips, a regression and a broken build each turned the job red. Setting up Python, installing dependencies on a clean machine and the artifact upload were not exercised.

## Checks

| Check name | What it runs | Merge gate |
|---|---|---|
| `Lint (ruff)` | `ruff check` (blocking rules). Advisory rules are printed and never fail. | **Required** |
| `Tests (offline)` | every test without a `gui` or `live_tiktok` mark, at least 396 | **Required** |
| `Tests (GUI)` | the `gui` tests, at least 7 | Informational until it has passed reliably on hosted runners, then required |
| `Build (PyInstaller)` | builds on a clean runner and checks the bundle contents | Informational until it has passed on a hosted runner, then required |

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

## Proposed branch protection (not applied)

Nothing enforces these checks today. In the repository settings, add a ruleset or branch protection rule for `main`:

- require a pull request before merging;
- require the status checks `Lint (ruff)` and `Tests (offline)`, and require the branch to be up to date;
- block force pushes and branch deletion;
- do not allow bypass.

GitHub offers the check names for selection only after the workflow has run once. On a private repository owned by a free personal account, protected branches are not available. Until the rule exists and is enforced, a red check does not stop a merge.

## Needs the owner's approval

Commit, push, opening or merging a pull request, changing repository settings, `gui_check.py`, `exe_check.py`, `export_check.py --excel`, a live TikTok connection, and installing tools or Python.

First hosted run, in order:

1. Commit the CI and test changes. Leave out `AGENTS.md` and `.agents/`.
2. Push the feature branch. A push alone starts nothing, because the workflow only runs on pushes to `main`. Pushing publishes every commit the remote does not have yet.
3. Open a pull request to `main`. This starts all four checks.
4. Read all four job logs, including the informational ones.
5. Apply the branch protection below once the check names exist.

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
