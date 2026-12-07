"""In-memory server state shared by all routes: the VNA, recent sweeps and references."""
from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass

from fastapi import HTTPException

from . import processing
from .vna import VNA, Sweep


@dataclass
class Reference:
    sweep_id: str
    source: str  # "sweep <id>" or the library path it was loaded from


class State:
    def __init__(self) -> None:
        self.vna: VNA | None = None
        self.sweeps: OrderedDict[str, Sweep] = OrderedDict()
        self.references: dict[str, Reference] = {}  # "background" | "plate"
        self.lock = threading.Lock()  # serialises access to the VNA
        self.recorder = None  # sessions.Recorder while a recording runs

    def add(self, sw: Sweep, keep: int = 100) -> Sweep:
        self.sweeps[sw.id] = sw
        # Keep memory bounded, but never drop a sweep used as a reference.
        pinned = {r.sweep_id for r in self.references.values()}
        droppable = [k for k in self.sweeps if k not in pinned]
        for k in droppable[: max(0, len(self.sweeps) - keep)]:
            del self.sweeps[k]
        return sw

    def get(self, sweep_id: str | None) -> Sweep:
        if not self.sweeps:
            raise HTTPException(404, "No sweeps yet - run a sweep or load a saved scan first")
        if sweep_id is None:
            return next(reversed(self.sweeps.values()))
        if sweep_id not in self.sweeps:
            raise HTTPException(404, f"Unknown sweep id {sweep_id}")
        return self.sweeps[sweep_id]

    def require_vna(self) -> VNA:
        if self.vna is None:
            raise HTTPException(409, "Not connected to a VNA")
        return self.vna

    def reference_sweep(self, kind: str) -> Sweep | None:
        ref = self.references.get(kind)
        if ref is None or ref.sweep_id not in self.sweeps:
            return None
        return self.sweeps[ref.sweep_id]

    def matching_reference(self, kind: str, sw: Sweep, param: str = "s11"):
        """The reference's data for `param`, checked to have the same frequencies as `sw`."""
        ref = self.reference_sweep(kind)
        if ref is None:
            return None
        if len(ref.freq_hz) != len(sw.freq_hz) or not np_allclose(ref.freq_hz, sw.freq_hz):
            raise HTTPException(409, f"The {kind} reference has different frequencies - "
                                     f"use one recorded with the same start/stop/points")
        return getattr(ref, param)


def np_allclose(a, b) -> bool:
    import numpy as np

    return bool(np.allclose(a, b, rtol=1e-6))


def sweep_json(sw: Sweep, include_data: bool = True) -> dict:
    d = {
        "id": sw.id, "timestamp": sw.timestamp, "source": sw.source, "label": sw.label,
        "settings": sw.settings.__dict__, "points": int(len(sw.freq_hz)),
    }
    if include_data:
        d.update({
            "freq_hz": sw.freq_hz.tolist(),
            "s11": {"re": sw.s11.real.tolist(), "im": sw.s11.imag.tolist()},
            "s21": {"re": sw.s21.real.tolist(), "im": sw.s21.imag.tolist()},
            "s11_db": processing.to_db(sw.s11).tolist(),
            "s21_db": processing.to_db(sw.s21).tolist(),
            "swr": processing.swr(sw.s11).tolist(),
        })
    return d


state = State()
