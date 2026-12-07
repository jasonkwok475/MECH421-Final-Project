import { useEffect, useMemo, useState } from 'react'
import { api, flattenLibrary } from '../api'
import type { AnalysisConfig, AnalysisConfigResponse, CalibrateResponse, LibraryNode, RobustResult } from '../types'
import { LineChart, type VMarker } from './LineChart'

interface Props {
  tree: LibraryNode | null
  onError: (m: string) => void
  onInfo: (m: string) => void
}

const WCOL: Record<string, string> = { hann: '#1c7ed6', kaiser6: '#d9480f', blackman: '#2f9e44' }
const cm = (m?: number | null, d = 1) => (m == null ? '—' : `${(m * 100).toFixed(d)} cm`)

/** Thickness from rules fixed in advance: config, range calibration, grid + control + echo-model fit. */
export function ThicknessTab({ tree, onError, onInfo }: Props) {
  const items = useMemo(() => (tree ? flattenLibrary(tree) : []), [tree])
  const sessions = items.filter((n) => n.type === 'session')
  const [cfgResp, setCfgResp] = useState<AnalysisConfigResponse | null>(null)
  const [draft, setDraft] = useState<AnalysisConfig | null>(null)

  useEffect(() => {
    api.analysisConfig().then((r) => { setCfgResp(r); setDraft(r.config) }).catch((e) => onError(e.message))
  }, [onError])

  const set = <K extends keyof AnalysisConfig>(k: K, v: AnalysisConfig[K]) => setDraft((d) => (d ? { ...d, [k]: v } : d))
  const dirty = !!draft && !!cfgResp && JSON.stringify(draft) !== JSON.stringify(cfgResp.config)
  const saveCfg = async () => {
    if (!draft) return
    try {
      const r = await api.saveAnalysisConfig(draft)
      setCfgResp(r); setDraft(r.config); onInfo(`Analysis config saved (${r.digest})`)
    } catch (e) { onError((e as Error).message) }
  }

  // ---- range calibration
  const [calRows, setCalRows] = useState<{ path: string; heightCm: number }[]>([{ path: '', heightCm: 20 }])
  const [calBg, setCalBg] = useState('')
  const [cal, setCal] = useState<CalibrateResponse | null>(null)
  const runCal = async (apply: boolean) => {
    try {
      const r = await api.calibrateRange(calRows.filter((x) => x.path).map((x) => ({ path: x.path, height_m: x.heightCm / 100 })), calBg, apply)
      setCal(r)
      if (apply) {
        const c = await api.analysisConfig(); setCfgResp(c); setDraft(c.config)
        onInfo(`Range offset set to ${(r.fit.offset_m).toFixed(3)} m`)
      }
    } catch (e) { onError(`Calibration: ${(e as Error).message}`) }
  }

  // ---- robust analysis
  const [target, setTarget] = useState('')
  const [bg, setBg] = useState('')
  const [bg2, setBg2] = useState('')
  const [plate, setPlate] = useState('')
  const [save, setSave] = useState(true)
  const [busy, setBusy] = useState(false)
  const [res, setRes] = useState<RobustResult | null>(null)
  const run = async () => {
    setBusy(true)
    try {
      const r = await api.robustThickness({ target_path: target, background_path: bg, background2_path: bg2 || null, plate_path: plate || null, save })
      setRes(r)
      if (r.saved_to) onInfo(`Result saved: ${r.saved_to}`)
    } catch (e) { onError(`Thickness: ${(e as Error).message}`) } finally { setBusy(false) }
  }

  const s = res?.summary
  const markers: VMarker[] = res ? [
    { x: res.gates.surface_m[0], label: 'surface gate', color: '#868e96' },
    { x: res.gates.surface_m[1], label: '', color: '#868e96' },
  ] : []
  const gridSeries = res ? Object.keys(WCOL).map((w) => {
    const pts = res.combos.filter((c) => c.window === w && c.gap_m != null && Math.abs(c.f_lo_hz - res.band.f_lo_hz) < 1)
    return { name: `${w} (lowest start)`, x: pts.map((c) => c.f_hi_hz / 1e9), y: pts.map((c) => (c.gap_m! / Math.sqrt(res.config.eps_r)) * 100), color: WCOL[w] }
  }).filter((x) => x.x.length > 0) : []

  const opt = (list: LibraryNode[], placeholder: string, value: string, onChange: (v: string) => void, allowEmpty = false) => (
    <select value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{allowEmpty ? '(none)' : placeholder}</option>
      {list.map((n) => <option key={n.path} value={n.path}>{n.type === 'session' ? '⏺ ' : '〰 '}{n.path}</option>)}
    </select>
  )
  const num = (label: string, v: number | null, on: (x: number) => void, step = 0.01) => (
    <label>{label}<input type="number" step={step} value={v ?? ''} onChange={(e) => on(+e.target.value)} /></label>
  )

  return (
    <div className="thickness-tab">
      <section className="panel">
        <h2>1 · Rules, fixed before measuring</h2>
        <p className="hint">
          Saved to <code>software/backend/{cfgResp?.file ?? 'analysis_config.json'}</code>. Commit it before a session, so any later change
          shows up in git; every result records the digest of the rules it used.
        </p>
        {draft && (
          <>
            <h3>Geometry</h3>
            <div className="options">
              <label>Antenna height [cm]<input type="number" step={0.5} value={draft.antenna_height_m == null ? '' : +(draft.antenna_height_m * 100).toFixed(2)}
                onChange={(e) => set('antenna_height_m', e.target.value === '' ? null : +e.target.value / 100)} /></label>
              {num('Range offset [m]', draft.range_offset_m, (x) => set('range_offset_m', x), 0.001)}
              <label>Surface ± [cm]<input type="number" step={0.5} value={+(draft.surface_tol_m * 100).toFixed(2)} onChange={(e) => set('surface_tol_m', +e.target.value / 100)} /></label>
            </div>
            <h3>Ice (physical limits only)</h3>
            <div className="options">
              {num('ε′', draft.eps_r, (x) => set('eps_r', x), 0.05)}
              {num('ε′ min', draft.eps_min, (x) => set('eps_min', x), 0.05)}
              {num('ε′ max', draft.eps_max, (x) => set('eps_max', x), 0.05)}
              <label>Thinnest [cm]<input type="number" step={1} value={draft.d_min_m * 100} onChange={(e) => set('d_min_m', +e.target.value / 100)} /></label>
              <label>Thickest [cm]<input type="number" step={5} value={draft.d_max_m * 100} onChange={(e) => set('d_max_m', +e.target.value / 100)} /></label>
            </div>
            <h3>Band and detection rules</h3>
            <div className="options">
              {num('Noise limit [dB]', draft.noise_max_db, (x) => set('noise_max_db', x), 1)}
              {num('Antenna match [dB]', draft.match_db, (x) => set('match_db', x), 1)}
              {num('Beat control by [dB]', draft.control_margin_db, (x) => set('control_margin_db', x), 1)}
              <label>Resolved if ≥ [%]<input type="number" step={5} value={draft.resolve_fraction * 100} onChange={(e) => set('resolve_fraction', +e.target.value / 100)} /></label>
              <label>Jump = moved [cm]<input type="number" step={0.5} value={draft.max_jump_m * 100} onChange={(e) => set('max_jump_m', +e.target.value / 100)} /></label>
            </div>
            <p className="hint">
              Grid: start +{draft.f_lo_steps_hz.map((x) => x / 1e6).join('/')} MHz × stop −{draft.f_hi_steps_hz.map((x) => x / 1e6).join('/')} MHz × {draft.windows.join(', ')}
              {' '}(edit the JSON file to change).
            </p>
            <div className="row">
              <button className="primary" disabled={!dirty} onClick={saveCfg}>Save rules</button>
              <span className="hint">digest {cfgResp?.digest}{cfgResp && !cfgResp.saved ? ' · defaults, not saved yet' : ''}{dirty ? ' · unsaved changes' : ''}</span>
            </div>
          </>
        )}
      </section>

      <section className="panel">
        <h2>2 · Range calibration (plate at known heights)</h2>
        <p className="hint">
          Record a flat metal plate (wider than the beam, ~25 cm or more at 20 cm) at two or three known heights, each as a session.
          The fit gives screen distance = offset + slope × height; the slope should be close to 1.
        </p>
        {calRows.map((row, i) => (
          <div className="options" key={i}>
            <label className="wide">Plate scan / session{opt(items, 'Pick…', row.path, (v) => setCalRows((r) => r.map((x, j) => (j === i ? { ...x, path: v } : x))))}</label>
            <label>Height [cm]<input type="number" step={0.5} value={row.heightCm} onChange={(e) => setCalRows((r) => r.map((x, j) => (j === i ? { ...x, heightCm: +e.target.value } : x)))} /></label>
            {calRows.length > 1 && <button onClick={() => setCalRows((r) => r.filter((_, j) => j !== i))}>Remove</button>}
          </div>
        ))}
        <div className="options">
          <label className="wide">Background (sky session){opt(sessions, 'Pick…', calBg, setCalBg)}</label>
        </div>
        <div className="row">
          <button onClick={() => setCalRows((r) => [...r, { path: '', heightCm: r[r.length - 1].heightCm + 5 }])}>Add height</button>
          <button disabled={!calBg || !calRows.some((r) => r.path)} onClick={() => runCal(false)}>Fit</button>
          <button className="primary" disabled={!cal} onClick={() => runCal(true)}>Use this offset</button>
        </div>
        {cal && (
          <>
            <div className="readouts">
              <div className="big"><span>Offset</span><b>{cal.fit.offset_m.toFixed(3)} m</b></div>
              <div><span>Slope</span><b className={Math.abs(cal.fit.slope - 1) > 0.1 ? 'bad' : ''}>{cal.fit.slope.toFixed(2)}</b></div>
              {cal.points.map((p) => <div key={p.path}><span>{p.height_m * 100} cm</span><b>{p.distance_m.toFixed(3)} m</b></div>)}
            </div>
            {cal.fit.note && <p className="hint warn-text">{cal.fit.note}</p>}
          </>
        )}
      </section>

      <section className="panel">
        <h2>3 · Thickness, with its uncertainty and a control</h2>
        <div className="options">
          <label className="wide">Target{opt(items, 'Pick the ice scan / session…', target, setTarget)}</label>
          <label className="wide">Background (session = control){opt(items, 'Pick the sky…', bg, setBg)}</label>
          <label className="wide">Second background (before/after){opt(items, '', bg2, setBg2, true)}</label>
          <label className="wide">Plate at ice-top height (echo fit){opt(items, '', plate, setPlate, true)}</label>
          <label className="check"><input type="checkbox" checked={save} onChange={(e) => setSave(e.target.checked)} />Save result to data/analysis</label>
        </div>
        <button className="primary" style={{ marginTop: 10 }} disabled={!target || !bg || busy} onClick={run}>
          {busy ? 'Analysing (band grid × windows)…' : 'Analyse thickness'}
        </button>

        {res && s && (
          <>
            <div className="readouts" style={{ marginTop: 12 }}>
              <div className="big"><span>Verdict</span><b className={s.verdict === 'resolved' ? '' : 'bad'}>{s.verdict}</b></div>
              <div><span>Both echoes found</span><b>{s.resolved} / {s.combinations} ({(s.fraction_resolved * 100).toFixed(0)}%)</b></div>
              <div><span>Thickness (median)</span><b>{cm(s.thickness_median_m)}</b></div>
              <div><span>5–95 % incl. ε′ range</span><b>{s.thickness_p05_m != null ? `${cm(s.thickness_p05_m)} – ${cm(s.thickness_p95_m)}` : '—'}</b></div>
              <div><span>Surface at</span><b>{s.surface_median_m != null ? `${s.surface_median_m.toFixed(3)} m` : 'not found'}</b></div>
              <div><span>Band (auto)</span><b>{(res.band.f_lo_hz / 1e6).toFixed(0)}–{(res.band.f_hi_hz / 1e6).toFixed(0)} MHz</b></div>
              <div><span>Rules digest</span><b>{res.config_digest}</b></div>
            </div>
            {res.warnings.map((w) => <p key={w} className="hint warn-text">⚠ {w}</p>)}
            <p className="hint">
              {res.target} ({res.target_sweeps} sweeps) − {res.background} · control: {res.controls.join(' + ') || 'none'} · {res.band.reasons.join('; ')}
              {res.band.bad_points_hz.length > 0 && ` · interpolated over ${res.band.bad_points_hz.map((f) => (f / 1e6).toFixed(0)).join(', ')} MHz`}
            </p>

            <h3>Echo vs distance (auto band, {res.plot.window}) with the control</h3>
            <LineChart height={260} xLabel="Distance from VNA port [m]" yLabel="Echo [dB]" markers={markers}
              series={[
                { name: 'target − background', x: res.plot.range_m, y: res.plot.target_db, color: '#1c7ed6' },
                ...(res.plot.control_db ? [{ name: 'control (background only)', x: res.plot.range_m, y: res.plot.control_db, color: '#868e96', dashed: true }] : []),
              ]}
              formatX={(v) => v.toFixed(2)} formatY={(v) => v.toFixed(0)} />

            {gridSeries.length > 0 && (
              <>
                <h3>How the answer depends on the band end and window</h3>
                <LineChart height={200} xLabel="Band end [GHz]" yLabel="Thickness [cm]" series={gridSeries}
                  formatX={(v) => v.toFixed(2)} formatY={(v) => v.toFixed(1)} />
              </>
            )}

            {res.echo_fit && (
              <>
                <h3>Echo-model fit (plate response as template)</h3>
                <div className="readouts">
                  <div className="big"><span>Two echoes needed?</span><b className={res.echo_fit.two_echoes_preferred ? '' : 'bad'}>{res.echo_fit.two_echoes_preferred ? 'yes' : 'no'}</b></div>
                  <div><span>Misfit: 1 echo → 2 echoes</span><b>{(res.echo_fit.one_echo.misfit * 100).toFixed(0)}% → {(res.echo_fit.two_echo.misfit * 100).toFixed(0)}%</b></div>
                  <div><span>ΔBIC</span><b>{res.echo_fit.delta_bic.toFixed(0)}</b></div>
                  <div><span>Thickness (fit)</span><b>{cm(res.echo_fit.two_echo.thickness_m)}</b></div>
                  <div><span>Range over ε′</span><b>{cm(res.echo_fit.two_echo.thickness_range_m[0])} – {cm(res.echo_fit.two_echo.thickness_range_m[1])}</b></div>
                  <div><span>ε′ from surface amplitude</span><b>{res.echo_fit.two_echo.eps_from_top_amp.toFixed(2)}</b></div>
                  <div><span>Bottom vs top</span><b>{res.echo_fit.two_echo.bottom_over_top_db.toFixed(1)} dB</b></div>
                </div>
                <p className="hint">
                  The plate's own response (antenna ringing included) is the template, so ringing can't pose as a second echo. ε′ from the
                  surface amplitude assumes the plate was flat, at least as wide as the beam, and exactly at the ice-top height.
                </p>
              </>
            )}
          </>
        )}
      </section>
    </div>
  )
}
