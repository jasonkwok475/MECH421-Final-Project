import { useMemo, useState } from 'react'
import { api, flattenLibrary } from '../api'
import type { CompareRequest, CompareResponse, LibraryNode, Status } from '../types'
import { LineChart, type VMarker } from './LineChart'
import { Waterfall } from './Waterfall'

interface Props {
  status: Status | null
  tree: LibraryNode | null
  onError: (m: string) => void
}

const COLORS = ['#d9480f', '#1c7ed6', '#2f9e44', '#7048e8', '#e67700', '#0c8599', '#c2255c', '#5c940d']
const short = (p: string) => p.split('/').slice(-2).join('/')

/** Several scans / sessions side by side: averaged A-scans on one dB scale, peaks, waterfalls. */
export function CompareTab({ status, tree, onError }: Props) {
  const items = useMemo(() => (tree ? flattenLibrary(tree) : []), [tree])
  const [filter, setFilter] = useState('')
  const [picked, setPicked] = useState<string[]>([])
  const [bgMode, setBgMode] = useState<CompareRequest['background']>('item')
  const [bgPath, setBgPath] = useState('')
  const [maxRange, setMaxRange] = useState(1.5)
  const [minRange, setMinRange] = useState(0.1)
  const [prom, setProm] = useState(2)
  const [normalize, setNormalize] = useState(false)
  const [dyn, setDyn] = useState(40)
  const [showWf, setShowWf] = useState(true)
  const [eps, setEps] = useState(3.15)
  const [res, setRes] = useState<CompareResponse | null>(null)
  const [busy, setBusy] = useState(false)
  // per item: the two peaks (indices into its peak list) used for a thickness estimate
  const [chosen, setChosen] = useState<Record<string, number[]>>({})

  const shown = items.filter((n) => n.path.toLowerCase().includes(filter.toLowerCase()))
  const toggle = (p: string) =>
    setPicked((s) => (s.includes(p) ? s.filter((x) => x !== p) : s.length >= 8 ? s : [...s, p]))

  const run = async () => {
    setBusy(true)
    try {
      const r = await api.compare({
        items: picked.map((path) => ({ path, index: null })),
        param: 's11', background: bgMode, background_path: bgMode === 'item' ? bgPath || null : null,
        max_range_m: maxRange, min_range_m: minRange, waterfall_rows: showWf ? 150 : 0,
        min_prominence_db: prom,
      })
      setRes(r)
      // Default thickness pair: the first two peaks of each item.
      setChosen(Object.fromEntries(r.items.map((it) => [it.path, it.peaks.length >= 2 ? [0, 1] : []])))
    } catch (e) {
      onError(`Compare: ${(e as Error).message}`)
    } finally {
      setBusy(false)
    }
  }

  const pickPeak = (path: string, i: number) =>
    setChosen((c) => {
      const cur = c[path] ?? []
      const next = cur.includes(i) ? cur.filter((x) => x !== i) : [...cur, i].slice(-2)
      return { ...c, [path]: next.sort((a, b) => a - b) }
    })

  const series = (res?.items ?? []).map((it, i) => {
    const m = it.range_m.reduce((acc, r, k) => (r >= minRange ? Math.max(acc, it.mag_db[k]) : acc), -Infinity)
    return {
      name: short(it.path) + (it.n_averaged > 1 ? ` (avg ${it.n_averaged})` : ''),
      x: it.range_m,
      y: normalize ? it.mag_db.map((v) => v - m) : it.mag_db,
      color: COLORS[i % COLORS.length],
    }
  })
  const markers: VMarker[] = (res?.items ?? []).flatMap((it, i) =>
    (chosen[it.path] ?? []).map((k) => ({ x: it.peaks[k].range_m, label: '', color: COLORS[i % COLORS.length] })))
  const yMax = normalize ? 0 : res?.max_db ?? 0

  return (
    <div className="compare">
      <section className="panel cmp-pick">
        <h2>Compare scans and sessions</h2>
        <input placeholder="Filter…" value={filter} onChange={(e) => setFilter(e.target.value)} />
        <div className="cmp-list">
          {shown.map((n) => {
            const i = picked.indexOf(n.path)
            return (
              <label key={n.path} className="check">
                <input type="checkbox" checked={i >= 0} onChange={() => toggle(n.path)} />
                {i >= 0 && <i className="swatch" style={{ background: COLORS[i % COLORS.length] }} />}
                <span>{n.type === 'session' ? '⏺' : '〰'} {n.path}</span>
                {n.type === 'session' && <span className="hint"> {n.meta?.sweep_count ?? 0}</span>}
              </label>
            )
          })}
          {!shown.length && <p className="hint">Nothing in the library yet.</p>}
        </div>
        <p className="hint">Sessions are averaged over all their sweeps. Up to 8 items.</p>

        <h3>Background subtracted</h3>
        <select value={bgMode} onChange={(e) => setBgMode(e.target.value as CompareRequest['background'])}>
          <option value="item">A scan / session average from the library</option>
          <option value="reference">The active background reference{status?.references?.background ? '' : ' (none set)'}</option>
          <option value="none">None (raw)</option>
        </select>
        {bgMode === 'item' && (
          <select value={bgPath} onChange={(e) => setBgPath(e.target.value)}>
            <option value="">Pick the sky / empty scan…</option>
            {items.map((n) => <option key={n.path} value={n.path}>{n.path}{n.type === 'session' ? ' (average)' : ''}</option>)}
          </select>
        )}
        {bgMode === 'reference' && status?.references?.background && (
          <p className="source">{status.references.background.source}</p>
        )}

        <div className="grid2">
          <label>
            Range to [m]
            <input type="number" min={0.2} step={0.1} value={maxRange} onChange={(e) => setMaxRange(+e.target.value)} />
          </label>
          <label>
            Ignore peaks before [m]
            <input type="number" min={0} step={0.05} value={minRange} onChange={(e) => setMinRange(+e.target.value)} />
          </label>
          <label>
            Peak must stand out by [dB]
            <input type="number" min={0.1} step={0.5} value={prom} onChange={(e) => setProm(+e.target.value)} />
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={showWf} onChange={(e) => setShowWf(e.target.checked)} />
          Session waterfalls
        </label>
        <button className="primary" disabled={!picked.length || busy || (bgMode === 'item' && !bgPath)} onClick={run}>
          {busy ? 'Loading…' : `Compare ${picked.length || ''}`}
        </button>
      </section>

      <div className="cmp-main">
        {!res ? (
          <section className="panel empty">Tick scans or sessions on the left, pick a background, then Compare.</section>
        ) : (
          <>
            <section className="panel plot">
              <div className="row spread">
                <h2>A-scans{normalize ? ' (each scaled to its own peak)' : ' (absolute dB, same scale)'}</h2>
                <label className="check">
                  <input type="checkbox" checked={normalize} onChange={(e) => setNormalize(e.target.checked)} />
                  Normalize each
                </label>
              </div>
              <LineChart height={320} xLabel="Distance in air (one-way) [m]" yLabel="Echo [dB]" series={series}
                markers={markers} yDomain={[yMax - 60, yMax + 3]}
                formatX={(v) => v.toFixed(2)} formatY={(v) => v.toFixed(0)} />
              <p className="hint">
                Background: {res.items[0]?.background ?? 'none'} · vertical lines = the two peaks picked below for each item
              </p>
            </section>

            <section className="panel">
              <div className="row spread">
                <h2>Peaks</h2>
                <label className="inline">
                  ε′ of ice for thickness
                  <input type="number" step={0.05} min={1} value={eps} onChange={(e) => setEps(+e.target.value)} />
                </label>
              </div>
              <table className="cmp-table">
                <thead>
                  <tr><th>Item</th><th>Peaks: distance in air [m] / dB (click two)</th><th>Δ in air</th><th>Ice thickness</th></tr>
                </thead>
                <tbody>
                  {res.items.map((it, i) => {
                    const ch = chosen[it.path] ?? []
                    const d = ch.length === 2 ? it.peaks[ch[1]].range_m - it.peaks[ch[0]].range_m : null
                    return (
                      <tr key={it.path}>
                        <td><i className="swatch" style={{ background: COLORS[i % COLORS.length] }} /> {short(it.path)}</td>
                        <td>
                          {it.peaks.map((p, k) => (
                            <button key={k} className={`chip ${ch.includes(k) ? 'on' : ''}`} onClick={() => pickPeak(it.path, k)}
                              title={`prominence ${p.prominence_db.toFixed(1)} dB`}>
                              {p.range_m.toFixed(3)} / {p.db.toFixed(1)}
                            </button>
                          ))}
                          {!it.peaks.length && <span className="hint">no clear peaks</span>}
                        </td>
                        <td>{d == null ? '—' : `${(d * 100).toFixed(1)} cm`}</td>
                        <td>{d == null ? '—' : <b>{((d / Math.sqrt(eps)) * 100).toFixed(1)} cm</b>}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
              <p className="hint">
                Thickness = Δ(distance in air) / √ε′. With ~2 GHz of bandwidth two echoes closer than ~8 cm in air
                (~4.5 cm of ice) merge into one, so a single wide peak can hide a thin layer.
              </p>
            </section>

            {res.items.some((it) => it.waterfall) && (
              <section className="panel">
                <div className="row spread">
                  <h2>Waterfalls (one colour scale, top = {res.max_db.toFixed(0)} dB)</h2>
                  <label className="inline">
                    Dynamic range [dB]
                    <input type="number" min={10} max={80} step={5} value={dyn} onChange={(e) => setDyn(+e.target.value)} />
                  </label>
                </div>
                <div className="cmp-wfs">
                  {res.items.filter((it) => it.waterfall).map((it) => (
                    <div key={it.path}>
                      <h3>{short(it.path)}</h3>
                      <Waterfall data={it.waterfall!} maxDb={res.max_db} dynamicRangeDb={dyn} height={180} />
                    </div>
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  )
}
