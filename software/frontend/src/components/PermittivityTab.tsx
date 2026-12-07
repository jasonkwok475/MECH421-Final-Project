import { useEffect, useMemo, useState } from 'react'
import { api, flattenLibrary } from '../api'
import type { Composition, FitResponse, LibraryNode, Prediction, Status, Substrate, SubstrateInfo, Sweep } from '../types'
import { LineChart, type VMarker } from './LineChart'

interface Props {
  status: Status | null
  sweep: Sweep | null
  tree: LibraryNode | null
  onError: (m: string) => void
}

const pct = (x: number | null | undefined, d = 1) => (x == null ? '—' : `${(x * 100).toFixed(d)} %`)
const pm = (v: number, s: number, d = 2) => `${v.toFixed(d)} ± ${isFinite(s) ? s.toFixed(d) : '?'}`
const WATER_COLORS = ['#1c7ed6', '#2f9e44', '#e67700', '#c92a2a']

export function PermittivityTab({ status, sweep, tree, onError }: Props) {
  // ---- target scan
  const [target, setTarget] = useState<'current' | string>('current')
  const [targetIndex, setTargetIndex] = useState(1)
  const [targetAvg, setTargetAvg] = useState(true)
  const items = useMemo(() => (tree ? flattenLibrary(tree) : []), [tree])
  const targetNode = items.find((n) => n.path === target)

  // ---- fit settings
  const [height, setHeight] = useState(0.2)
  const [dMin, setDMin] = useState(3)
  const [dMax, setDMax] = useState(60)
  const [fMin, setFMin] = useState(0)
  const [fMax, setFMax] = useState(0)
  const [known, setKnown] = useState<number | ''>('')
  const [fitAmp, setFitAmp] = useState(false)

  // ---- what is under the ice
  const [substrates, setSubstrates] = useState<Record<string, SubstrateInfo>>({})
  const [substrate, setSubstrate] = useState<Substrate>('water')
  const [subEps, setSubEps] = useState<number | ''>('')
  const [subTan, setSubTan] = useState<number | ''>('')
  const [gapCm, setGapCm] = useState(0)
  const [fitGap, setFitGap] = useState(false)
  const [gapMaxCm, setGapMaxCm] = useState(3)
  const subInfo = substrates[substrate]
  const hasEps = substrate !== 'water' && substrate !== 'metal'

  useEffect(() => {
    api.substrates().then(setSubstrates).catch((e) => onError(e.message))
  }, [onError])
  const chooseSubstrate = (k: Substrate) => {
    // Reset the editable eps to the new substrate's default.
    setSubstrate(k)
    setSubEps(substrates[k]?.eps_r ?? '')
    setSubTan(substrates[k]?.tan_d ?? '')
  }
  const [fit, setFit] = useState<FitResponse | null>(null)
  const [fitting, setFitting] = useState(false)

  // ---- composition model
  const [air, setAir] = useState(5)
  const [water, setWater] = useState(0)
  const [pred, setPred] = useState<Prediction | null>(null)
  const [epsIn, setEpsIn] = useState(3.0)
  const [tanIn, setTanIn] = useState<number | ''>('')
  const [inv, setInv] = useState<Composition | null>(null)

  const fMid = fit ? (fit.fit.f_min_hz + fit.fit.f_max_hz) / 2 : sweep ? (sweep.settings.start_hz + sweep.settings.stop_hz) / 2 : 1e9

  useEffect(() => {
    if (sweep && fMin === 0 && fMax === 0) {
      setFMin(sweep.settings.start_hz / 1e6)
      setFMax(sweep.settings.stop_hz / 1e6)
    }
  }, [sweep, fMin, fMax])

  useEffect(() => {
    api.predict(air / 100, water / 100, fMid).then(setPred).catch((e) => onError(e.message))
  }, [air, water, fMid, onError])

  const hasPlate = !!status?.references?.plate
  const hasBg = !!status?.references?.background

  const runFit = async () => {
    setFitting(true)
    try {
      let id = sweep?.id
      if (target !== 'current') {
        const isSession = targetNode?.type === 'session'
        const sw = await api.load(target, isSession && !targetAvg ? targetIndex : null, isSession && targetAvg)
        id = sw.id
      }
      if (!id) throw new Error('No sweep selected')
      const r = await api.fit({
        sweep_id: id, height_m: height, d_min: dMin / 100, d_max: dMax / 100,
        f_min_hz: fMin * 1e6, f_max_hz: fMax * 1e6 || 1e12, fit_amplitude: fitAmp,
        known_thickness_m: known === '' ? null : known / 100, water_temp_c: 0,
        substrate, substrate_eps: hasEps && subEps !== '' ? subEps : null,
        substrate_tan_d: hasEps && subTan !== '' ? subTan : null,
        gap_m: gapCm / 100, fit_gap: fitGap, gap_max_m: gapMaxCm / 100,
      })
      setFit(r)
      setEpsIn(+r.fit.eps_r.toFixed(3))
      setTanIn(+r.fit.tan_d.toFixed(4))
    } catch (e) {
      onError(`Fit: ${(e as Error).message}`)
    } finally {
      setFitting(false)
    }
  }

  const invert = async () => {
    try {
      setInv(await api.composition(epsIn, tanIn === '' ? null : tanIn, fMid))
    } catch (e) {
      onError((e as Error).message)
    }
  }

  const markers: VMarker[] = []
  if (pred) markers.push({ x: pred.air_fraction * 100, label: 'model', color: '#868e96' })
  if (fit) markers.push({ x: fit.composition.air_fraction * 100, label: 'fit', color: '#d9480f' })
  if (inv) markers.push({ x: inv.air_fraction * 100, label: 'manual', color: '#7048e8' })

  return (
    <div className="perm">
      <section className="panel">
        <h2>1 · Waveform fit (measured ε, loss and thickness)</h2>
        <p className="hint">
          Fits a 1D model (air → ice slab → optional air gap → what is underneath, all internal reflections) to the background-subtracted
          sweep, using the metal-plate reference recorded at the ice-surface height to cancel the antenna.
        </p>
        <div className="row">
          <span className={`tag ${hasBg ? 'ok' : 'warn'}`}>background {hasBg ? '✓' : 'missing'}</span>
          <span className={`tag ${hasPlate ? 'ok' : 'warn'}`}>metal plate {hasPlate ? '✓' : 'missing (required)'}</span>
          {!hasPlate && <span className="hint">Set it in the Measure or Library tab.</span>}
        </div>
        <div className="options">
          <label className="wide">
            Ice scan
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="current">Current sweep{sweep?.label ? ` (${sweep.label})` : ''}</option>
              {items.map((n) => <option key={n.path} value={n.path}>{n.path}</option>)}
            </select>
          </label>
          {targetNode?.type === 'session' && (
            <label className="check">
              <input type="checkbox" checked={targetAvg} onChange={(e) => setTargetAvg(e.target.checked)} />
              Average all sweeps
            </label>
          )}
          {targetNode?.type === 'session' && !targetAvg && (
            <label>
              Sweep #
              <input type="number" min={1} max={targetNode.meta?.sweep_count ?? 1} value={targetIndex}
                onChange={(e) => setTargetIndex(Math.max(1, Math.round(+e.target.value)))} />
            </label>
          )}
          <label>
            Antenna height [m]
            <input type="number" step={0.01} min={0.02} value={height} onChange={(e) => setHeight(+e.target.value)} />
          </label>
          <label>
            Thickness min [cm]
            <input type="number" min={1} value={dMin} onChange={(e) => setDMin(+e.target.value)} />
          </label>
          <label>
            Thickness max [cm]
            <input type="number" min={2} value={dMax} onChange={(e) => setDMax(+e.target.value)} />
          </label>
          <label>
            Band from [MHz]
            <input type="number" step={50} value={fMin} onChange={(e) => setFMin(+e.target.value)} />
          </label>
          <label>
            Band to [MHz]
            <input type="number" step={50} value={fMax} onChange={(e) => setFMax(+e.target.value)} />
          </label>
          <label>
            Known thickness [cm]
            <input type="number" min={0.5} step={0.5} placeholder="fit it" value={known}
              onChange={(e) => setKnown(e.target.value === '' ? '' : +e.target.value)} />
          </label>
          <label className="check">
            <input type="checkbox" checked={fitAmp} onChange={(e) => setFitAmp(e.target.checked)} />
            Free amplitude (plate smaller than ice)
          </label>
        </div>
        <h3>Under the ice</h3>
        <div className="options">
          <label>
            Substrate
            <select value={substrate} onChange={(e) => chooseSubstrate(e.target.value as Substrate)}>
              {(['water', 'concrete', 'air', 'metal', 'custom'] as Substrate[]).map((k) => <option key={k} value={k}>{k}</option>)}
            </select>
          </label>
          {hasEps && (
            <>
              <label>
                ε′ underneath
                <input type="number" step={0.1} min={1} value={subEps} onChange={(e) => setSubEps(e.target.value === '' ? '' : +e.target.value)} />
              </label>
              <label>
                tan δ underneath
                <input type="number" step={0.01} min={0} value={subTan} onChange={(e) => setSubTan(e.target.value === '' ? '' : +e.target.value)} />
              </label>
            </>
          )}
          <label className="check">
            <input type="checkbox" checked={fitGap} onChange={(e) => setFitGap(e.target.checked)} />
            Fit the air gap
          </label>
          {fitGap ? (
            <label>
              Gap up to [cm]
              <input type="number" step={0.5} min={0.2} value={gapMaxCm} onChange={(e) => setGapMaxCm(+e.target.value)} />
            </label>
          ) : (
            <label>
              Air gap [cm]
              <input type="number" step={0.1} min={0} value={gapCm} onChange={(e) => setGapCm(+e.target.value)} />
            </label>
          )}
        </div>
        {subInfo && <p className="hint">{subInfo.note}.{substrate === 'air' ? ' An air gap makes no difference here.' : ''}</p>}
        <button className="primary" onClick={runFit} disabled={!hasPlate || fitting}>{fitting ? 'Fitting…' : 'Run fit'}</button>

        {fit && (
          <>
            <div className="readouts">
              <div className="big"><span>ε′ (permittivity)</span><b>{pm(fit.fit.eps_r, fit.fit.eps_r_std)}</b></div>
              <div><span>tan δ (loss)</span><b>{fit.fit.tan_d.toExponential(1)}</b></div>
              <div><span>Thickness</span><b>{known === '' ? `${pm(fit.fit.thickness_m * 100, fit.fit.thickness_m_std * 100, 1)} cm` : `${known} cm (fixed)`}</b></div>
              <div><span>Air gap ({fit.fit.substrate} below)</span><b>{fitGap ? `${pm(fit.fit.gap_m * 100, fit.fit.gap_m_std * 100, 1)} cm` : `${(fit.fit.gap_m * 100).toFixed(1)} cm (fixed)`}</b></div>
              <div><span>Height offset</span><b>{(fit.fit.dh_m * 100).toFixed(1)} cm</b></div>
              <div><span>Misfit</span><b className={fit.fit.residual_rel > 0.5 ? 'bad' : ''}>{pct(fit.fit.residual_rel, 0)}</b></div>
              <div><span>Band used</span><b>{(fit.fit.f_min_hz / 1e6).toFixed(0)}–{(fit.fit.f_max_hz / 1e6).toFixed(0)} MHz</b></div>
            </div>
            <div className="readouts">
              <div className="big"><span>Ice type</span><b>{fit.composition.ice_type}</b></div>
              <div><span>Air (bubbles)</span><b>{pct(fit.composition.air_fraction)}</b></div>
              <div><span>Liquid water</span><b>{pct(fit.composition.water_fraction)}</b></div>
              <div><span>Dry density</span><b>{fit.composition.density_g_cm3.toFixed(3)} g/cm³</b></div>
            </div>
            <p className="hint">{fit.composition.note}</p>
            {fit.warnings.map((w) => <p key={w} className="warning">{w}</p>)}
            <div className="two-col">
              <LineChart height={240} xLabel="Distance in air (one-way) [m]" yLabel="Echo [dB]"
                series={[
                  { name: 'measured', x: fit.curves.range_m, y: fit.curves.measured_ascan_db, color: '#d9480f' },
                  { name: 'model', x: fit.curves.range_m, y: fit.curves.model_ascan_db, color: '#1c7ed6', dashed: true },
                ]}
                formatX={(v) => v.toFixed(2)} formatY={(v) => v.toFixed(0)} />
              <LineChart height={240} xLabel="Frequency [GHz]" yLabel="|S11 − bg| [dB]"
                series={[
                  { name: 'measured', x: fit.curves.freq_hz.map((f) => f / 1e9), y: fit.curves.measured_db, color: '#d9480f' },
                  { name: 'model', x: fit.curves.freq_hz.map((f) => f / 1e9), y: fit.curves.model_db, color: '#1c7ed6', dashed: true },
                ]}
                formatX={(v) => v.toFixed(2)} formatY={(v) => v.toFixed(0)} />
            </div>
          </>
        )}
      </section>

      <section className="panel">
        <h2>2 · Composition model (what the permittivity means)</h2>
        <p className="hint">
          CRIM mixing rule: √ε = (1 − φ − θ)·√ε<sub>ice</sub> + φ·√ε<sub>air</sub> + θ·√ε<sub>water</sub>, with
          ε<sub>ice</sub> = 3.15 and Debye water at 0 °C (evaluated at {(fMid / 1e9).toFixed(2)} GHz). For dry ice this
          equals the Kovacs relation ε = (1 + 0.845ρ)². Air lowers ε′; water raises ε′ <em>and</em> adds loss, so ε′ + tan δ separates them.
        </p>
        <div className="two-col">
          <div>
            <h3>Predict ε from composition</h3>
            <label>
              Air / bubbles: {air.toFixed(1)} %
              <input type="range" min={0} max={40} step={0.5} value={air} onChange={(e) => setAir(+e.target.value)} />
            </label>
            <label>
              Liquid water: {water.toFixed(1)} %
              <input type="range" min={0} max={10} step={0.1} value={water} onChange={(e) => setWater(+e.target.value)} />
            </label>
            {pred && (
              <div className="readouts">
                <div className="big"><span>Predicted ε′</span><b>{pred.eps_r.toFixed(3)}</b></div>
                <div><span>tan δ</span><b>{pred.tan_d.toExponential(1)}</b></div>
                <div><span>Wave speed</span><b>{pred.velocity_m_ns.toFixed(3)} m/ns</b></div>
                <div><span>Type</span><b>{pred.ice_type}</b></div>
              </div>
            )}
            <h3>Invert a measured ε</h3>
            <div className="grid2">
              <label>
                ε′
                <input type="number" step={0.01} min={1.01} value={epsIn} onChange={(e) => setEpsIn(+e.target.value)} />
              </label>
              <label>
                tan δ (optional)
                <input type="number" step={0.001} min={0} placeholder="assume dry" value={tanIn}
                  onChange={(e) => setTanIn(e.target.value === '' ? '' : +e.target.value)} />
              </label>
            </div>
            <button onClick={invert}>Estimate composition</button>
            {inv && (
              <div className="readouts">
                <div className="big"><span>Ice type</span><b>{inv.ice_type}</b></div>
                <div><span>Air</span><b>{pct(inv.air_fraction)}</b></div>
                <div><span>Water</span><b>{inv.water_fraction == null ? 'n/a (dry assumed)' : pct(inv.water_fraction)}</b></div>
                <div><span>Dry density</span><b>{inv.density_g_cm3.toFixed(3)} g/cm³</b></div>
              </div>
            )}
          </div>
          <div>
            {pred && (
              <LineChart height={300} xLabel="Air (bubble) content [%]" yLabel="ε′" markers={markers}
                series={pred.curves.series.map((s, i) => ({
                  name: `water ${(s.water_fraction * 100).toFixed(0)} %`,
                  x: pred.curves.air_fraction.map((a) => a * 100),
                  y: s.eps_r,
                  color: WATER_COLORS[i % WATER_COLORS.length],
                }))}
                formatX={(v) => v.toFixed(0)} formatY={(v) => v.toFixed(2)} />
            )}
            <p className="hint">
              Ice-strength link (not a safety rating): white / bubbly ice is weaker than clear ice, and
              liquid water in the ice is a warning sign. Always confirm with drill holes.
            </p>
          </div>
        </div>
      </section>
    </div>
  )
}
