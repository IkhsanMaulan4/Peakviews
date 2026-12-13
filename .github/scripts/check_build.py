"""Check that a PyInstaller bundle holds the files PeakView needs at run time.

It proves the files are there, not that the program starts: that needs exe_check.py on a desktop (docs/CI.md).

    python .github/scripts/check_build.py dist/PeakView
"""

import sys
from pathlib import Path

REQUIRED = (
    "PeakView.exe",
    # Tcl/Tk
    "_internal/_tkinter.pyd",
    "_internal/tcl86t.dll",
    "_internal/tk86t.dll",
    "_internal/_tcl_data/init.tcl",
    "_internal/_tk_data/tk.tcl",
    # OCR
    "_internal/rapidocr_onnxruntime/config.yaml",
    "_internal/rapidocr_onnxruntime/models/ch_PP-OCRv3_det_infer.onnx",
    "_internal/rapidocr_onnxruntime/models/ch_PP-OCRv3_rec_infer.onnx",
    "_internal/rapidocr_onnxruntime/models/ch_ppocr_mobile_v2.0_cls_infer.onnx",
    "_internal/onnxruntime/capi/onnxruntime.dll",
    "_internal/onnxruntime/capi/onnxruntime_pybind11_state.pyd",
    # TikTok LIVE
    "_internal/TikTokLive",
    "_internal/TikTokLiveProto",
    "_internal/EulerApiSdk",
    "_internal/betterproto2",
    # Web dashboard
    "_internal/web/index.html",
    "_internal/web/app.js",
    "_internal/web/style.css",
    "_internal/web/tiktok.js",
    "_internal/web/vendor",
)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    bundle = Path(sys.argv[1])
    missing = [name for name in REQUIRED if not (bundle / name).exists()]
    for name in missing:
        print(f"FAIL: missing {name}")
    print(f"{bundle}: {len(REQUIRED) - len(missing)}/{len(REQUIRED)} required entries present")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
