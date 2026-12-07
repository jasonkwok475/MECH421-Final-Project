"""Ice permittivity: model prediction and inversion.

Two parts:

1. Waveform model fit (a simple 1D "full waveform inversion").
   The antenna looks down at air -> ice (eps, tan d, thickness d) -> [air gap] -> substrate
   (water, concrete, air, metal or a custom eps). With the metal-plate
   reference recorded at the ice-surface height, the antenna and spreading effects cancel:

       S_ice - S_bg  ~=  -Gamma(f) * (S_plate - S_bg) * exp(-j*2*w*dh/c)

   where Gamma(f) is the reflection coefficient of the layered stack (plane-wave model with
   all internal multiples) and dh is a small height mismatch between the plate and the ice.
   Fitting Gamma to the measured spectrum gives eps', tan d and the thickness together.

2. Composition model (mixing rule).
   CRIM: sqrt(eps) = (1-phi-theta)*sqrt(eps_ice) + phi*sqrt(eps_air) + theta*sqrt(eps_water)
   with phi = air (bubble) fraction and theta = liquid water fraction. For dry ice this is the
   same as the Kovacs et al. density relation eps = (1 + 0.845 rho)^2. Using the measured loss
   as well as eps' separates air (lowers eps', no loss) from water (raises eps', adds loss).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
from scipy.optimize import least_squares

from . import processing

C0 = 299_792_458.0
EPS0 = 8.8541878128e-12
EPS_ICE = 3.15          # pure ice, real part, ~independent of frequency in the GHz range
RHO_ICE = 0.917         # g/cm^3


# ------------------------------------------------------------- materials
def eps_water(freq_hz: np.ndarray | float, temp_c: float = 0.0) -> np.ndarray:
    """Complex permittivity of fresh water (single Debye relaxation), eps' - j eps''."""
    eps_s = 87.74 - 0.40008 * temp_c + 9.398e-4 * temp_c**2   # static, Klein & Swift style fit
    eps_inf = 4.9
    tau = 1.79e-11 * np.exp(-0.0256 * temp_c)                 # ~17.9 ps at 0 C
    w = 2 * np.pi * np.asarray(freq_hz, dtype=float)
    return eps_inf + (eps_s - eps_inf) / (1 + 1j * w * tau)


def complex_eps(eps_r: float, tan_d: float) -> complex:
    return eps_r * (1 - 1j * tan_d)


# ----------------------------------------------------------- slab model
# What is under the ice. eps / tan_d are defaults the GUI can override.
SUBSTRATES = {
    "water":    {"eps_r": None, "tan_d": None, "note": "Fresh water (Debye model, frequency dependent)"},
    "concrete": {"eps_r": 6.0,  "tan_d": 0.05, "note": "Dry concrete is about 4.5-6.5; damp concrete 8-12 and lossier"},
    "air":      {"eps_r": 1.0,  "tan_d": 0.0,  "note": "Ice block held up in free space"},
    "metal":    {"eps_r": None, "tan_d": None, "note": "Perfect reflector (r = -1), e.g. a plate under the ice"},
    "custom":   {"eps_r": 4.0,  "tan_d": 0.01, "note": "Your own eps' and tan d"},
}


def substrate_eps(freq_hz: np.ndarray, substrate: str = "water", eps_r: float | None = None,
                  tan_d: float | None = None, water_temp_c: float = 0.0) -> np.ndarray | None:
    """Complex permittivity of the half-space under the ice (None = perfect conductor)."""
    f = np.asarray(freq_hz, dtype=float)
    if substrate == "water":
        return eps_water(f, water_temp_c)
    if substrate == "metal":
        return None
    if substrate not in SUBSTRATES:
        raise ValueError(f"Unknown substrate {substrate!r}")
    d = SUBSTRATES[substrate]
    e = d["eps_r"] if eps_r is None else eps_r
    t = d["tan_d"] if tan_d is None else tan_d
    return np.full(f.shape, complex_eps(e, t), dtype=complex)


