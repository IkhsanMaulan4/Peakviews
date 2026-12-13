import gc
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# A skipped test is a check that did not run, so a skip fails the run unless the test carries one of these marks.
MAY_SKIP = ("live_tiktok",)
_unexpected_skips: list[str] = []


@pytest.hookimpl(wrapper=True)
def pytest_runtest_protocol(item, nextitem):
    result = yield
    # Tk objects left in reference cycles must be finalized on the main thread. If the collector reaches them
    # later from a worker thread, Tcl aborts the whole process (Tcl_AsyncDelete).
    if item.get_closest_marker("gui"):
        gc.collect()
    return result


def pytest_runtest_logreport(report):
    if report.skipped and not hasattr(report, "wasxfail") and not any(m in report.keywords for m in MAY_SKIP):
        _unexpected_skips.append(f"{report.nodeid}: {report.longrepr[2]}")


def pytest_collectreport(report):
    if report.skipped:  # a module-level skip removes every test in the file
        _unexpected_skips.append(f"{report.nodeid}: {report.longrepr[2]}")


def pytest_sessionfinish(session):
    if _unexpected_skips and session.exitstatus in (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED):
        session.exitstatus = pytest.ExitCode.TESTS_FAILED


def pytest_terminal_summary(terminalreporter):
    if _unexpected_skips:
        terminalreporter.section("unexpected skips (the run fails)", red=True)
        for line in _unexpected_skips:
            terminalreporter.line(line)
