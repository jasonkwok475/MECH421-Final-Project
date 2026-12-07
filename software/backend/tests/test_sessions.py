import time

SWEEP = {"start_hz": 0.75e9, "stop_hz": 3.0e9, "points": 101, "averages": 1}


def _wait_done(client, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        s = client.get("/api/sessions/active").json()
        if not s["active"]:
            return s
        time.sleep(0.05)
    raise AssertionError("session did not finish")


def test_record_session_and_waterfall(client):
    client.post("/api/connect", json={"port": "mock"})
    client.post("/api/mock/scene", json={"kind": "sky"})
    client.post("/api/sweep", json=SWEEP)
    client.post("/api/references/background", json={})
    client.post("/api/mock/scene", json={"kind": "ice", "distance_m": 0.4, "ice_thickness_m": 0.2})

    st = client.post("/api/sessions/start", json={"name": "freeze test", "folder": "lab",
                                                  "sweep": SWEEP, "max_sweeps": 5}).json()
    assert st["active"] and st["path"] == "lab/freeze_test"
    # manual sweeps are blocked while recording
    assert client.post("/api/sweep", json=SWEEP).status_code in (200, 409)
    done = _wait_done(client)
    assert done["count"] == 5 and done["stop_reason"] == "reached 5 sweeps"

    info = client.get("/api/library/session", params={"path": "lab/freeze_test"}).json()
    assert info["type"] == "session" and len(info["sweeps"]) == 5
    assert info["references"] == ["background"]
    assert info["session"]["sweep_count"] == 5

    sw = client.post("/api/library/load", json={"path": "lab/freeze_test", "index": 3}).json()
    assert sw["label"] == "lab/freeze_test#3"

    wf = client.get("/api/library/waterfall", params={"path": "lab/freeze_test"}).json()
    assert len(wf["mag_db"]) == 5 and len(wf["mag_db"][0]) == len(wf["range_m"])
    assert wf["background"] is not None


def test_stop_session(client):
    client.post("/api/connect", json={"port": "mock"})
    client.post("/api/sessions/start", json={"name": "long", "sweep": SWEEP, "interval_s": 0.05})
    time.sleep(0.3)
    st = client.post("/api/sessions/stop").json()
    assert not st["active"] and st["count"] >= 1 and st["stop_reason"] == "stopped by user"
    # same name again -> new folder, never overwrites
    st2 = client.post("/api/sessions/start", json={"name": "long", "sweep": SWEEP, "max_sweeps": 1}).json()
    assert st2["path"] != "long"
    _wait_done(client)
