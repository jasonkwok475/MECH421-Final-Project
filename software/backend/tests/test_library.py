SWEEP = {"start_hz": 0.75e9, "stop_hz": 3.0e9, "points": 101, "averages": 1}


def _scan(client, name, folder="", kind="sky", **scene):
    client.post("/api/mock/scene", json={"kind": kind, **scene})
    client.post("/api/sweep", json=SWEEP)
    return client.post("/api/measurements", json={"name": name, "folder": folder}).json()


def test_folders_move_rename_trash(client):
    client.post("/api/connect", json={"port": "mock"})
    a = _scan(client, "sky1")
    assert a["path"] == "sky1.s2p"
    client.post("/api/library/folders", json={"path": "refs/backgrounds"})
    moved = client.post("/api/library/move", json={"path": "sky1.s2p", "dest_folder": "refs/backgrounds",
                                                   "new_name": "sky_lab"}).json()
    assert moved["path"] == "refs/backgrounds/sky_lab.s2p"
    tree = client.get("/api/library").json()
    refs = next(c for c in tree["children"] if c["name"] == "refs")
    bgs = refs["children"][0]
    assert bgs["children"][0]["name"] == "sky_lab"
    # metadata moved with the scan
    assert bgs["children"][0]["meta"]["points"] == 101
    # cannot move a folder into itself, cannot escape the library
    assert client.post("/api/library/move", json={"path": "refs", "dest_folder": "refs/backgrounds"}).status_code == 400
    assert client.post("/api/library/load", json={"path": "../../etc/passwd"}).status_code == 400
    client.post("/api/library/trash", json={"path": "refs/backgrounds/sky_lab.s2p"})
    tree = client.get("/api/library").json()
    assert tree["children"][0]["children"][0]["children"] == []


def test_references_from_library(client):
    client.post("/api/connect", json={"port": "mock"})
    _scan(client, "sky", "refs")
    _scan(client, "plate", "refs", kind="plate", distance_m=0.4)
    _scan(client, "ice", "lake", kind="ice", distance_m=0.4, ice_thickness_m=0.25)
    st = client.post("/api/references/background", json={"path": "refs/sky.s2p"}).json()
    assert st["references"]["background"]["source"] == "refs/sky.s2p"
    client.post("/api/references/plate", json={"path": "refs/plate.s2p"})
    ice = client.post("/api/library/load", json={"path": "lake/ice.s2p"}).json()
    res = client.post("/api/ascan", json={"sweep_id": ice["id"]}).json()
    assert res["background_subtracted"]
    assert res["picks"]["eps_source"] == "plate"
