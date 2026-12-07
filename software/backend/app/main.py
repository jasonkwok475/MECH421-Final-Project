"""FastAPI backend for the MECH 421 ice radar.

Run (from software/backend):
    uv run uvicorn app.main:app --reload --port 8000
Docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import json
import logging
from contextlib import asynccontextmanager
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import config, library, permittivity, processing, robust
from .sessions import Recorder, require_not_recording
from .state import Reference, State, state as _initial_state, sweep_json
from .vna import MockVNA, NanoVNA, NanoVNAError, SweepSettings, list_ports

log = logging.getLogger("uvicorn.error")
state: State = _initial_state  # tests replace this with a fresh State()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    # Stop recording and release the COM port so the next run (or NanoVNA-Saver) can open it.
    if state.recorder is not None:
        state.recorder.stop("server shutdown")
    if state.vna is not None:
        log.info("Closing %s", state.vna.port)
        state.vna.close()
        state.vna = None


app = FastAPI(title="MECH 421 Ice Radar Backend", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ----------------------------------------------------------------- connection
class ConnectRequest(BaseModel):
    port: str = Field(..., description='Serial port (e.g. "COM5") or "mock" for the simulator')
    max_points_per_scan: int = Field(101, ge=11, le=1001,
                                     description="101 for NanoVNA-H; up to 401 for H4 on DiSlord firmware")


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/ports")
def ports() -> list[dict]:
    try:
        found = list_ports()
    except Exception as e:  # driver / permission problems while enumerating
        log.exception("Listing serial ports failed")
        raise HTTPException(500, f"Listing serial ports failed: {e}")
    return found + [{"device": "mock", "description": "Simulated VNA (no hardware)",
                     "hwid": "", "likely_nanovna": False}]


@app.post("/api/connect")
def connect(req: ConnectRequest) -> dict:
    require_not_recording(state)
    with state.lock:
        if state.vna is not None:
            state.vna.close()
            state.vna = None
        try:
            state.vna = MockVNA() if req.port == "mock" else NanoVNA(
                req.port, max_points_per_scan=req.max_points_per_scan)
        except Exception as e:  # NanoVNAError, SerialException (OSError), ...
            raise HTTPException(502, f"Could not open {req.port}: {e}")
    return status()


@app.post("/api/disconnect")
def disconnect() -> dict:
    if state.recorder is not None and state.recorder.active:
        state.recorder.stop("disconnected")
    with state.lock:
        if state.vna is not None:
            state.vna.close()
        state.vna = None
    return status()


def _refs_json() -> dict:
    out = {}
    for k, r in state.references.items():
        sw = state.sweeps.get(r.sweep_id)
        if sw is not None:
            out[k] = {**sweep_json(sw, False), "source": r.source}
    return out


@app.get("/api/status")
def status() -> dict:
    vna = state.vna
    return {
        "connected": vna is not None,
        "port": vna.port if vna else None,
        "kind": vna.kind if vna else None,
        "info": vna.info() if vna else None,
        "references": _refs_json(),
        "sweep_count": len(state.sweeps),
        "data_dir": str(config.DATA_DIR),
        "recording": state.recorder.status() if state.recorder is not None else None,
    }


# ---------------------------------------------------------------------- sweep
class SweepRequest(BaseModel):
    start_hz: float = Field(500e6, gt=0)
    stop_hz: float = Field(1.5e9, gt=0)
    points: int = Field(101, ge=4, le=4001)
    averages: int = Field(1, ge=1, le=64)

    def settings(self) -> SweepSettings:
        if self.stop_hz <= self.start_hz:
            raise HTTPException(422, "stop_hz must be greater than start_hz")
        return SweepSettings(self.start_hz, self.stop_hz, self.points, self.averages)


@app.post("/api/sweep")
def sweep(req: SweepRequest) -> dict:
    require_not_recording(state)
    vna = state.require_vna()
    settings = req.settings()
    try:
        with state.lock:
            sw = vna.sweep(settings)
    except NanoVNAError as e:
        raise HTTPException(502, str(e))
    state.add(sw)
    return sweep_json(sw)


@app.get("/api/sweeps")
def sweeps() -> list[dict]:
    return [sweep_json(s, False) for s in reversed(state.sweeps.values())]


@app.get("/api/sweeps/{sweep_id}")
def get_sweep(sweep_id: str) -> dict:
    return sweep_json(state.get(None if sweep_id == "latest" else sweep_id))


# ----------------------------------------------------------------- references
RefKind = Literal["background", "plate"]


class ReferenceRequest(BaseModel):
    sweep_id: str | None = Field(None, description="A sweep in memory (default: the latest)")
    path: str | None = Field(None, description="Or a saved scan / session in the library")
    index: int | None = Field(None, description="Sweep number when `path` is a session")
    average: bool = Field(False, description="Use the average of all the session's sweeps")


@app.post("/api/references/{kind}")
def set_reference(kind: RefKind, req: ReferenceRequest) -> dict:
    if req.path:
        sw = state.add(library.load_item(req.path, req.index, req.average))
        source = sw.label or req.path
    else:
        sw = state.get(req.sweep_id)
        source = sw.label or f"sweep {sw.id}"
    state.references[kind] = Reference(sweep_id=sw.id, source=source)
    return status()


@app.delete("/api/references/{kind}")
def clear_reference(kind: RefKind) -> dict:
    state.references.pop(kind, None)
    return status()


# --------------------------------------------------------------------- A-scan
class AScanRequest(BaseModel):
    sweep_id: str | None = None
    param: Literal["s11", "s21"] = "s11"
    subtract_background: bool = True
    use_plate_for_eps: bool = True
    window: Literal["hann", "hamming", "blackman", "rect"] = "hann"
    gate_ns: float = Field(0.0, ge=0)
    eps_r: float = Field(3.2, gt=1)
    max_range_m: float = Field(5.0, gt=0)
    min_sep_ns: float = Field(0.6, ge=0)


@app.post("/api/ascan")
def ascan(req: AScanRequest) -> dict:
    sw = state.get(req.sweep_id)
    s = getattr(sw, req.param)
    bg = state.matching_reference("background", sw, req.param) if req.subtract_background else None
    plate = state.matching_reference("plate", sw, req.param) if req.use_plate_for_eps else None
    ref_bg = state.references.get("background")
    if ref_bg is not None and ref_bg.sweep_id == sw.id:
        bg = None  # A-scan of the background itself: show it raw
    result = processing.ascan(sw.freq_hz, s, background=bg, plate=plate, window=req.window,
                              gate_ns=req.gate_ns, eps_r=req.eps_r,
                              max_range_m=req.max_range_m, min_sep_ns=req.min_sep_ns)
    result["sweep_id"] = sw.id
    result["background_subtracted"] = bg is not None
    return result


# ---------------------------------------------------------- saving one scan
class SaveRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    folder: str = Field("", description="Library folder, e.g. 'lake/day1' (created if missing)")
    sweep_id: str | None = None
    notes: str = ""


@app.post("/api/measurements")
def save_measurement(req: SaveRequest) -> dict:
    return library.save_scan(state.get(req.sweep_id), req.folder, req.name, req.notes)


# ------------------------------------------------------------ recording sessions
class SessionStart(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    folder: str = ""
    notes: str = ""
    sweep: SweepRequest = SweepRequest()
    interval_s: float = Field(0.0, ge=0, le=3600, description="Time between sweep starts; 0 = back to back")
    max_sweeps: int | None = Field(None, ge=1)
    max_duration_s: float | None = Field(None, gt=0)
    save_references: bool = True


@app.post("/api/sessions/start")
def start_session(req: SessionStart) -> dict:
    require_not_recording(state)
    state.require_vna()
    state.recorder = Recorder(state, req.folder, req.name, req.notes, req.sweep.settings(),
                              req.interval_s, req.max_sweeps, req.max_duration_s,
                              req.save_references).start()
    return state.recorder.status()


@app.post("/api/sessions/stop")
def stop_session() -> dict:
    if state.recorder is None:
        raise HTTPException(404, "No recording session")
    state.recorder.stop()
    return state.recorder.status()


@app.get("/api/sessions/active")
def active_session() -> dict:
    return state.recorder.status() if state.recorder is not None else {"active": False}


# --------------------------------------------------------------------- library
@app.get("/api/library")
def library_tree() -> dict:
    return library.tree()


class FolderRequest(BaseModel):
    path: str = Field(..., min_length=1)


@app.post("/api/library/folders")
def library_new_folder(req: FolderRequest) -> dict:
    return library.make_folder(req.path)


class MoveRequest(BaseModel):
    path: str
    dest_folder: str = ""
    new_name: str | None = None


@app.post("/api/library/move")
def library_move(req: MoveRequest) -> dict:
    _not_recording_into(req.path)
    return library.move(req.path, req.dest_folder, req.new_name)


class PathRequest(BaseModel):
    path: str


@app.post("/api/library/trash")
def library_trash(req: PathRequest) -> dict:
    _not_recording_into(req.path)
    return library.trash(req.path)


def _not_recording_into(path: str) -> None:
    rec = state.recorder
    if rec is not None and rec.active and (rec.path == path or rec.path.startswith(path.rstrip("/") + "/")):
        raise HTTPException(409, "That item is being recorded into - stop the session first")


@app.get("/api/library/session")
def library_session(path: str) -> dict:
    return library.session_info(path)


class LoadRequest(BaseModel):
    path: str
    index: int | None = None
    average: bool = False


@app.post("/api/library/load")
def library_load(req: LoadRequest) -> dict:
    return sweep_json(state.add(library.load_item(req.path, req.index, req.average)))


@app.get("/api/library/waterfall")
def library_waterfall(path: str, param: Literal["s11", "s21"] = "s11",
                      max_range_m: float = Query(3.0, gt=0), subtract_background: bool = True,
                      max_sweeps: int = Query(400, ge=2, le=5000)) -> dict:
    """A-scans of every sweep in a session stacked over time (rows = sweeps)."""
    info = library.session_info(path)
    rows = info["sweeps"]
    if not rows:
        raise HTTPException(404, "This session has no sweeps")
    step = max(1, int(np.ceil(len(rows) / max_sweeps)))
    picked = rows[::step]
    first = library.load_session_sweep(path, picked[0]["index"])

    bg, bg_source = None, None
    if subtract_background:
        try:
            bg = state.matching_reference("background", first, param)
            bg_source = state.references["background"].source if bg is not None else None
        except HTTPException:
            bg = None
        if bg is None:
            own = library.load_session_reference(path, "background")
            if (own is not None and len(own.freq_hz) == len(first.freq_hz)
                    and np.allclose(own.freq_hz, first.freq_hz, rtol=1e-6)):
                bg, bg_source = getattr(own, param), "session's own background"

    mags, times, idxs = [], [], []
    rng = None
    for r in picked:
        sw = library.load_session_sweep(path, r["index"])
        t, tr = processing.time_domain(sw.freq_hz, getattr(sw, param), bg)
        keep = t <= 2 * max_range_m / processing.C0
        if rng is None:
            rng = (t[keep] * processing.C0 / 2)
            # Downsample the range axis to ~300 bins for the browser.
            rstep = max(1, len(rng) // 300)
            rng = rng[::rstep]
        mags.append(np.round(processing.to_db(tr[keep][::rstep]), 2).tolist())
        times.append(r["elapsed_s"])
        idxs.append(r["index"])
    return {"path": path, "range_m": rng.tolist(), "elapsed_s": times, "index": idxs,
            "mag_db": mags, "background": bg_source, "step": step, "total_sweeps": len(rows)}


# ----------------------------------------------------------------- robust analysis
def _item_sweeps(path: str, index: int | None = None):
    """(freq, sweeps (n, F), label) for a scan, one session sweep, or all sweeps of a session."""
    p = library.resolve(path)
    if library.kind_of(p) == "session" and index is None:
        rows = library.session_index(p)
        if not rows:
            raise HTTPException(404, f"{path} has no sweeps")
        sws = [library.load_session_sweep(path, r["index"]) for r in rows]
        f = sws[0].freq_hz
        for sw in sws:
            if len(sw.freq_hz) != len(f) or not np.allclose(sw.freq_hz, f, rtol=1e-6):
                raise HTTPException(409, f"{path}: sweeps have different frequencies")
        return f, np.array([sw.s11 for sw in sws]), path
    sw = library.load_item(path, index)
    return sw.freq_hz, sw.s11[None, :], sw.label


def _same_f(a, b, what):
    if len(a) != len(b) or not np.allclose(a, b, rtol=1e-6):
        raise HTTPException(409, f"{what} has different frequencies from the target")


@app.get("/api/analysis/config")
def analysis_config_get() -> dict:
    cfg = robust.load_config()
    return {"config": robust.asdict(cfg), "digest": cfg.digest(), "file": str(robust.CONFIG_FILE.name),
            "saved": robust.CONFIG_FILE.exists()}


@app.put("/api/analysis/config")
def analysis_config_put(changes: dict) -> dict:
    cfg = robust.load_config()
    for k, v in changes.items():
        if not hasattr(cfg, k):
            raise HTTPException(422, f"Unknown setting {k!r}")
        setattr(cfg, k, v)
    robust.save_config(cfg)
    return analysis_config_get()


class CalPoint(BaseModel):
    path: str
    index: int | None = None
    height_m: float = Field(..., ge=0, le=5)


class CalibrateRequest(BaseModel):
    points: list[CalPoint] = Field(..., min_length=1, max_length=10)
    background_path: str
    r_min_m: float = 0.3
    r_max_m: float = 3.0
    apply: bool = False


@app.post("/api/analysis/calibrate_range")
def analysis_calibrate(req: CalibrateRequest) -> dict:
    """Plate (or water) at known heights -> screen distance = offset + slope * height."""
    cfg = robust.load_config()
    fb, bgs, _ = _item_sweeps(req.background_path)
    band = robust.auto_band(fb, bgs, cfg)
    pts, rows = [], []
    for pt in req.points:
        f, X, label = _item_sweeps(pt.path, pt.index)
        _same_f(f, fb, "The background")
        x = robust._patch(f, X.mean(0) - bgs.mean(0), band.bad_points_hz)
        r, tr = robust._ascan(f, x, band.f_lo_hz, band.f_hi_hz, "hann")
        d = to_db_safe(tr)
        sel = np.where((r >= req.r_min_m) & (r <= req.r_max_m))[0]
        i = int(sel[np.argmax(d[sel])])
        rr, dd = robust._refine(r, d, i)
        pts.append((pt.height_m, rr))
        rows.append({"path": pt.path, "label": label, "height_m": pt.height_m, "distance_m": rr, "echo_db": dd})
    fit = robust.calibrate_range(pts)
    if req.apply:
        cfg.range_offset_m = round(fit["offset_m"], 4)
        robust.save_config(cfg)
    return {"points": rows, "fit": fit, "band": robust.asdict(band), "applied": req.apply,
            "config_digest": robust.load_config().digest()}


def to_db_safe(x):
    return processing.to_db(x)


class RobustRequest(BaseModel):
    target_path: str
    target_index: int | None = Field(None, description="One sweep of a session; omit to average all")
    background_path: str = Field(..., description="Background; a session (4+ sweeps) enables the control")
    background2_path: str | None = Field(None, description="A second background, e.g. taken after the target")
    plate_path: str | None = Field(None, description="Plate at the ice-top height, same band: enables the echo-model fit")
    save: bool = False


@app.post("/api/analysis/thickness")
def analysis_thickness(req: RobustRequest) -> dict:
    cfg = robust.load_config()
    f, X, label = _item_sweeps(req.target_path, req.target_index)
    fb, bgs, bg_label = _item_sweeps(req.background_path)
    _same_f(fb, f, "The background")
    bg2 = plate = None
    if req.background2_path:
        f2, B2, _ = _item_sweeps(req.background2_path)
        _same_f(f2, f, "The second background")
        bg2 = B2.mean(0)
    if req.plate_path:
        fp, P, _ = _item_sweeps(req.plate_path)
        _same_f(fp, f, "The plate reference")
        plate = P.mean(0)
    out = robust.analyse(f, X.mean(0), bgs, cfg, bg2=bg2, plate=plate)
    out.update({"target": label, "target_sweeps": int(len(X)), "background": bg_label,
                "background2": req.background2_path, "plate": req.plate_path})
    if req.save:
        from datetime import datetime
        name = f"{datetime.now():%Y%m%d-%H%M%S}_{library.safe_name(req.target_path.replace('/', '_'))}.json"
        path = robust.results_dir() / name
        path.write_text(json.dumps(out, indent=1))
        out["saved_to"] = str(path.relative_to(config.DATA_DIR.parent.parent)) if config.DATA_DIR.parent.parent in path.parents else str(path)
    return out


# ----------------------------------------------------------------- thickness over time
class ThicknessRequest(BaseModel):
    path: str = Field(..., description="A recorded session")
    background: Literal["auto", "reference", "session", "item", "none"] = "auto"
    background_path: str | None = Field(None, description="Scan or session (averaged) when background='item'")
    f_min_hz: float = Field(0.0, ge=0)
    f_max_hz: float = Field(2.2e9, gt=0, description="Leave out frequencies the VNA can't measure")
    block_sweeps: int = Field(10, ge=1, le=1000, description="Average this many consecutive sweeps per point")
    r_min_m: float = Field(0.3, ge=0, description="Search window for the two echoes (distance from the VNA port)")
    r_max_m: float = Field(2.0, gt=0)
    eps_r: float = Field(3.15, ge=1, le=90)
    min_sep_m: float = Field(0.06, gt=0)
    prominence_db: float = Field(1.5, gt=0)
    gated: bool = Field(False, description="Use analysis_config.json gates and the background control")


@app.post("/api/library/thickness")
def library_thickness(req: ThicknessRequest) -> dict:
    """Track the ice top and bottom echoes through a session; thickness = gap / sqrt(eps)."""
    p = library.session_dir(req.path)
    rows = library.session_index(p)
    if not rows:
        raise HTTPException(404, "This session has no sweeps")
    first = library.load_session_sweep(req.path, rows[0]["index"])
    f = first.freq_hz
    band = (f >= req.f_min_hz) & (f <= req.f_max_hz)
    if band.sum() < 8:
        raise HTTPException(422, "Fewer than 8 frequency points in that band")

    def same_f(sw):
        return len(sw.freq_hz) == len(f) and np.allclose(sw.freq_hz, f, rtol=1e-6)

    bg, bg_source = None, None
    if req.background in ("auto", "reference"):
        ref = state.matching_reference("background", first, "s11")
        if ref is not None:
            bg, bg_source = ref, state.references["background"].source
        elif req.background == "reference":
            raise HTTPException(409, "No background reference with this session's frequencies")
    if bg is None and req.background in ("auto", "session"):
        own = library.load_session_reference(req.path, "background")
        if own is not None and same_f(own):
            bg, bg_source = own.s11, "session's own background"
        elif req.background == "session":
            raise HTTPException(409, "The session's saved background doesn't match its frequencies")
    if req.background == "item":
        if not req.background_path:
            raise HTTPException(422, "Pick the background item")
        b = library.load_item(req.background_path, None, average=True)
        if not same_f(b):
            raise HTTPException(409, f"{b.label} has different frequencies from this session")
        bg, bg_source = b.s11, b.label

    cfg = robust.load_config()
    ctrl = None
    if req.gated and req.background == "item" and req.background_path:
        _, bgs, _ = _item_sweeps(req.background_path)
        if len(bgs) >= 4:
            h = len(bgs) // 2
            ctrl = (bgs[:h].mean(0) - bgs[h:].mean(0))[band]

    out = {k: [] for k in ("elapsed_s", "first_index", "last_index", "top_m", "top_db",
                           "bottom_m", "bottom_db", "thickness_m")}
    n = req.block_sweeps
    for i in range(0, len(rows), n):
        block = rows[i:i + n]
        acc = 0
        for r in block:
            acc = acc + library.load_session_sweep(req.path, r["index"]).s11
        x = acc / len(block)
        t, tr = processing.time_domain(f[band], x[band], None if bg is None else bg[band])
        rng = t * processing.C0 / 2
        if req.gated:
            cd = None
            if ctrl is not None:
                _, ct = processing.time_domain(f[band], ctrl)
                cd = processing.to_db(ct)
            top, bot = robust.pick_gated(rng, processing.to_db(tr), cd, cfg)
        else:
            pk = processing.pick_two_echoes(rng, tr, req.r_min_m, req.r_max_m, req.min_sep_m,
                                            req.prominence_db)
            top, bot = (pk if pk else (None, None))
        out["elapsed_s"].append(float(np.mean([r["elapsed_s"] for r in block])))
        out["first_index"].append(block[0]["index"])
        out["last_index"].append(block[-1]["index"])
        out["top_m"].append(top[0] if top else None)
        out["top_db"].append(top[1] if top else None)
        out["bottom_m"].append(bot[0] if bot else None)
        out["bottom_db"].append(bot[1] if bot else None)
        out["thickness_m"].append((bot[0] - top[0]) / np.sqrt(req.eps_r) if top and bot else None)

    # Flag blocks where an echo jumped (the target moved) relative to the last good block.
    moved, last = [], None
    for tp, bt in zip(out["top_m"], out["bottom_m"]):
        jump = False
        if tp is not None and bt is not None:
            if last and (abs(tp - last[0]) > cfg.max_jump_m or abs(bt - last[1]) > cfg.max_jump_m):
                jump = True
            last = (tp, bt)
        moved.append(jump)
    out["moved"] = moved

    th = np.array([v for v in out["thickness_m"] if v is not None])
    ts = np.array([t for t, v in zip(out["elapsed_s"], out["thickness_m"]) if v is not None])
    summary = {"points": len(out["elapsed_s"]), "with_two_echoes": int(len(th)),
               "median_m": float(np.median(th)) if len(th) else None,
               "spread_m": float(np.std(th)) if len(th) > 1 else None,
               "rate_m_per_h": None}
    if len(th) >= 3 and np.ptp(ts) > 0:
        summary["rate_m_per_h"] = float(np.polyfit(ts, th, 1)[0] * 3600)
    summary["moved_blocks"] = int(sum(moved))
    return {"path": req.path, "background": bg_source, "band_hz": [float(f[band][0]), float(f[band][-1])],
            "eps_r": req.eps_r, "block_sweeps": n, **out, "summary": summary,
            "gated": req.gated, "control": ctrl is not None, "config_digest": cfg.digest() if req.gated else None}


# ----------------------------------------------------------------- compare
class CompareItem(BaseModel):
    path: str
    index: int | None = Field(None, description="One sweep of a session; omit to use the session average")


class CompareRequest(BaseModel):
    items: list[CompareItem] = Field(..., min_length=1, max_length=8)
    param: Literal["s11", "s21"] = "s11"
    background: Literal["reference", "none", "item"] = "reference"
    background_path: str | None = Field(None, description="Scan or session (averaged) used when background='item'")
    max_range_m: float = Field(2.0, gt=0, le=20)
    min_range_m: float = Field(0.0, ge=0, description="Ignore peaks closer than this (antenna ringing)")
    waterfall_rows: int = Field(120, ge=0, le=1000, description="0 = no waterfalls")
    min_prominence_db: float = Field(2.0, ge=0.1, le=40, description="How much a peak must stand out")


def _peaks(rng: np.ndarray, db: np.ndarray, min_range: float, prominence: float = 2.0,
           n: int = 6) -> list[dict]:
    from scipy.signal import find_peaks

    idx, props = find_peaks(db, prominence=prominence)
    out = [(float(rng[i]), float(db[i]), float(p)) for i, p in zip(idx, props["prominences"])
           if rng[i] >= min_range]
    out.sort(key=lambda x: -x[1])
    out = sorted(out[:n])
    return [{"range_m": r, "db": d, "prominence_db": p} for r, d, p in out]


@app.post("/api/compare")
def compare(req: CompareRequest) -> dict:
    """Averaged A-scans (and session waterfalls) of several library items, on one dB scale."""
    loaded = []
    for it in req.items:
        kind = library.kind_of(library.resolve(it.path))
        sw = library.load_item(it.path, it.index, average=it.index is None)
        loaded.append((it, kind, sw))

    def bg_for(sw):
        if req.background == "none":
            return None, None
        if req.background == "item":
            if not req.background_path:
                raise HTTPException(422, "Pick the background item")
            b = library.load_item(req.background_path, None, average=True)
            if len(b.freq_hz) != len(sw.freq_hz) or not np.allclose(b.freq_hz, sw.freq_hz, rtol=1e-6):
                raise HTTPException(409, f"{b.label} has different frequencies from {sw.label}")
            return getattr(b, req.param), b.label
        ref = state.matching_reference("background", sw, req.param)
        return ref, (state.references["background"].source if ref is not None else None)

    out, gmax = [], -np.inf
    for it, kind, sw in loaded:
        bg, bg_label = bg_for(sw)
        t, tr = processing.time_domain(sw.freq_hz, getattr(sw, req.param), bg)
        keep = t <= 2 * req.max_range_m / processing.C0
        rng = t[keep] * processing.C0 / 2
        db = processing.to_db(tr[keep])
        m = rng >= req.min_range_m
        if m.any():
            gmax = max(gmax, float(db[m].max()))
        entry = {"path": it.path, "kind": kind, "label": sw.label, "index": it.index,
                 "n_averaged": sw.settings.averages if kind == "session" and it.index is None else 1,
                 "background": bg_label, "range_m": np.round(rng, 4).tolist(),
                 "mag_db": np.round(db, 2).tolist(), "peaks": _peaks(rng, db, req.min_range_m, req.min_prominence_db),
                 "waterfall": None}
        if kind == "session" and it.index is None and req.waterfall_rows:
            rows = library.session_index(library.session_dir(it.path))
            step = max(1, int(np.ceil(len(rows) / req.waterfall_rows)))
            rstep = max(1, len(rng) // 300)
            mags, times, idxs = [], [], []
            for r in rows[::step]:
                s2 = library.load_session_sweep(it.path, r["index"])
                _, tr2 = processing.time_domain(s2.freq_hz, getattr(s2, req.param), bg)
                mags.append(np.round(processing.to_db(tr2[keep][::rstep]), 2).tolist())
                times.append(r["elapsed_s"])
                idxs.append(r["index"])
            entry["waterfall"] = {"path": it.path, "range_m": np.round(rng[::rstep], 4).tolist(),
                                  "elapsed_s": times, "index": idxs, "mag_db": mags,
                                  "background": bg_label, "step": step, "total_sweeps": len(rows)}
        out.append(entry)
    return {"items": out, "max_db": gmax if np.isfinite(gmax) else 0.0, "param": req.param}


# ----------------------------------------------------------------- permittivity
class FitRequest(BaseModel):
    sweep_id: str | None = None
    height_m: float = Field(0.2, gt=0, le=5, description="Antenna to ice surface (= plate height)")
    d_min: float = Field(0.03, gt=0)
    d_max: float = Field(0.8, gt=0)
    f_min_hz: float = 0.0
    f_max_hz: float = 1e12
    fit_amplitude: bool = False
    known_thickness_m: float | None = Field(None, gt=0, description="Fix the thickness (e.g. measured with a ruler)")
    water_temp_c: float = 0.0
    substrate: Literal["water", "concrete", "air", "metal", "custom"] = "water"
    substrate_eps: float | None = Field(None, ge=1, le=90, description="eps' of the substrate (default per type)")
    substrate_tan_d: float | None = Field(None, ge=0, le=2)
    gap_m: float = Field(0.0, ge=0, le=0.2, description="Air gap between the ice and the substrate")
    fit_gap: bool = Field(False, description="Fit the air gap (0..gap_max_m) instead of fixing it")
    gap_max_m: float = Field(0.03, gt=0, le=0.2)


@app.get("/api/permittivity/substrates")
def permittivity_substrates() -> dict:
    return permittivity.SUBSTRATES


@app.post("/api/permittivity/fit")
def permittivity_fit(req: FitRequest) -> dict:
    sw = state.get(req.sweep_id)
    plate = state.matching_reference("plate", sw, "s11")
    if plate is None:
        raise HTTPException(409, "Set a metal-plate reference first (recorded at the ice-surface height)")
    if state.references["plate"].sweep_id == sw.id:
        raise HTTPException(409, "Pick an ice scan to fit, not the plate reference itself")
    bg = state.matching_reference("background", sw, "s11")
    try:
        res, curves = permittivity.fit_slab(
            sw.freq_hz, sw.s11, plate, bg, req.height_m, req.d_min, req.d_max,
            req.f_min_hz, req.f_max_hz, req.fit_amplitude,
            known_thickness_m=req.known_thickness_m, water_temp_c=req.water_temp_c,
            substrate=req.substrate, sub_eps_r=req.substrate_eps, sub_tan_d=req.substrate_tan_d,
            gap_m=req.gap_m, fit_gap=req.fit_gap, gap_max_m=req.gap_max_m)
    except ValueError as e:
        raise HTTPException(422, str(e))
    f_mid = 0.5 * (res.f_min_hz + res.f_max_hz)
    comp = permittivity.composition_from_eps(res.eps_r, res.tan_d, f_mid, req.water_temp_c)
    warnings = []
    if bg is None:
        warnings.append("No background subtracted: the antenna's own reflection is inside the fit.")
    if res.residual_rel > 0.5:
        warnings.append("Poor fit (residual > 50%): check the height, the band, and that the plate "
                        "was at the ice-surface height.")
    return {"sweep_id": sw.id, "fit": permittivity.as_dict(res),
            "composition": permittivity.as_dict(comp), "curves": curves, "warnings": warnings,
            "background_subtracted": bg is not None}


class CompositionRequest(BaseModel):
    eps_r: float = Field(..., gt=1, le=90)
    tan_d: float | None = Field(None, ge=0, le=1)
    freq_hz: float = Field(1e9, gt=0)
    water_temp_c: float = 0.0


@app.post("/api/permittivity/composition")
def permittivity_composition(req: CompositionRequest) -> dict:
    return permittivity.as_dict(
        permittivity.composition_from_eps(req.eps_r, req.tan_d, req.freq_hz, req.water_temp_c))


class PredictRequest(BaseModel):
    air_fraction: float = Field(0.0, ge=0, le=1)
    water_fraction: float = Field(0.0, ge=0, le=1)
    freq_hz: float = Field(1e9, gt=0)
    water_temp_c: float = 0.0


@app.post("/api/permittivity/predict")
def permittivity_predict(req: PredictRequest) -> dict:
    try:
        out = permittivity.eps_from_composition(req.air_fraction, req.water_fraction,
                                                req.freq_hz, req.water_temp_c)
    except ValueError as e:
        raise HTTPException(422, str(e))
    out["curves"] = permittivity.composition_curves(req.freq_hz, req.water_temp_c)
    return out


# ------------------------------------------------------------------ simulator
class SceneRequest(BaseModel):
    kind: Literal["sky", "plate", "ice"] | None = None
    distance_m: float | None = Field(None, gt=0, le=10)
    ice_thickness_m: float | None = Field(None, gt=0, le=2)
    eps_ice: float | None = Field(None, gt=1, le=10)
    tan_d_ice: float | None = Field(None, ge=0, le=1)
    substrate: Literal["water", "concrete", "air", "metal", "custom"] | None = None
    gap_m: float | None = Field(None, ge=0, le=0.2)
    noise: float | None = Field(None, ge=0, le=0.1)


@app.post("/api/mock/scene")
def mock_scene(req: SceneRequest) -> dict:
    vna = state.require_vna()
    if not isinstance(vna, MockVNA):
        raise HTTPException(409, "Scenes only apply to the simulated VNA")
    vna.set_scene(**req.model_dump())
    return vna.info()
