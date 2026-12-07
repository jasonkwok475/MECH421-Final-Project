"""The measurement library on disk (config.DATA_DIR).

Layout:
    <folder>/                      any directory without session.json is a folder
    <folder>/<name>.s2p (+ .json)  a single saved scan (Touchstone + metadata)
    <folder>/<session>/            a recording session:
        session.json               settings, notes, start/stop, sweep count
        index.csv                  one row per sweep: index, timestamp, file
        sweeps/00001.s2p ...       every sweep
        references/background.s2p  references active when the session started (optional)
    .trash/                        "deleted" items end up here (never removed automatically)

Paths in the API are POSIX-style and relative to the library root, e.g. "lake/day1/ice_2.s2p".
"""
from __future__ import annotations

import csv
import json
import re
import shutil
from datetime import datetime
from pathlib import Path, PurePosixPath

import numpy as np
from fastapi import HTTPException

from . import config
from .touchstone import read_touchstone, write_s2p
from .vna import Sweep, SweepSettings

SCAN_EXT = (".s2p", ".s1p")
TRASH = ".trash"


# ------------------------------------------------------------------ paths
def root() -> Path:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    return config.DATA_DIR.resolve()


def safe_name(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "_", name.strip()).strip("._")
    if not s:
        raise HTTPException(422, f"Invalid name: {name!r}")
    return s


def resolve(rel: str | None, must_exist: bool = True) -> Path:
    """Library-relative path -> absolute path, refusing anything outside the library."""
    rel = (rel or "").strip().strip("/")
    p = (root() / PurePosixPath(rel)).resolve() if rel else root()
    if p != root() and root() not in p.parents:
        raise HTTPException(400, f"Path outside the library: {rel}")
    if must_exist and not p.exists():
        raise HTTPException(404, f"Not found in library: {rel}")
    return p


def rel(p: Path) -> str:
    return p.resolve().relative_to(root()).as_posix()


def kind_of(p: Path) -> str:
    if p.is_dir():
        return "session" if (p / "session.json").exists() else "folder"
    if p.suffix.lower() in SCAN_EXT:
        return "scan"
    return "other"


# ------------------------------------------------------------------- tree
def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return {}


def node(p: Path) -> dict:
    k = kind_of(p)
    n = {"name": p.stem if k == "scan" else p.name, "path": rel(p), "type": k}
    if k == "scan":
        meta = _read_json(p.with_suffix(".json"))
        n["meta"] = {"timestamp": meta.get("timestamp"), "notes": meta.get("notes", ""),
                     "points": meta.get("points"), "settings": meta.get("settings")}
    elif k == "session":
        meta = _read_json(p / "session.json")
        n["meta"] = {"timestamp": meta.get("started"), "notes": meta.get("notes", ""),
                     "points": (meta.get("settings") or {}).get("points"),
                     "settings": meta.get("settings"), "sweep_count": meta.get("sweep_count", 0),
                     "stopped": meta.get("stopped"), "interval_s": meta.get("interval_s")}
    return n


def tree(p: Path | None = None) -> dict:
    p = p or root()
    n = node(p) if p != root() else {"name": "measurements", "path": "", "type": "folder"}
    if n["type"] == "folder":
        kids = []
        for c in sorted(p.iterdir(), key=lambda c: (c.is_file(), c.name.lower())):
            if c.name.startswith(".") or (c.is_file() and c.suffix.lower() not in SCAN_EXT):
                continue
            kids.append(tree(c) if c.is_dir() and kind_of(c) == "folder" else node(c))
        n["children"] = kids
    return n


# -------------------------------------------------------------- mutations
def make_folder(path: str) -> dict:
    parts = [safe_name(x) for x in PurePosixPath(path.strip("/")).parts]
    if not parts:
        raise HTTPException(422, "Folder name required")
    p = resolve("/".join(parts), must_exist=False)
    if p.exists() and kind_of(p) != "folder":
        raise HTTPException(409, f"{path} exists and is not a folder")
    p.mkdir(parents=True, exist_ok=True)
    return node(p)


def _companions(p: Path) -> list[Path]:
    """A scan is the Touchstone file plus its .json metadata."""
    if kind_of(p) == "scan":
        j = p.with_suffix(".json")
        return [p] + ([j] if j.exists() else [])
    return [p]


def move(path: str, dest_folder: str, new_name: str | None = None) -> dict:
    src = resolve(path)
    if src == root():
        raise HTTPException(400, "Cannot move the library root")
    dest_dir = resolve(dest_folder)
    if kind_of(dest_dir) != "folder":
        raise HTTPException(400, "Destination must be a folder")
    if src.is_dir() and (dest_dir == src or src in dest_dir.parents):
        raise HTTPException(400, "Cannot move a folder into itself")
    stem = safe_name(new_name) if new_name else (src.stem if src.is_file() else src.name)
    moved = []
    for f in _companions(src):
        target = dest_dir / (stem + f.suffix if src.is_file() else stem)
        if target.exists() and target.resolve() != f.resolve():
            raise HTTPException(409, f"{rel(target)} already exists")
        moved.append((f, target))
    for f, target in moved:
        shutil.move(str(f), str(target))
    return node(moved[0][1])


def trash(path: str) -> dict:
    src = resolve(path)
    if src == root():
        raise HTTPException(400, "Cannot trash the library root")
    t = root() / TRASH
    t.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    for f in _companions(src):
        shutil.move(str(f), str(t / f"{stamp}_{f.name}"))
    return {"trashed": path, "trash_dir": str(t)}


