"""Resolve runtime paths so the app works both as a PyInstaller bundle and from source."""
import sys
from pathlib import Path


def app_dir() -> Path:
    """User-facing app folder for calibration.json and output/.
    - Frozen (PyInstaller bundle): the folder containing PeakView.exe.
    - Source: the repo root (parent of this file).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent
