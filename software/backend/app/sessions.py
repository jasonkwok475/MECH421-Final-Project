"""Recording sessions: sweep continuously in a background thread and save every sweep.

The recorder keeps running if the browser is closed; stop it from the GUI or POST /api/sessions/stop.
"""
from __future__ import annotations

import csv
import json
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException

from . import library
from .state import State
from .touchstone import write_s2p
from .vna import NanoVNAError, Sweep, SweepSettings


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Recorder:
    def __init__(self, st: State, folder: str, name: str, notes: str, settings: SweepSettings,
                 interval_s: float = 0.0, max_sweeps: int | None = None,
                 max_duration_s: float | None = None, save_references: bool = True):
        self.st = st
        self.settings = settings
        self.interval_s = max(0.0, interval_s)
        self.max_sweeps = max_sweeps
        self.max_duration_s = max_duration_s
        self.notes = notes

        parent = library.make_folder(folder)["path"] if folder.strip("/") else ""
        stem = library.safe_name(name)
        base = library.resolve(parent, must_exist=False)
        d = base / stem
        if d.exists():  # never overwrite: add a time suffix
            d = base / f"{stem}_{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        (d / "sweeps").mkdir(parents=True)
        self.dir: Path = d
        self.path = library.rel(d)

        self.count = 0
        self.started = _now()
        self._t0 = time.monotonic()
        self.stopped: str | None = None
        self.stop_reason: str | None = None
        self.error: str | None = None
        self.last_sweep_id: str | None = None
        self._stop = threading.Event()

        refs = {}
        if save_references:
            (d / "references").mkdir()
            for kind in ("background", "plate"):
                ref = st.reference_sweep(kind)
                if ref is not None:
                    write_s2p(d / "references" / f"{kind}.s2p", ref.freq_hz, ref.s11, ref.s21,
                              comments=[f"{kind} reference ({st.references[kind].source})"])
                    refs[kind] = st.references[kind].source
        self.references = refs

        with (d / "index.csv").open("w", newline="") as fh:
            csv.writer(fh).writerow(["index", "timestamp", "elapsed_s", "file"])
        self._write_meta()
        self._thread = threading.Thread(target=self._run, name=f"recorder-{stem}", daemon=True)

    # ------------------------------------------------------------ control
    def start(self) -> "Recorder":
        self._thread.start()
        return self

    def stop(self, reason: str = "stopped by user", wait: float = 30.0) -> None:
        if self.stop_reason is None:
            self.stop_reason = reason
        self._stop.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout=wait)

    @property
    def active(self) -> bool:
        return self._thread.is_alive()

    # ---------------------------------------------------------------- loop
    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                if self.max_sweeps and self.count >= self.max_sweeps:
                    self.stop_reason = self.stop_reason or f"reached {self.max_sweeps} sweeps"
                    break
                if self.max_duration_s and time.monotonic() - self._t0 >= self.max_duration_s:
                    self.stop_reason = self.stop_reason or f"reached {self.max_duration_s:g} s"
                    break
                t_start = time.monotonic()
                vna = self.st.vna
                if vna is None:
                    raise NanoVNAError("VNA disconnected")
                with self.st.lock:
                    sw = vna.sweep(self.settings)
                self._save(sw)
                wait = self.interval_s - (time.monotonic() - t_start)
                if wait > 0:
                    self._stop.wait(wait)
        except Exception as e:  # keep what was recorded; report the error
            self.error = str(e)
            self.stop_reason = self.stop_reason or "error"
        finally:
            self.stopped = _now()
            self._write_meta()

    def _save(self, sw: Sweep) -> None:
        self.count += 1
        fname = f"sweeps/{self.count:05d}.s2p"
        write_s2p(self.dir / fname, sw.freq_hz, sw.s11, sw.s21,
                  comments=[f"{self.path} sweep {self.count} | {sw.timestamp}"])
        elapsed = time.monotonic() - self._t0
        with (self.dir / "index.csv").open("a", newline="") as fh:
            csv.writer(fh).writerow([self.count, sw.timestamp, f"{elapsed:.3f}", fname])
        sw.label = f"{self.path}#{self.count}"
        self.st.add(sw)
        self.last_sweep_id = sw.id
        if self.count % 10 == 0:
            self._write_meta()

    def _write_meta(self) -> None:
        meta = {
            "name": self.dir.name, "path": self.path, "notes": self.notes,
            "settings": self.settings.__dict__, "interval_s": self.interval_s,
            "max_sweeps": self.max_sweeps, "max_duration_s": self.max_duration_s,
            "started": self.started, "stopped": self.stopped, "stop_reason": self.stop_reason,
            "sweep_count": self.count, "error": self.error, "references": self.references,
            "source": getattr(self.st.vna, "kind", None),
        }
        (self.dir / "session.json").write_text(json.dumps(meta, indent=2))

    def status(self) -> dict:
        return {
            "active": self.active, "path": self.path, "name": self.dir.name,
            "count": self.count, "started": self.started, "stopped": self.stopped,
            "elapsed_s": round(time.monotonic() - self._t0, 1) if self.active else None,
            "interval_s": self.interval_s, "max_sweeps": self.max_sweeps,
            "max_duration_s": self.max_duration_s, "last_sweep_id": self.last_sweep_id,
            "error": self.error, "stop_reason": self.stop_reason, "references": self.references,
        }


def require_not_recording(st: State) -> None:
    if st.recorder is not None and st.recorder.active:
        raise HTTPException(409, "A recording session is running - stop it first")
