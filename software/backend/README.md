# Backend (FastAPI)

Talks to the NanoVNA over USB serial, runs the radar processing and saves measurements.

```powershell
uv sync                                          # creates .venv from pyproject.toml / uv.lock
uv run uvicorn app.main:app --reload --port 8000 # API docs: http://127.0.0.1:8000/docs
uv run pytest
uv add <package>                                 # add a dependency (updates pyproject + lock)
```

## Layout

| File | Role |
|---|---|
| `app/vna/nanovna.py` | Serial driver: shell commands, `scan <start> <stop> <pts> 7` (falls back to `sweep` + `data 0/1` on old firmware), splits long sweeps into ≤101-point segments |
| `app/vna/mock.py` | Simulated VNA (antenna ringing + sky / plate / ice-on-water scenes) for working without hardware |
| `app/processing.py` | Background subtraction, window, inverse FFT, echo picking, thickness, ε from a plate reference |
| `app/permittivity.py` | Ice permittivity model: 1D slab-on-water waveform fit (ε′, tan δ, thickness) and CRIM composition model (air / water content) |
| `app/library.py` | Measurement library on disk: folders, scans, sessions, move / rename / trash |
| `app/sessions.py` | Recording sessions: background thread that sweeps continuously and saves every sweep |
| `app/state.py`, `app/config.py` | Shared server state (VNA, sweeps, references) and the data folder |
| `app/touchstone.py` | Read / write `.s1p` / `.s2p` |
| `app/main.py` | REST API |

## Library layout (`data/measurements`)

```
lab/day1/plate_20cm.s2p        single scan (+ plate_20cm.json with settings and notes)
lab/day1/freeze_test/          recording session
    session.json               settings, notes, start/stop, sweep count, stop reason
    index.csv                  index, timestamp, elapsed_s, file  (appended live)
    sweeps/00001.s2p …         every sweep
    references/background.s2p  references active when recording started
.trash/                        trashed items (delete manually)
```

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/ports` | Serial ports (NanoVNA flagged) + `mock` |
| POST | `/api/connect` / `/api/disconnect` | `{port, max_points_per_scan}` |
| GET | `/api/status` | Connection, firmware, references (with their source), recording |
| POST | `/api/sweep` | `{start_hz, stop_hz, points, averages}` → S11/S21, dB, SWR |
| POST/DELETE | `/api/references/{background\|plate}` | `{sweep_id}` or `{path, index}` from the library |
| POST | `/api/ascan` | Time-domain trace + surface/bottom picks + thickness |
| POST | `/api/measurements` | Save the current sweep: `{name, folder, notes}` |
| POST | `/api/sessions/start` | `{name, folder, notes, sweep, interval_s, max_sweeps, max_duration_s, save_references}` |
| POST | `/api/sessions/stop`, GET `/api/sessions/active` | Stop / poll the recording |
| GET | `/api/library` | Folder tree with scans and sessions |
| POST | `/api/library/folders`, `/move`, `/trash`, `/load` | Organise and open saved data |
| GET | `/api/library/session`, `/api/library/waterfall` | Session sweep list; A-scans of every sweep stacked over time |
| POST | `/api/permittivity/fit` | Waveform fit: needs a plate reference at the ice-surface height (and ideally a background) |
| POST | `/api/permittivity/composition`, `/predict` | ε′ (+ tan δ) → air / water content, and the reverse |
| POST | `/api/mock/scene` | Simulator only: `{kind, distance_m, ice_thickness_m, eps_ice, tan_d_ice}` |

## Notes

- The NanoVNA applies its own calibration before sending data, so calibrate on the device over
  the range you sweep. If you change the range a lot, recalibrate.
- Only one program can use the serial port: close NanoVNA-Saver first.
- NanoVNA-H: 101 points per scan. The driver segments longer sweeps automatically.