# ----------------------------------------------------------------- scans
def save_scan(sw: Sweep, folder: str, name: str, notes: str = "") -> dict:
    d = make_folder(folder)["path"] if folder.strip("/") else ""
    p = resolve(d, must_exist=False) / f"{safe_name(name)}.s2p"
    if p.exists():
        raise HTTPException(409, f"{rel(p)} already exists - pick another name")
    write_s2p(p, sw.freq_hz, sw.s11, sw.s21,
              comments=[f"MECH421 ice radar | {sw.timestamp} | source={sw.source}", f"notes: {notes}"])
    meta = {"id": sw.id, "timestamp": sw.timestamp, "source": sw.source, "label": sw.label,
            "settings": sw.settings.__dict__, "points": int(len(sw.freq_hz)),
            "name": p.stem, "notes": notes}
    p.with_suffix(".json").write_text(json.dumps(meta, indent=2))
    return node(p)


def _sweep_from_file(p: Path, label: str, timestamp: str | None = None) -> Sweep:
    f, s11, s21 = read_touchstone(p)
    sw = Sweep(freq_hz=f, s11=s11, s21=s21, source="file", label=label,
               settings=SweepSettings(float(f[0]), float(f[-1]), len(f)))
    if timestamp:
        sw.timestamp = timestamp
    return sw


def load_scan(path: str) -> Sweep:
    p = resolve(path)
    if kind_of(p) != "scan":
        raise HTTPException(400, f"{path} is not a saved scan")
    meta = _read_json(p.with_suffix(".json"))
    return _sweep_from_file(p, rel(p), meta.get("timestamp"))


# --------------------------------------------------------------- sessions
def session_dir(path: str) -> Path:
    p = resolve(path)
    if kind_of(p) != "session":
        raise HTTPException(400, f"{path} is not a recording session")
    return p


def session_index(p: Path) -> list[dict]:
    """Rows of index.csv whose sweep file exists. If index.csv is missing (e.g. the app was
    killed, or only the sweeps were copied), the sweep files themselves are listed."""
    idx = p / "index.csv"
    if idx.exists():
        with idx.open(newline="") as fh:
            rows = [{"index": int(r["index"]), "timestamp": r["timestamp"], "file": r["file"],
                     "elapsed_s": float(r.get("elapsed_s") or 0)} for r in csv.DictReader(fh)]
        return [r for r in rows if (p / r["file"]).exists()]
    files = sorted((p / "sweeps").glob("*.s2p")) if (p / "sweeps").is_dir() else []
    if not files:
        return []
    t0 = files[0].stat().st_mtime
    rows = []
    for i, f in enumerate(files, 1):
        m = re.match(r"(\d+)", f.stem)
        st = f.stat().st_mtime
        rows.append({"index": int(m.group(1)) if m else i, "file": f"sweeps/{f.name}",
                     "timestamp": datetime.fromtimestamp(st).astimezone().isoformat(timespec="seconds"),
                     "elapsed_s": round(st - t0, 3)})
    return rows


def session_info(path: str) -> dict:
    p = session_dir(path)
    refs = sorted(f.stem for f in (p / "references").glob("*.s2p")) if (p / "references").exists() else []
    return {**node(p), "session": _read_json(p / "session.json"), "sweeps": session_index(p),
            "references": refs}


def load_session_sweep(path: str, index: int) -> Sweep:
    p = session_dir(path)
    rows = {r["index"]: r for r in session_index(p)}
    if index not in rows:
        raise HTTPException(404, f"Session {path} has no sweep #{index}")
    r = rows[index]
    return _sweep_from_file(p / r["file"], f"{rel(p)}#{index}", r["timestamp"])


def load_session_reference(path: str, kind: str) -> Sweep | None:
    f = session_dir(path) / "references" / f"{kind}.s2p"
    return _sweep_from_file(f, f"{path}/references/{kind}") if f.exists() else None


def load_session_average(path: str, first: int | None = None, last: int | None = None) -> Sweep:
    """Complex mean of a session's sweeps (optionally only sweeps first..last).

    Averaging N sweeps lowers random noise by about 10*log10(N) dB, which makes a much
    cleaner background or plate reference than a single sweep.
    """
    p = session_dir(path)
    rows = [r for r in session_index(p)
            if (first is None or r["index"] >= first) and (last is None or r["index"] <= last)]
    if not rows:
        raise HTTPException(404, "No sweeps in that range")
    f0, s11, s21 = None, 0, 0
    for r in rows:
        f, a, b = read_touchstone(p / r["file"])
        if f0 is None:
            f0 = f
        elif len(f) != len(f0) or not np.allclose(f, f0, rtol=1e-6):
            raise HTTPException(409, f"Sweep #{r['index']} has different frequencies")
        s11 = s11 + a
        s21 = s21 + b
    n = len(rows)
    rng = "" if first is None and last is None else f" #{rows[0]['index']}-{rows[-1]['index']}"
    sw = Sweep(freq_hz=f0, s11=s11 / n, s21=s21 / n, source="file",
               label=f"{rel(p)} (average of {n}{rng})",
               settings=SweepSettings(float(f0[0]), float(f0[-1]), len(f0), n))
    sw.timestamp = rows[0]["timestamp"]
    return sw


def load_item(path: str, index: int | None = None, average: bool = False) -> Sweep:
    """A saved scan, or a session's sweep `index` (default: the first one) or its average."""
    p = resolve(path)
    k = kind_of(p)
    if k == "scan":
        return load_scan(path)
    if k == "session":
        rows = session_index(p)
        if not rows:
            raise HTTPException(404, "This session has no sweeps")
        if average:
            return load_session_average(path)
        return load_session_sweep(path, rows[0]["index"] if index is None else index)
    raise HTTPException(400, f"{path} is a {k}, not a scan or session")
