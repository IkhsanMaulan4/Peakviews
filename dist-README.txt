PeakView — viewer counter peak tracker
=======================================

QUICK START
-----------
1. Extract this folder to Documents or Desktop.
   DO NOT extract to "Program Files" or any read-only location —
   the app needs to write calibration.json and the output/ folder
   next to PeakView.exe.

2. Double-click PeakView.exe.

3. First run: a calibration overlay will appear. Drag a box over
   each viewer-counter number on your screen. Press S to skip a
   source you don't have. Press Enter to save.

4. Click Next/Prev to switch segments as the match progresses.
   Peak values for each segment are auto-saved to output/peak_*.txt.
   A viewer-count log is also saved every 5 seconds to
   output/timeline_*.csv. If a source label turns yellow/red, its
   counter has not been readable for 5s/15s (check the stream window).

5. Click Report to generate an Excel file (output/laporan_peak_*.xlsx)
   with a summary, per-segment details, and the viewer curve.

6. Click "Go to web" to open the dashboard in your browser. Scan the
   QR code with a phone on the same WiFi to switch segments from the
   phone. When Windows Firewall asks, allow "Private" networks only.
   Click "Stop server" in the dialog when you are done.

TROUBLESHOOTING
---------------
- "Windows protected your PC" (SmartScreen): click "More info" →
  "Run anyway". The app is unsigned (no Microsoft certificate),
  not malicious.

- Antivirus quarantines PeakView.exe: this is a PyInstaller false
  positive. Whitelist PeakView.exe in your antivirus settings.

- App launches but numbers read wrong or stay "--": click
  Recalibrate and make sure each box fits tightly around the digits.
  If still failing, make sure the "_internal" folder next to
  PeakView.exe is present; if missing, re-extract the zip.
