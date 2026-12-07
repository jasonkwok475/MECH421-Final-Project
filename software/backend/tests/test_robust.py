"""Bias-resistant thickness analysis on the simulator."""
import numpy as np

from tests.test_sessions import _wait_done

WIDE = {"start_hz": 500e6, "stop_hz": 3e9, "points": 201, "averages": 1}


def _rec(client, name, scene, n=6):
    client.post("/api/mock/scene", json={"noise": 0.002, **scene})
    r = client.post("/api/sessions/start", json={"name": name, "folder": "t", "sweep": WIDE, "max_sweeps": n})
    assert r.status_code == 200, r.text
    _wait_done(client)
    return f"t/{name}"


def test_config_roundtrip(client):
    c = client.get("/api/analysis/config").json()
    assert c["config"]["eps_r"] == 3.15 and not c["saved"]
    c2 = client.put("/api/analysis/config", json={"antenna_height_m": 0.25}).json()
    assert c2["config"]["antenna_height_m"] == 0.25 and c2["digest"] != c["digest"] and c2["saved"]
    assert client.put("/api/analysis/config", json={"nonsense": 1}).status_code == 422


def test_calibrate_and_robust_thickness(client):
    client.post("/api/connect", json={"port": "mock"})
    sky = _rec(client, "sky", {"kind": "sky"})
    p20 = _rec(client, "plate20", {"kind": "plate", "distance_m": 0.20})
    p30 = _rec(client, "plate30", {"kind": "plate", "distance_m": 0.30})
    ice = _rec(client, "ice", {"kind": "ice", "distance_m": 0.20, "ice_thickness_m": 0.12, "eps_ice": 3.15})
    sky2 = _rec(client, "sky2", {"kind": "sky"})
    p20b = _rec(client, "plate20b", {"kind": "plate", "distance_m": 0.20})

    cal = client.post("/api/analysis/calibrate_range", json={
        "background_path": sky, "apply": True, "r_min_m": 0.05,
        "points": [{"path": p20, "height_m": 0.20}, {"path": p30, "height_m": 0.30}]}).json()
    assert abs(cal["fit"]["slope"] - 1) < 0.05, cal
    client.put("/api/analysis/config", json={"antenna_height_m": 0.20})

    r = client.post("/api/analysis/thickness", json={
        "target_path": ice, "background_path": sky, "background2_path": sky2, "plate_path": p20, "save": True}).json()
    s = r["summary"]
    assert s["verdict"] == "resolved", r["warnings"]
    assert abs(s["thickness_median_m"] - 0.12) < 0.015, s
    assert s["thickness_p05_m"] < 0.12 < s["thickness_p95_m"]
    fit = r["echo_fit"]
    assert fit["two_echoes_preferred"], fit
    assert abs(fit["two_echo"]["thickness_m"] - 0.12) < 0.01, fit
    assert abs(fit["two_echo"]["eps_from_top_amp"] - 3.15) < 0.6, fit
    assert "saved_to" in r and len(r["config_digest"]) == 10

    # Control: a background against another background must NOT report a thickness.
    c = client.post("/api/analysis/thickness", json={"target_path": sky2, "background_path": sky}).json()
    assert c["summary"]["verdict"] == "not resolved", c["summary"]

    # A plate is one reflector: the echo-model fit must not prefer two echoes.
    one = client.post("/api/analysis/thickness", json={
        "target_path": p20b, "background_path": sky, "plate_path": p20}).json()
    assert not one["echo_fit"]["two_echoes_preferred"], one["echo_fit"]


def test_auto_band_rules():
    from app import robust
    f = np.linspace(0.5e9, 2.7e9, 101)
    rng = np.random.default_rng(0)
    base = 0.3 * np.exp(-2j * np.pi * f * 4e-9)
    X = base + 0.001 * (rng.standard_normal((10, 101)) + 1j * rng.standard_normal((10, 101)))
    X[:, f > 2.39e9] *= 5          # |S11| > 1 above 2.39 GHz
    X[3, 60] = 1.5                 # one isolated bad point
    b = robust.auto_band(f, X, robust.AnalysisConfig())
    assert 2.3e9 < b.f_hi_hz < 2.4e9 and len(b.bad_points_hz) == 1
