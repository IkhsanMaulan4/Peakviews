"""Compact Tk window: link a source to a TikTok username, Start/Stop, live metrics, CSV export."""
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from screen_utils import place_beside
from tiktok_hub import TikTokHub
from tiktok_live import CONNECTING, ERROR, LIVE, OFFLINE, RECONNECTING, STOPPED
from tiktok_metrics import format_duration

REFRESH_MS = 1000
STATUS_STYLE = {
    CONNECTING: ("Connecting", "black", "#ffe08a"),
    LIVE: ("Live", "white", "#1a9c4b"),
    RECONNECTING: ("Reconnecting", "black", "#ffb74d"),
    OFFLINE: ("Offline", "white", "#6b7280"),
    ERROR: ("Error", "white", "#d32f2f"),
    STOPPED: ("Stopped", "black", "#d1d5db"),
}
STALE_STYLE = ("Stale", "black", "gold")
IDLE_STYLE = ("-", "gray", None)


def _num(value) -> str:
    return "--" if value is None else f"{value:,}".replace(",", ".")


class TikTokDialog(tk.Toplevel):
    def __init__(self, root: tk.Tk, hub: TikTokHub, sources: list, on_close):
        super().__init__(root)
        self._hub = hub
        self._sources = sources
        self._on_close = on_close
        self._rows = {}
        self.title("TikTok LIVE")
        self.attributes("-topmost", True)
        self.resizable(False, False)
        self.protocol("WM_DELETE_WINDOW", self._close)

        tk.Label(
            self, text="Username / URL TikTok LIVE per source. Source yang aktif memakai angka TikTok (tanpa OCR).",
            fg="gray", font=("Arial", 8), wraplength=420, justify="left",
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=8, pady=(8, 4))

        links = hub.links()
        for i, src in enumerate(sources):
            self._rows[src] = self._build_row(src, links.get(src, ""), 1 + i * 2)

        tk.Label(
            self, text="Data dari TikTok (tidak resmi). Peak/Average hanya selama monitoring. Jam = WIB.",
            fg="gray", font=("Arial", 7), wraplength=420, justify="left",
        ).grid(row=2 + len(sources) * 2, column=0, columnspan=4, sticky="w", padx=8, pady=(4, 8))

        place_beside(self, root)
        self._refresh()

    def _build_row(self, src, username, grid_row):
        tk.Label(self, text=src, font=("Arial", 9, "bold"), width=10, anchor="w").grid(
            row=grid_row, column=0, sticky="w", padx=(8, 2), pady=(6, 0))
        var = tk.StringVar(value=username)
        entry = tk.Entry(self, textvariable=var, width=26)
        entry.grid(row=grid_row, column=1, padx=2, pady=(6, 0))
        entry.bind("<Return>", lambda _e, s=src: self._start(s))
        buttons = tk.Frame(self)
        buttons.grid(row=grid_row, column=2, padx=2, pady=(6, 0))
        start = tk.Button(buttons, text="Start", width=6, command=lambda s=src: self._start(s))
        start.pack(side="left", padx=1)
        stop = tk.Button(buttons, text="Stop", width=5, command=lambda s=src: self._stop(s))
        stop.pack(side="left", padx=1)
        export = tk.Button(buttons, text="CSV", width=4, command=lambda s=src: self._export(s))
        export.pack(side="left", padx=1)
        status = tk.Label(self, text="-", width=12, font=("Arial", 8, "bold"))
        status.grid(row=grid_row, column=3, padx=(2, 8), pady=(6, 0))
        metrics = tk.Label(self, text="", font=("Consolas", 9), anchor="w", justify="left")
        metrics.grid(row=grid_row + 1, column=0, columnspan=4, sticky="w", padx=(18, 8))
        return {"var": var, "start": start, "stop": stop, "export": export, "status": status, "metrics": metrics}

    # --- actions (network work happens off the Tk thread) --------------------

    def _start(self, src):
        raw = self._rows[src]["var"].get()
        self._rows[src]["start"].config(state="disabled")
        self._in_background(lambda: self._hub.start(src, raw), src, "Start")

    def _stop(self, src):
        self._rows[src]["stop"].config(state="disabled")
        self._in_background(lambda: self._hub.stop(src), src, "Stop")

    def _in_background(self, work, src, label):
        def run():
            error = None
            try:
                work()
            except ValueError as exc:
                error = str(exc)
            except Exception as exc:  # unexpected: show instead of dying silently
                error = f"{type(exc).__name__}: {exc}"
            try:
                self.after(0, lambda: self._done(src, label, error))
            except (tk.TclError, RuntimeError):
                pass

        threading.Thread(target=run, name=f"tiktok-ui-{src}", daemon=True).start()

    def _done(self, src, label, error):
        if not self.winfo_exists():
            return
        self._rows[src]["start"].config(state="normal")
        self._rows[src]["stop"].config(state="normal")
        if error:
            messagebox.showerror(f"TikTok {label}", f"{src}: {error}", parent=self)
        self._refresh_once()

    def _export(self, src):
        path = self._hub.export_path(src)
        if path is None or not path.exists():
            messagebox.showinfo("Export CSV", f"{src}: belum ada data monitoring.", parent=self)
            return
        target = filedialog.asksaveasfilename(
            parent=self, title="Simpan riwayat TikTok", initialfile=path.name,
            defaultextension=".csv", filetypes=[("CSV", "*.csv")],
        )
        if not target:
            return
        try:
            shutil.copyfile(path, target)
        except OSError as exc:
            messagebox.showerror("Export CSV", str(exc), parent=self)

    # --- rendering ------------------------------------------------------------

    def _refresh(self):
        if not self.winfo_exists():
            return
        self._refresh_once()
        self.after(REFRESH_MS, self._refresh)

    def _refresh_once(self):
        snapshot = self._hub.snapshot()
        for src, row in self._rows.items():
            snap = snapshot.get(src)
            if snap is None:
                text, fg, bg = IDLE_STYLE
                row["status"].config(text=text, fg=fg, bg=self.cget("bg"))
                row["metrics"].config(text="")
                continue
            text, fg, bg = STALE_STYLE if snap["stale"] else STATUS_STYLE.get(snap["status"], IDLE_STYLE)
            row["status"].config(text=text, fg=fg, bg=bg or self.cget("bg"))
            row["metrics"].config(text=self._metrics_text(snap))

    @staticmethod
    def _metrics_text(snap) -> str:
        line = (
            f"@{snap['username']}  Now {_num(snap['current'])}  Peak {_num(snap['peak'])}  "
            f"Avg {_num(snap['average'])}  {format_duration(snap['duration'])}"
        )
        if snap.get("last_updated"):
            line += f"\n  update {snap['last_updated'][11:]} WIB"
        if snap.get("error"):
            line += f"  ({snap['error'][:60]})"
        return line

    def _close(self):
        self._on_close()
        self.destroy()
