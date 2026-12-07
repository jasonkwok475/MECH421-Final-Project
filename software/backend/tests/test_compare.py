import numpy as np

from tests.test_sessions import SWEEP, _wait_done


def _record(client, name, scene, n=4):
    client.post("/api/mock/scene", json=scene)
    client.post("/api/sessions/start", json={"name": name, "folder": "day", "sweep": SWEEP,
                                             "max_sweeps": n})
    _wait_done(client)
    return f"day/{name}"


def test_session_average_and_compare(client):
    client.post("/api/connect", json={"port": "mock"})
    sky = _record(client, "sky", {"kind": "sky", "noise": 0.01})
    ice = _record(client, "ice", {"kind": "ice", "distance_m": 0.3, "ice_thickness_m": 0.15,
                                  "noise": 0.01})

    avg = client.post("/api/library/load", json={"path": sky, "average": True}).json()
    one = client.post("/api/library/load", json={"path": sky, "index": 1}).json()
    assert "average of 4" in avg["label"]
    assert avg["points"] == one["points"]
    # the average of a noisy session is closer to the true (noise-free) response
    a, o = np.array(avg["s11"]["re"]), np.array(one["s11"]["re"])
    assert np.std(np.diff(a)) < np.std(np.diff(o))

    st = client.post("/api/references/background", json={"path": sky, "average": True}).json()
    assert "average of 4" in st["references"]["background"]["source"]

    cmp = client.post("/api/compare", json={
        "items": [{"path": ice}, {"path": sky, "index": 2}],
        "background": "item", "background_path": sky, "max_range_m": 1.5}).json()
    a, b = cmp["items"]
    assert a["kind"] == "session" and a["n_averaged"] == 4 and a["waterfall"] is not None
    assert len(a["waterfall"]["mag_db"]) == 4
    assert b["waterfall"] is None and b["n_averaged"] == 1
    # the ice session has a surface echo near 0.3 m; sky minus its own average has none
    near = [p for p in a["peaks"] if abs(p["range_m"] - 0.3) < 0.05]
    assert near, a["peaks"]
    assert max(a["mag_db"]) > max(b["mag_db"]) + 10
    assert cmp["max_db"] >= max(a["mag_db"]) - 1e-6 or np.isclose(cmp["max_db"], max(a["mag_db"]))


def test_thickness_over_time(client):
    client.post("/api/connect", json={"port": "mock"})
    wide = {"start_hz": 500e6, "stop_hz": 3e9, "points": 201, "averages": 1}
    for name, scene in (("sky", {"kind": "sky", "noise": 0.002}),
                        ("ice", {"kind": "ice", "distance_m": 0.3, "ice_thickness_m": 0.12,
                                 "eps_ice": 3.15, "noise": 0.002})):
        client.post("/api/mock/scene", json=scene)
        client.post("/api/sessions/start", json={"name": name, "folder": "melt", "sweep": wide,
                                                 "max_sweeps": 6})
        _wait_done(client)
    r = client.post("/api/library/thickness", json={
        "path": "melt/ice", "background": "item", "background_path": "melt/sky",
        "f_max_hz": 3e9, "block_sweeps": 3, "r_min_m": 0.1, "r_max_m": 1.5}).json()
    assert r["summary"]["points"] == 2 and r["summary"]["with_two_echoes"] == 2, r
    assert abs(r["summary"]["median_m"] - 0.12) < 0.012, r["summary"]
    assert r["top_m"][0] < r["bottom_m"][0]
    # a background with other frequencies is refused, not silently used
    bad = client.post("/api/library/thickness", json={
        "path": "melt/ice", "background": "item", "background_path": "day/none"})
    assert bad.status_code in (404, 409, 422)
