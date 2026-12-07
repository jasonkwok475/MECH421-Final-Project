# Frontend (React + TypeScript + Vite)

Test GUI for the ice radar. The dev server forwards `/api` to the backend on port 8000
(`vite.config.ts`), so start the backend first.

```powershell
npm install
npm run dev      # http://localhost:5173
npm run build    # type-check + production build
```

Four tabs:

- **Measure** – connect, sweep, record a continuous session, set references (current sweep or any
  saved scan), save single scans, S11 / SWR / S21 and A-scan plots.
- **Library** – folder tree of saved scans and sessions: preview, session waterfall (click a row to
  open that sweep), use a sweep or the session average as background / metal plate, rename, move,
  new folder, trash.
- **Compare** – several scans / session averages overlaid on one dB scale, peak table with a
  thickness calculator, waterfalls on a shared colour scale.
- **Permittivity** – waveform fit of a 1D model (air → ice → optional air gap → water / concrete /
  air / metal / custom) for ε′, loss, thickness and gap, and the composition model (air / liquid water ↔ ε).

| File | Role |
|---|---|
| `src/App.tsx` | Tabs, shared state (status, sweep, references, recording polling, library tree), log |
| `src/api.ts` / `src/types.ts` | Typed client for the backend API |
| `src/components/LineChart.tsx` | Dependency-free SVG line chart with hover readout and markers |
| `src/components/Waterfall.tsx` | Canvas heatmap of a session's A-scans over time |
| `src/components/LibraryTab.tsx` | Library browser |
| `src/components/CompareTab.tsx` | Session / scan comparison |
| `src/components/PermittivityTab.tsx` | Fit + composition model |
| `src/components/*Panel.tsx` | Measure-tab panels (connection, sweep, recording, references, save, A-scan, simulator) |