def stack_reflection(freq_hz: np.ndarray, eps_r: float, tan_d: float, thickness_m: float,
                     height_m: float | None = None, water_temp_c: float = 0.0,
                     substrate: str = "water", sub_eps_r: float | None = None,
                     sub_tan_d: float | None = None, gap_m: float = 0.0) -> np.ndarray:
    """Reflection coefficient of air | ice | [air gap] | substrate, normal incidence, all multiples.

    Built bottom-up: G = (r + G_below * P) / (1 + r * G_below * P), with P the two-way
    propagation through the layer below the interface.

    If height_m is given, everything below the ice surface gets an extra geometric-spreading
    factor (the plate reference only corrects spreading for the surface distance):
    g = h / (h + d / sqrt(eps) + gap) for a point-like antenna at height h.
    """
    f = np.asarray(freq_hz, dtype=float)
    k0 = 2 * np.pi * f / C0
    n_ice = np.sqrt(complex_eps(eps_r, tan_d))
    es = substrate_eps(f, substrate, sub_eps_r, sub_tan_d, water_temp_c)

    def r(na, nb):
        return (na - nb) / (na + nb)

    # Interface at the top of the substrate.
    n_above = 1.0 if gap_m > 0 else n_ice
    g = -np.ones_like(f, dtype=complex) if es is None else r(n_above, np.sqrt(es))
    if gap_m > 0:  # through the air gap, then the ice | air interface
        p = np.exp(-2j * k0 * gap_m)
        r12 = r(n_ice, 1.0)
        g = (r12 + g * p) / (1 + r12 * g * p)
    p = np.exp(-2j * k0 * n_ice * thickness_m)  # two-way through the ice
    if height_m:
        p = p * height_m / (height_m + thickness_m / np.sqrt(eps_r) + gap_m)
    r01 = r(1.0, n_ice)
    return (r01 + g * p) / (1 + r01 * g * p)


def slab_reflection(freq_hz: np.ndarray, eps_r: float, tan_d: float, thickness_m: float,
                    height_m: float | None = None, water_temp_c: float = 0.0) -> np.ndarray:
    """Air | ice slab | water (kept for the simulator and older callers)."""
    return stack_reflection(freq_hz, eps_r, tan_d, thickness_m, height_m, water_temp_c)


# ------------------------------------------------------------------ fit
@dataclass
class FitResult:
    eps_r: float
    eps_r_std: float
    tan_d: float
    tan_d_std: float
    thickness_m: float
    thickness_m_std: float
    gap_m: float
    gap_m_std: float
    substrate: str
    dh_m: float
    amplitude: float
    residual_rel: float      # |residual| / |data|, 0 = perfect
    n_points: int
    f_min_hz: float
    f_max_hz: float
    converged: bool


def _band(freq, plate_c, f_min, f_max, min_rel_db):
    """Use frequencies inside [f_min, f_max] where the plate echo is strong enough to trust."""
    mag = np.abs(plate_c)
    ok = (freq >= f_min) & (freq <= f_max) & (mag >= mag.max() * 10 ** (min_rel_db / 20))
    return ok


