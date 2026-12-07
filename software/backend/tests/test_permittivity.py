import numpy as np

from app import permittivity as P

SWEEP = {"start_hz": 0.75e9, "stop_hz": 3.0e9, "points": 226, "averages": 4}


def test_dry_crim_equals_kovacs():
    for phi in (0.0, 0.05, 0.2):
        eps = P.eps_from_composition(phi, 0.0)["eps_r"]
        rho = P.RHO_ICE * (1 - phi)
        assert abs(eps - (1 + 0.845 * rho) ** 2) < 0.01


def test_composition_roundtrip_separates_air_and_water():
    fwd = P.eps_from_composition(0.08, 0.02, freq_hz=1.5e9)
    inv = P.composition_from_eps(fwd["eps_r"], fwd["tan_d"], freq_hz=1.5e9)
    assert abs(inv.air_fraction - 0.08) < 1e-3
    assert abs(inv.water_fraction - 0.02) < 1e-3
    assert inv.ice_type.startswith("wet")
    clear = P.composition_from_eps(3.15)
    assert clear.air_fraction < 0.01 and clear.ice_type.startswith("clear")


def test_slab_limits():
    f = np.array([1e9])
    r_thin = P.slab_reflection(f, 3.15, 0.0, 1e-6)
    r_water = (1 - np.sqrt(P.eps_water(f))) / (1 + np.sqrt(P.eps_water(f)))
    assert np.allclose(r_thin, r_water, atol=1e-3)  # no ice -> water surface


def test_fit_recovers_mock_ice(client):
    client.post("/api/connect", json={"port": "mock"})
    for kind, ref in (("sky", "background"), ("plate", "plate")):
        client.post("/api/mock/scene", json={"kind": kind, "distance_m": 0.3})
        client.post("/api/sweep", json=SWEEP)
        client.post(f"/api/references/{ref}", json={})
    client.post("/api/mock/scene", json={"kind": "ice", "distance_m": 0.3, "ice_thickness_m": 0.22,
                                         "eps_ice": 3.0, "tan_d_ice": 0.01})
    sw = client.post("/api/sweep", json=SWEEP).json()
    r = client.post("/api/permittivity/fit", json={"sweep_id": sw["id"], "height_m": 0.3}).json()
    fit = r["fit"]
    assert abs(fit["eps_r"] - 3.0) < 0.1, fit
    assert abs(fit["thickness_m"] - 0.22) < 0.01, fit
    assert fit["residual_rel"] < 0.2
    assert r["composition"]["air_fraction"] > 0.02  # eps 3.0 < 3.15 -> some air
    # known thickness mode
    r2 = client.post("/api/permittivity/fit", json={"sweep_id": sw["id"], "height_m": 0.3,
                                                     "known_thickness_m": 0.22}).json()
    assert abs(r2["fit"]["eps_r"] - 3.0) < 0.1


def test_fit_needs_plate(client):
    client.post("/api/connect", json={"port": "mock"})
    client.post("/api/sweep", json=SWEEP)
    assert client.post("/api/permittivity/fit", json={"height_m": 0.3}).status_code == 409


def test_stack_limits():
    f = np.linspace(0.8e9, 3e9, 50)
    # zero gap is the same as no gap; metal substrate under thin ice -> ~ -1
    a = P.stack_reflection(f, 3.1, 0.01, 0.1, substrate="concrete")
    b = P.stack_reflection(f, 3.1, 0.01, 0.1, substrate="concrete", gap_m=0.0)
    assert np.allclose(a, b)
    assert np.allclose(P.stack_reflection(f, 3.1, 0.0, 1e-7, substrate="metal"), -1, atol=1e-3)
    # an "air" substrate under an air gap is just the slab in free space, whatever the gap
    c = P.stack_reflection(f, 3.1, 0.0, 0.1, substrate="air", gap_m=0.02)
    d = P.stack_reflection(f, 3.1, 0.0, 0.1, substrate="air")
    assert np.allclose(c, d, atol=1e-9)


def test_fit_ice_on_concrete_with_gap(client):
    client.post("/api/connect", json={"port": "mock"})
    for kind, ref in (("sky", "background"), ("plate", "plate")):
        client.post("/api/mock/scene", json={"kind": kind, "distance_m": 0.2})
        client.post("/api/sweep", json=SWEEP)
        client.post(f"/api/references/{ref}", json={})
    client.post("/api/mock/scene", json={"kind": "ice", "distance_m": 0.2, "ice_thickness_m": 0.10,
                                         "eps_ice": 3.1, "tan_d_ice": 0.005,
                                         "substrate": "concrete", "gap_m": 0.01})
    sw = client.post("/api/sweep", json=SWEEP).json()
    r = client.post("/api/permittivity/fit", json={
        "sweep_id": sw["id"], "height_m": 0.2, "substrate": "concrete", "fit_gap": True,
        "d_min": 0.03, "d_max": 0.3}).json()
    fit = r["fit"]
    assert fit["substrate"] == "concrete"
    assert abs(fit["eps_r"] - 3.1) < 0.15, fit
    assert abs(fit["thickness_m"] - 0.10) < 0.01, fit
    assert abs(fit["gap_m"] - 0.01) < 0.006, fit
    assert client.get("/api/permittivity/substrates").json()["concrete"]["eps_r"] == 6.0
