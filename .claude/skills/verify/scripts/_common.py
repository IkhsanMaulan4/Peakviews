"""Shared helpers for the runtime verification scripts: isolation, evidence and results."""

import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]


def app_copy() -> Path:
    """Copy the app sources to a fresh temp dir. paths.app_dir() follows the source file,
    so calibration, sources, segments and output of the copy never touch the real ones."""
    dest = Path(tempfile.mkdtemp(prefix="peakview-app-"))
    for source in REPO.glob("*.py"):
        shutil.copy2(source, dest / source.name)
    shutil.copytree(REPO / "web", dest / "web")
    return dest


def use_app(app: Path) -> None:
    """Import the app modules from the isolated copy, never from the repository."""
    sys.path.insert(0, str(app))
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def evidence_dir(name: str, requested: str | None = None) -> Path:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(requested) if requested else Path(tempfile.gettempdir()) / "peakview-verify" / f"{name}-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    return out


class Results:
    def __init__(self, name: str, out: Path):
        self.name, self.out, self.rows = name, out, []

    def check(self, check_id: str, ok, detail="") -> None:
        self._add("PASS" if ok else "FAIL", check_id, detail)

    def note(self, check_id: str, detail) -> None:
        """An observation that is reported, not judged."""
        self._add("NOTE", check_id, detail)

    def _add(self, result, check_id, detail) -> None:
        self.rows.append({"result": result, "id": check_id, "detail": str(detail)})
        print(f"{result} {check_id}: {detail}", flush=True)

    def finish(self) -> int:
        failed = [r["id"] for r in self.rows if r["result"] == "FAIL"]
        passed = sum(r["result"] == "PASS" for r in self.rows)
        report = self.out / f"{self.name}.json"
        report.write_text(json.dumps(self.rows, indent=2), encoding="utf-8")
        print(f"\n{self.name}: {passed} passed, {len(failed)} failed {failed}\nevidence: {self.out}")
        return 1 if failed else 0
