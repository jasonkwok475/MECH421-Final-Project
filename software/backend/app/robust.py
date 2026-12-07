"""Bias-resistant ice-thickness analysis.

Every choice comes from rules fixed in `analysis_config.json` *before* looking at
the data, and the uncertainty reflects how much the answer depends on those choices:

1. Band: picked from a background *session* by data-quality rules (|S11| must stay below
   1 in every sweep, sweep-to-sweep noise below a limit, antenna matched at the low end).
2. Control: the same processing applied to background-only data (one half of the
   background session minus the other, and optionally a second background taken
   before/after). An echo only counts if it beats the control by a margin.
3. Gates: the surface is searched only near offset + antenna height (geometry, measured
   independently with a metal plate). The bottom only gets physical limits
   (d_min..d_max of ice), never a window around the expected answer.
4. Grid: the whole analysis is repeated over several band edges and windows; the
   result is the median, the 5-95 % range and the fraction of combinations where both
   echoes were found. Below `resolve_fraction` the verdict is "not resolved".
5. Echo-model fit (with a wide-band plate reference): the target is fitted as one or
   two delayed copies of the plate's own response. The antenna's ringing is then part
   of the template, so it can't masquerade as a second echo; BIC says whether two echoes
   are really needed.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
from scipy.signal import find_peaks

from . import config
from .processing import C0, time_domain, to_db

# ----------------------------------------------------------------------------- config
CONFIG_FILE = Path(__file__).resolve().parents[1] / "analysis_config.json"


@dataclass
class AnalysisConfig:
    # geometry (from the plate-at-known-heights calibration)
    antenna_height_m: float | None = 0.20   # antenna tip to the target surface; None = unknown
    range_offset_m: float = 0.65            # screen distance of a reflector at height 0
    surface_tol_m: float = 0.05             # search the surface within +-tol of offset + height
    # ice (physical limits only)
    eps_r: float = 3.15
    eps_min: float = 2.9
    eps_max: float = 3.4
    d_min_m: float = 0.03
    d_max_m: float = 0.50
    # band rules
    s11_max: float = 1.0                    # any sweep above this at a frequency = invalid there
    noise_max_db: float = -25.0             # sweep-to-sweep noise limit (background session)
    match_db: float = -6.0                  # lower edge: antenna |S11| to the sky below this
    bad_run: int = 3                        # this many invalid points in a row ends the band
    # grid
    f_lo_steps_hz: list[float] = field(default_factory=lambda: [0.0, 0.1e9, 0.2e9])
    f_hi_steps_hz: list[float] = field(default_factory=lambda: [0.0, 0.1e9, 0.2e9, 0.3e9, 0.4e9])
    windows: list[str] = field(default_factory=lambda: ["hann", "kaiser6", "blackman"])
    # detection
    control_margin_db: float = 10.0
    prominence_db: float = 1.0
    resolve_fraction: float = 0.8
    # tracking
    block_sweeps: int = 10
    max_jump_m: float = 0.02                # bigger block-to-block jump of an echo = "moved"

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()[:10]


def load_config() -> AnalysisConfig:
    cfg = AnalysisConfig()
    if CONFIG_FILE.exists():
        data = json.loads(CONFIG_FILE.read_text())
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
    return cfg


def save_config(cfg: AnalysisConfig) -> None:
    CONFIG_FILE.write_text(json.dumps(asdict(cfg), indent=2) + "\n")


def window_spec(name: str):
    return ("kaiser", 6.0) if name == "kaiser6" else name


# ----------------------------------------------------------------------------- band
@dataclass
class Band:
    f_lo_hz: float
    f_hi_hz: float
    bad_points_hz: list[float]   # isolated invalid points inside the band (interpolated over)
    reasons: list[str]


def auto_band(f: np.ndarray, bg: np.ndarray, cfg: AnalysisConfig) -> Band:
    """bg: (n_sweeps, n_freq) complex background sweeps (n_sweeps may be 1)."""
    bg = np.atleast_2d(bg)
    mag_max = np.abs(bg).max(0)
    invalid = mag_max >= cfg.s11_max
    reasons = []
    if len(bg) >= 3:
        noise_db = to_db(np.sqrt((np.abs(bg - bg.mean(0)) ** 2).mean(0)))
        invalid |= noise_db > cfg.noise_max_db
        reasons.append(f"noise above {cfg.noise_max_db:g} dB or |S11| >= {cfg.s11_max:g} counts as invalid")
    else:
        reasons.append("single background sweep: only the |S11| < 1 rule could be applied")
    match = to_db(np.abs(bg.mean(0))) <= cfg.match_db
    lo_idx = int(np.argmax(match)) if match.any() else 0
    if not match.any():
        reasons.append(f"antenna never matched below {cfg.match_db:g} dB; band starts at the sweep start")
    hi_idx = len(f) - 1
    run = 0
    for i in range(lo_idx, len(f)):
        run = run + 1 if invalid[i] else 0
        if run >= cfg.bad_run:
            hi_idx = i - run
            break
    bad = [float(f[i]) for i in range(lo_idx, hi_idx + 1) if invalid[i]]
    if hi_idx < len(f) - 1:
        reasons.append(f"band ends at {f[hi_idx] / 1e6:.0f} MHz: {cfg.bad_run}+ invalid points in a row above it")
    return Band(float(f[lo_idx]), float(f[hi_idx]), bad, reasons)


def _patch(f, x, bad_hz):
    """Interpolate over isolated invalid frequency points."""
    if not bad_hz:
        return x
    x = x.copy()
    bad = np.isin(f, bad_hz)
    good = ~bad
    x[bad] = np.interp(f[bad], f[good], x[good].real) + 1j * np.interp(f[bad], f[good], x[good].imag)
    return x


# ----------------------------------------------------------------------------- picks
def _ascan(f, x, f_lo, f_hi, window):
    s = (f >= f_lo) & (f <= f_hi)
    t, tr = time_domain(f[s], x[s], None, window_spec(window))
    return t * C0 / 2, tr


def _peaks(r, d, lo, hi, prominence):
    sel = np.where((r >= lo) & (r <= hi))[0]
    if len(sel) < 3:
        return []
    idx, _ = find_peaks(d[sel], prominence=prominence)
    return list(sel[idx])


def _refine(r, d, i):
    if 0 < i < len(d) - 1:
        a, b, c = d[i - 1], d[i], d[i + 1]
        den = a - 2 * b + c
        p = 0.5 * (a - c) / den if den else 0.0
        return float(r[i] + p * (r[1] - r[0])), float(b - 0.25 * (a - c) * p)
    return float(r[i]), float(d[i])


def surface_gate(cfg: AnalysisConfig, search=(0.3, 3.0)):
    if cfg.antenna_height_m is None:
        return search
    c = cfg.range_offset_m + cfg.antenna_height_m
    return (c - cfg.surface_tol_m, c + cfg.surface_tol_m)


def bottom_gate(cfg: AnalysisConfig, top_m: float):
    return (top_m + np.sqrt(cfg.eps_min) * cfg.d_min_m, top_m + np.sqrt(cfg.eps_max) * cfg.d_max_m)


def pick_gated(r, d, ctrl_d, cfg: AnalysisConfig):
    """Surface in its gate, then bottom within physical limits; both must beat the control."""
    def ok(i):
        return ctrl_d is None or d[i] >= ctrl_d[i] + cfg.control_margin_db
    lo, hi = surface_gate(cfg)
    cand = [i for i in _peaks(r, d, lo, hi, cfg.prominence_db) if ok(i)]
    if not cand:
        return None, None
    top = _refine(r, d, max(cand, key=lambda i: d[i]))
    blo, bhi = bottom_gate(cfg, top[0])
    cand = [i for i in _peaks(r, d, blo, bhi, cfg.prominence_db) if ok(i)]
    bot = _refine(r, d, max(cand, key=lambda i: d[i])) if cand else None
    return top, bot


# ----------------------------------------------------------------------------- echo-model fit
def echo_fit(f, y, p, cfg: AnalysisConfig, step_m: float = 0.002):
    """Fit y(f) ~ sum_k a_k * p(f) * exp(-j 4 pi f dk / c), k = 1 (one echo) or 2.

    p is the plate response (plate - background) recorded at the ice-top height, so d1 ~ 0
    and |a1| ~ |reflection coefficient of the surface|. Amplitudes are solved linearly for
    each delay pair (variable projection), delays on a grid.
    """
    k = 4j * np.pi * f / C0
    n = 2 * len(f)
    yy = np.concatenate([y.real, y.imag])
    tol = cfg.surface_tol_m
    d1s = np.arange(-tol, tol + 1e-12, step_m)

    def solve(cols):
        A = np.stack(cols, 1)
        a, *_ = np.linalg.lstsq(A, y, rcond=None)
        res = y - A @ a
        return a, float(np.vdot(res, res).real)

    best1 = min(((d1, *solve([p * np.exp(-k * d1)])) for d1 in d1s), key=lambda z: z[2])
    gaps = np.arange(np.sqrt(cfg.eps_min) * cfg.d_min_m, np.sqrt(cfg.eps_max) * cfg.d_max_m, step_m)
    yy_norm = float(np.vdot(y, y).real)
    best2 = None
    for d1 in d1s:
        c1 = p * np.exp(-k * d1)                                    # (F,)
        C2 = p[None, :] * np.exp(-k[None, :] * (d1 + gaps[:, None]))  # (G, F)
        g11 = np.vdot(c1, c1).real
        g12 = C2 @ c1.conj()                                        # c1^H c2
        g22 = (np.abs(C2) ** 2).sum(1)
        b1 = np.vdot(c1, y)
        b2 = C2.conj() @ y
        det = g11 * g22 - np.abs(g12) ** 2
        det = np.where(np.abs(det) < 1e-30, 1e-30, det)
        a1 = (g22 * b1 - g12 * b2) / det
        a2 = (g11 * b2 - g12.conj() * b1) / det
        rss = yy_norm - (b1.conj() * a1 + b2.conj() * a2).real
        i = int(np.argmin(rss))
        if best2 is None or rss[i] < best2[3]:
            best2 = (d1, gaps[i], (a1[i], a2[i]), float(rss[i]))
    rss1, rss2 = best1[2], best2[3]
    tot = yy_norm or 1.0
    floor = 1e-6 * tot  # numerical floor: an exact fit is not "infinitely better"
    dbic = n * np.log(max(rss1, floor) / max(rss2, floor)) - 3 * np.log(n)  # 2 echoes have 3 more params
    a1, a2 = best2[2]
    gap = float(best2[1])
    return {
        "one_echo": {"shift_m": float(best1[0]), "amp": float(abs(best1[1][0])), "misfit": rss1 / tot},
        "two_echo": {"shift_m": float(best2[0]), "gap_m": gap, "amp_top": float(abs(a1)), "amp_bottom": float(abs(a2)),
                     "bottom_over_top_db": float(20 * np.log10(abs(a2) / max(abs(a1), 1e-12))), "misfit": rss2 / tot,
                     "thickness_m": gap / np.sqrt(cfg.eps_r),
                     "thickness_range_m": [gap / np.sqrt(cfg.eps_max), gap / np.sqrt(cfg.eps_min)],
                     "eps_from_top_amp": float(((1 + min(abs(a1), 0.95)) / (1 - min(abs(a1), 0.95))) ** 2)},
        "delta_bic": float(dbic),
        # Both: statistically better (BIC) AND explains >= 5 % more of the signal energy.
        "two_echoes_preferred": bool(dbic > 10 and (rss1 - rss2) / tot >= 0.05),
    }


# ----------------------------------------------------------------------------- main analysis
def analyse(f, target, bg_sweeps, cfg: AnalysisConfig, bg2=None, plate=None, max_range_m: float = 2.0) -> dict:
    """target: (n_freq,) complex (already averaged); bg_sweeps: (n, n_freq); bg2: optional
    second background (n_freq,) taken before/after; plate: optional (n_freq,) plate sweep."""
    bg_sweeps = np.atleast_2d(bg_sweeps)
    bg = bg_sweeps.mean(0)
    band = auto_band(f, bg_sweeps, cfg)
    x = _patch(f, target - bg, band.bad_points_hz)
    controls = []
    if len(bg_sweeps) >= 4:
        h = len(bg_sweeps) // 2
        controls.append(("background halves", _patch(f, bg_sweeps[:h].mean(0) - bg_sweeps[h:].mean(0), band.bad_points_hz)))
    if bg2 is not None:
        controls.append(("background before vs after", _patch(f, bg2 - bg, band.bad_points_hz)))
    warnings = []
    if not controls:
        warnings.append("No control: record the background as a session (4+ sweeps) or give a second background.")

    combos = []
    for dlo in cfg.f_lo_steps_hz:
        for dhi in cfg.f_hi_steps_hz:
            f_lo, f_hi = band.f_lo_hz + dlo, band.f_hi_hz - dhi
            if f_hi - f_lo < 0.4e9:
                continue
            for w in cfg.windows:
                r, tr = _ascan(f, x, f_lo, f_hi, w)
                d = to_db(tr)
                cd = None
                for _, c in controls:
                    _, ct = _ascan(f, c, f_lo, f_hi, w)
                    cd = to_db(ct) if cd is None else np.maximum(cd, to_db(ct))
                top, bot = pick_gated(r, d, cd, cfg)
                combos.append({"f_lo_hz": f_lo, "f_hi_hz": f_hi, "window": w,
                               "top_m": top[0] if top else None, "top_db": top[1] if top else None,
                               "bottom_m": bot[0] if bot else None, "bottom_db": bot[1] if bot else None,
                               "gap_m": (bot[0] - top[0]) if top and bot else None})
    gaps = np.array([c["gap_m"] for c in combos if c["gap_m"] is not None])
    frac = len(gaps) / len(combos) if combos else 0.0
    tops = np.array([c["top_m"] for c in combos if c["top_m"] is not None])
    summary = {"combinations": len(combos), "resolved": int(len(gaps)), "fraction_resolved": frac,
               "surface_found": int(len(tops)),
               "surface_median_m": float(np.median(tops)) if len(tops) else None,
               "verdict": "resolved" if combos and frac >= cfg.resolve_fraction else "not resolved"}
    if len(gaps):
        summary.update({
            "gap_median_m": float(np.median(gaps)),
            "gap_p05_m": float(np.percentile(gaps, 5)), "gap_p95_m": float(np.percentile(gaps, 95)),
            "thickness_median_m": float(np.median(gaps) / np.sqrt(cfg.eps_r)),
            # 5-95 % over every combination AND the eps range
            "thickness_p05_m": float(np.percentile(gaps, 5) / np.sqrt(cfg.eps_max)),
            "thickness_p95_m": float(np.percentile(gaps, 95) / np.sqrt(cfg.eps_min)),
        })
    if summary["verdict"] == "not resolved":
        warnings.append(f"Both echoes found in only {frac:.0%} of {len(combos)} band/window combinations "
                        f"(need {cfg.resolve_fraction:.0%}): no thickness is reported as a measurement.")

    # one representative trace for plotting: full auto band, first window
    r, tr = _ascan(f, x, band.f_lo_hz, band.f_hi_hz, cfg.windows[0])
    keep = r <= max_range_m
    step = max(1, int(keep.sum() // 600))
    plot = {"range_m": r[keep][::step].tolist(), "target_db": to_db(tr[keep][::step]).round(2).tolist(),
            "control_db": None, "window": cfg.windows[0]}
    if controls:
        cd = None
        for _, c in controls:
            _, ct = _ascan(f, c, band.f_lo_hz, band.f_hi_hz, cfg.windows[0])
            cd = to_db(ct) if cd is None else np.maximum(cd, to_db(ct))
        plot["control_db"] = cd[keep][::step].round(2).tolist()

    fit = None
    if plate is not None:
        s = (f >= band.f_lo_hz) & (f <= band.f_hi_hz)
        p = _patch(f, plate - bg, band.bad_points_hz)
        fit = echo_fit(f[s], x[s], p[s], cfg)
        if not fit["two_echoes_preferred"]:
            warnings.append("Echo-model fit: two echoes don't explain the data clearly better than one.")
    else:
        warnings.append("No plate reference: the echo-model fit (the check against antenna ringing) was skipped.")

    gs = surface_gate(cfg)
    return {"config": asdict(cfg), "config_digest": cfg.digest(), "band": asdict(band),
            "controls": [n for n, _ in controls], "gates": {"surface_m": list(gs)},
            "summary": summary, "combos": combos, "plot": plot, "echo_fit": fit, "warnings": warnings}


# ----------------------------------------------------------------------------- range calibration
def calibrate_range(points: list[tuple[float, float]]) -> dict:
    """points: (known height m, measured screen distance m). Fits r = offset + slope * h."""
    h = np.array([p[0] for p in points])
    r = np.array([p[1] for p in points])
    if len(points) == 1:
        return {"offset_m": float(r[0] - h[0]), "slope": 1.0, "residuals_m": [0.0],
                "note": "One height only: slope assumed to be 1. Use 2-3 heights to check it."}
    slope, offset = np.polyfit(h, r, 1)
    res = r - (offset + slope * h)
    note = "" if abs(slope - 1) < 0.1 else "Slope far from 1: check the heights and that the same reflector was picked."
    return {"offset_m": float(offset), "slope": float(slope), "residuals_m": res.tolist(), "note": note}


def results_dir() -> Path:
    d = config.DATA_DIR.parent / "analysis"
    d.mkdir(parents=True, exist_ok=True)
    return d