def fit_slab(freq_hz: np.ndarray, s_ice: np.ndarray, s_plate: np.ndarray, s_bg: np.ndarray | None,
             height_m: float, d_min: float = 0.03, d_max: float = 0.8,
             f_min: float = 0.0, f_max: float = np.inf, fit_amplitude: bool = False,
             min_rel_db: float = -20.0, water_temp_c: float = 0.0,
             known_thickness_m: float | None = None, substrate: str = "water",
             sub_eps_r: float | None = None, sub_tan_d: float | None = None,
             gap_m: float = 0.0, fit_gap: bool = False, gap_max_m: float = 0.03,
             ) -> tuple[FitResult, dict]:
    """Fit eps', tan d and thickness of an ice slab (optionally an air gap) over a substrate.

    Returns (result, curves)."""
    f = np.asarray(freq_hz, float)
    bg = s_bg if s_bg is not None else 0.0
    ice_c = np.asarray(s_ice) - bg
    plate_c = np.asarray(s_plate) - bg
    m = _band(f, plate_c, f_min, f_max, min_rel_db)
    if m.sum() < 8:
        raise ValueError("Too few usable frequency points: check the band limits and the plate reference")
    fm, ice_m, plate_m = f[m], ice_c[m], plate_c[m]
    scale = np.sqrt(np.mean(np.abs(ice_m) ** 2)) or 1.0

    fix_d = known_thickness_m is not None

    def unpack(x):
        eps, log_tan, dh = x[0], x[1], x[2]
        i = 3
        d = known_thickness_m if fix_d else x[i]
        i += 0 if fix_d else 1
        gap = x[i] if fit_gap else gap_m
        i += 1 if fit_gap else 0
        amp = x[i] if fit_amplitude else 1.0
        return eps, 10 ** log_tan, d, gap, dh, amp

    def model(x, freq, plate):
        eps, tan_d, d, gap, dh, amp = unpack(x)
        g = stack_reflection(freq, eps, tan_d, d, height_m, water_temp_c,
                             substrate, sub_eps_r, sub_tan_d, gap)
        return -amp * g * plate * np.exp(-2j * 2 * np.pi * freq * dh / C0)

    def resid(x):
        r = (model(x, fm, plate_m) - ice_m) / scale
        return np.concatenate([r.real, r.imag])

    gx = [] if not fit_gap else [0.0]
    lo = [1.2, -4.0, -0.05] + ([] if fix_d else [d_min]) + gx + ([0.3] if fit_amplitude else [])
    hi = [8.0, -0.3, 0.05] + ([] if fix_d else [d_max]) + ([gap_max_m] if fit_gap else []) \
        + ([3.0] if fit_amplitude else [])

    # Multi-start: the thickness/eps trade-off has many local minima (phase wrapping).
    best = None
    d_grid = [None] if fix_d else np.linspace(d_min, d_max, 12)
    for eps0 in (2.4, 3.2, 4.2):
        for d0 in d_grid:
            x0 = [eps0, -2.0, 0.0] + ([] if fix_d else [d0]) \
                + ([min(max(gap_m, 0.002), gap_max_m * 0.9)] if fit_gap else []) \
                + ([1.0] if fit_amplitude else [])
            try:
                r = least_squares(resid, x0, bounds=(lo, hi), x_scale="jac", max_nfev=400)
            except ValueError:
                continue
            if best is None or r.cost < best.cost:
                best = r
    if best is None:
        raise ValueError("Fit failed")

    x = best.x
    eps, tan_d, d, gap, dh, amp = unpack(x)
    dof = max(1, 2 * len(fm) - len(x))
    s2 = 2 * best.cost / dof
    try:
        cov = np.linalg.pinv(best.jac.T @ best.jac) * s2
        std = np.sqrt(np.clip(np.diag(cov), 0, None))
    except np.linalg.LinAlgError:
        std = np.full(len(x), np.nan)
    tan_std = float(np.log(10) * tan_d * std[1])
    d_std = 0.0 if fix_d else float(std[3])
    gap_std = float(std[3 + (0 if fix_d else 1)]) if fit_gap else 0.0
    fitted = model(x, fm, plate_m)
    res = FitResult(
        eps_r=float(eps), eps_r_std=float(std[0]), tan_d=float(tan_d), tan_d_std=tan_std,
        thickness_m=float(d), thickness_m_std=d_std, gap_m=float(gap), gap_m_std=gap_std,
        substrate=substrate, dh_m=float(dh), amplitude=float(amp),
        residual_rel=float(np.linalg.norm(fitted - ice_m) / max(np.linalg.norm(ice_m), 1e-15)),
        n_points=int(len(fm)), f_min_hz=float(fm[0]), f_max_hz=float(fm[-1]),
        converged=bool(best.success),
    )

    # Curves for the GUI: measured vs model, in frequency and time (A-scan) domains.
    full_model = np.zeros_like(ice_c)
    full_model[m] = fitted
    t, tr_meas = processing.time_domain(fm, ice_m)
    _, tr_model = processing.time_domain(fm, fitted)
    keep = t <= 2 * (height_m + 1.5) / C0
    curves = {
        "freq_hz": fm.tolist(),
        "measured_db": processing.to_db(ice_m).tolist(),
        "model_db": processing.to_db(fitted).tolist(),
        "range_m": (t[keep] * C0 / 2).tolist(),
        "measured_ascan_db": processing.to_db(tr_meas[keep]).tolist(),
        "model_ascan_db": processing.to_db(tr_model[keep]).tolist(),
    }
    return res, curves


