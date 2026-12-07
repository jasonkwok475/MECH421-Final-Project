import { useMemo, useState } from 'react'
import { api, flattenLibrary } from '../api'
import type { LibraryNode, ThicknessRequest, ThicknessTrack } from '../types'
import { LineChart } from './LineChart'

interface Props {
  path: string
  tree: LibraryNode | null
  onError: (m: string) => void
}

const BLUE = '#1c7ed6'
const ORANGE = '#d9480f'

/** Track the ice top and bottom echoes through a session and plot thickness over time. */
export function ThicknessPanel({ path, tree, onError }: Props) {
  const items = useMemo(() => (tree ? flattenLibrary(tree) : []), [tree])
  const [bgMode, setBgMode] = useState<ThicknessRequest['background']>('auto')
  const [bgPath, setBgPath] = useState('')
  const [fMax, setFMax] = useState(2200)
  const [block, setBlock] = useState(10)
  const [rMin, setRMin] = useState(0.6)
  const [rMax, setRMax] = useState(1.4)
  const [eps, setEps] = useState(3.15)
  const [gated, setGated] = useState(true)
  const [res, setRes] = useState<ThicknessTrack | null>(null)
  const [busy, setBusy] = useState(false)

  const run = async () => {
    setBusy(true)
    try {
      setRes(await api.thickness({
        path, background: bgMode, background_path: bgMode === 'item' ? bgPath || null : null,
        f_min_hz: 0, f_max_hz: fMax * 1e6, block_sweeps: block, r_min_m: rMin, r_max_m: rMax,
        eps_r: eps, min_sep_m: 0.06, prominence_db: 1.5, gated,
      }))
    } catch (e) {
      onError(`Thickness: ${(e as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  const span = res && res.elapsed_s.length ? (res.elapsed_s[res.elapsed_s.length - 1] - res.elapsed_s[0]) / 60 : 0
  // Short sessions in seconds, longer ones in minutes.
  const tDiv = span < 2 ? 1 : 60
  const tLabel = span < 2 ? 'Time [s]' : 'Time [min]'
  // Only points where an echo was found.
  const pts = (ys: (number | null)[], scale: number) => {
    const x: number[] = [], y: number[] = []
    res?.elapsed_s.forEach((t, i) => {
      const v = ys[i]
      if (v != null) { x.push(t / tDiv); y.push(v * scale) }
    })
    return { x, y }
  }
  const th = res ? pts(res.thickness_m, 100) : null
  const top = res ? pts(res.top_m, 1) : null
  const bot = res ? pts(res.bottom_m, 1) : null
  const s = res?.summary

  return (
    <section className="panel">
      <h2>Thickness over time</h2>
      <p className="hint">
        Averages every {block} sweeps, finds the ice top and bottom (with the Thickness-tab rules: surface near the set antenna height,
        bottom within physical limits, both stronger than the background control; otherwise the two strongest echoes between {rMin} and {rMax} m),
        and gives thickness = gap / √ε′. Keep the band below where the VNA's data goes bad (2.2 GHz on the NanoVNA-H).
      </p>
      <div className="options">
        <label className="wide">
          Background
          <select value={bgMode} onChange={(e) => setBgMode(e.target.value as ThicknessRequest['background'])}>
            <option value="auto">Active reference, else the session's own</option>
            <option value="item">A scan / session average from the library</option>
            <option value="none">None</option>
          </select>
        </label>
        {bgMode === 'item' && (
          <label className="wide">
            Background item
            <select value={bgPath} onChange={(e) => setBgPath(e.target.value)}>
              <option value="">Pick the sky scan…</option>
              {items.filter((n) => n.path !== path).map((n) => (
                <option key={n.path} value={n.path}>{n.path}{n.type === 'session' ? ' (average)' : ''}</option>
              ))}
            </select>
          </label>
        )}
        <label>Band to [MHz]<input type="number" step={100} min={600} value={fMax} onChange={(e) => setFMax(+e.target.value)} /></label>
        <label>Sweeps per point<input type="number" min={1} value={block} onChange={(e) => setBlock(Math.max(1, Math.round(+e.target.value)))} /></label>
        <label>Search from [m]<input type="number" step={0.05} min={0} value={rMin} onChange={(e) => setRMin(+e.target.value)} /></label>
        <label>to [m]<input type="number" step={0.05} min={0.1} value={rMax} onChange={(e) => setRMax(+e.target.value)} /></label>
        <label>ε′ of ice<input type="number" step={0.05} min={1} value={eps} onChange={(e) => setEps(+e.target.value)} /></label>
        <label className="check" title="Surface gate from the antenna height, bottom within physical limits, echoes must beat the background control (Thickness tab rules)">
          <input type="checkbox" checked={gated} onChange={(e) => setGated(e.target.checked)} />Use the Thickness-tab rules
        </label>
      </div>
      <button className="primary" style={{ marginTop: 10 }} disabled={busy || (bgMode === 'item' && !bgPath)} onClick={run}>
        {busy ? 'Tracking…' : 'Track thickness'}
      </button>

      {res && s && (
        <>
          <div className="readouts">
            <div className="big"><span>Median thickness</span><b>{s.median_m != null ? `${(s.median_m * 100).toFixed(1)} cm` : '—'}</b></div>
            <div><span>Scatter (1σ)</span><b>{s.spread_m != null ? `${(s.spread_m * 100).toFixed(1)} cm` : '—'}</b></div>
            <div>
              <span>Trend</span>
              <b>{s.rate_m_per_h != null && span >= 5 ? `${(s.rate_m_per_h * 100).toFixed(2)} cm/h` : '—'}</b>
            </div>
            <div><span>Points with both echoes</span><b>{s.with_two_echoes} / {s.points}</b></div>
            {s.moved_blocks != null && <div><span>Blocks where the target moved</span><b className={s.moved_blocks ? 'bad' : ''}>{s.moved_blocks}</b></div>}
          </div>
          {span < 5 && <p className="hint">Session shorter than 5 min: no trend shown (too short to see melting).</p>}
          <p className="hint">
            {res.gated && `Rules ${res.config_digest}${res.control ? ' with background control' : ' (no control: pick a background session)'} · `}
            Background: {res.background ?? 'none'} · band {(res.band_hz[0] / 1e6).toFixed(0)}–{(res.band_hz[1] / 1e6).toFixed(0)} MHz
          </p>
          {th && th.x.length > 0 ? (
            <>
              <LineChart height={220} xLabel={tLabel} yLabel="Ice thickness [cm]"
                series={[{ name: 'thickness', x: th.x, y: th.y, color: BLUE }]}
                formatX={(v) => v.toFixed(tDiv === 1 ? 0 : 1)} formatY={(v) => v.toFixed(1)} />
              <LineChart height={200} xLabel={tLabel} yLabel="Echo distance [m]"
                series={[
                  { name: 'ice top', x: top!.x, y: top!.y, color: BLUE },
                  { name: 'ice bottom', x: bot!.x, y: bot!.y, color: ORANGE },
                ]}
                formatX={(v) => v.toFixed(tDiv === 1 ? 0 : 1)} formatY={(v) => v.toFixed(3)} />
            </>
          ) : (
            <p className="hint">No point had two clear echoes: widen the search window or the band.</p>
          )}
        </>
      )}
    </section>
  )
}