# ---------------------------------------------------------- composition
@dataclass
class Composition:
    eps_r: float
    tan_d: float | None
    air_fraction: float           # phi
    water_fraction: float | None  # theta (None if only eps' was given)
    density_g_cm3: float          # dry-ice density from eps' (Kovacs), meaningful when water ~ 0
    ice_type: str
    note: str


def classify(phi: float, theta: float | None, eps_r: float) -> tuple[str, str]:
    if theta is not None and theta > 0.005:
        return "wet / water present", "Liquid water raises eps' and adds loss: weak, rotten or slushy ice."
    if eps_r > 3.3 and theta is None:
        return "wet (likely)", "eps' above pure ice usually means liquid water. Give the loss (tan d) to confirm."
    if phi < 0.03:
        return "clear (black) ice", "Few bubbles: the strongest ice type."
    if phi < 0.10:
        return "bubbly ice", "Some trapped air."
    return "white / snow ice", "Porous: guidelines treat white ice as about half the strength of clear ice."


def composition_from_eps(eps_r: float, tan_d: float | None = None, freq_hz: float = 1e9,
                         water_temp_c: float = 0.0, eps_ice: float = EPS_ICE) -> Composition:
    """Invert a measured permittivity into air and (if tan d is given) water fractions (CRIM)."""
    si = np.sqrt(eps_ice)
    sw = np.sqrt(complex(eps_water(freq_hz, water_temp_c)))
    if tan_d is None:
        # eps' only: assume dry ice -> air fraction from the real part (== Kovacs density).
        phi = (np.sqrt(eps_r) - si) / (1 - si)
        theta = None
    else:
        sm = np.sqrt(complex_eps(eps_r, tan_d))
        theta = (sm - si).imag / (sw - si).imag
        phi = ((sm - si).real - theta * (sw - si).real) / (1 - si)
        theta = float(np.clip(theta, 0, 1))
    phi = float(np.clip(phi, 0, 1))
    rho = float(np.clip((np.sqrt(eps_r) - 1) / 0.845, 0, RHO_ICE))
    kind, note = classify(phi, theta, eps_r)
    return Composition(eps_r=eps_r, tan_d=tan_d, air_fraction=phi, water_fraction=theta,
                       density_g_cm3=rho, ice_type=kind, note=note)


def eps_from_composition(air_fraction: float, water_fraction: float, freq_hz: float = 1e9,
                         water_temp_c: float = 0.0, eps_ice: float = EPS_ICE) -> dict:
    """Forward model: predicted eps' and tan d for a given air / water content (CRIM)."""
    phi, theta = air_fraction, water_fraction
    if phi < 0 or theta < 0 or phi + theta > 1:
        raise ValueError("Fractions must be >= 0 and sum to <= 1")
    s = (1 - phi - theta) * np.sqrt(eps_ice) + phi * 1.0 + theta * np.sqrt(complex(eps_water(freq_hz, water_temp_c)))
    e = s**2
    eps_r = float(e.real)
    tan_d = float(-e.imag / e.real)
    kind, note = classify(phi, theta, eps_r)
    return {"eps_r": eps_r, "tan_d": tan_d, "air_fraction": phi, "water_fraction": theta,
            "density_g_cm3": float(RHO_ICE * (1 - phi - theta) + 1.0 * theta),
            "ice_type": kind, "note": note,
            "velocity_m_ns": float(C0 / np.sqrt(eps_r) * 1e-9)}


def composition_curves(freq_hz: float = 1e9, water_temp_c: float = 0.0,
                       water_levels=(0.0, 0.01, 0.02, 0.05)) -> dict:
    """eps' vs air fraction for a few water contents, for the GUI chart."""
    phis = np.linspace(0, 0.4, 41)
    out = {"air_fraction": phis.tolist(), "series": []}
    for th in water_levels:
        ys = [eps_from_composition(p, th, freq_hz, water_temp_c)["eps_r"] if p + th <= 1 else np.nan
              for p in phis]
        out["series"].append({"water_fraction": th, "eps_r": ys})
    return out


def as_dict(x) -> dict:
    return asdict(x)
