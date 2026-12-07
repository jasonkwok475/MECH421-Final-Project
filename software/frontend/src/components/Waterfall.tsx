import { useEffect, useRef } from 'react'
import type { Waterfall as WF } from '../types'

// Perceptual colour map (viridis-like), 0..1 -> rgb
const STOPS = [
  [68, 1, 84], [72, 40, 120], [62, 74, 137], [49, 104, 142], [38, 130, 142],
  [31, 158, 137], [53, 183, 121], [109, 205, 89], [180, 222, 44], [253, 231, 37],
]
function color(v: number): [number, number, number] {
  const x = Math.min(1, Math.max(0, v)) * (STOPS.length - 1)
  const i = Math.min(STOPS.length - 2, Math.floor(x))
  const t = x - i
  const a = STOPS[i]
  const b = STOPS[i + 1]
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]
}

interface Props {
  data: WF
  dynamicRangeDb?: number
  selectedIndex?: number | null
  onPick?: (sweepIndex: number) => void
  /** Fix the top of the colour scale (dB), e.g. to compare sessions on one scale. */
  maxDb?: number
  height?: number
}

/** Session A-scans stacked over time: x = distance, y = sweep (top = first), colour = echo dB. */
export function Waterfall({ data, dynamicRangeDb = 40, selectedIndex, onPick, maxDb, height }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const rows = data.mag_db.length
  const cols = data.range_m.length

  useEffect(() => {
    const c = canvas.current
    if (!c || !rows || !cols) return
    c.width = cols
    c.height = rows
    const ctx = c.getContext('2d')!
    const img = ctx.createImageData(cols, rows)
    let max = maxDb ?? -Infinity
    if (maxDb == null) for (const r of data.mag_db) for (const v of r) if (v > max) max = v
    const min = max - dynamicRangeDb
    data.mag_db.forEach((r, y) =>
      r.forEach((v, x) => {
        const [R, G, B] = color((v - min) / (max - min))
        const o = (y * cols + x) * 4
        img.data[o] = R
        img.data[o + 1] = G
        img.data[o + 2] = B
        img.data[o + 3] = 255
      }),
    )
    ctx.putImageData(img, 0, 0)
  }, [data, rows, cols, dynamicRangeDb, maxDb])

  const selRow = selectedIndex == null ? -1 : data.index.indexOf(selectedIndex)
  const rMax = data.range_m[cols - 1] ?? 0
  const tMax = data.elapsed_s[rows - 1] ?? 0

  return (
    <div className="waterfall">
      <div className="wf-plot">
        <div className="wf-ylabel">time →</div>
        <div className="wf-canvas-wrap">
          <canvas
            ref={canvas}
            style={height ? { height } : undefined}
            onClick={(e) => {
              if (!onPick) return
              const r = (e.currentTarget as HTMLCanvasElement).getBoundingClientRect()
              const row = Math.min(rows - 1, Math.floor(((e.clientY - r.top) / r.height) * rows))
              onPick(data.index[row])
            }}
          />
          {selRow >= 0 && <div className="wf-sel" style={{ top: `${((selRow + 0.5) / rows) * 100}%` }} />}
        </div>
      </div>
      <div className="wf-axis">
        <span>0 m</span>
        <span>distance in air (one-way)</span>
        <span>{rMax.toFixed(1)} m</span>
      </div>
      <p className="hint">
        {data.total_sweeps} sweeps over {tMax.toFixed(0)} s{data.step > 1 ? ` (every ${data.step}th shown)` : ''} ·
        top = start · colour = echo strength, {dynamicRangeDb} dB range{maxDb != null ? ` below ${maxDb.toFixed(0)} dB (shared scale)` : ''} ·
        background: {data.background ?? 'none'}{onPick ? ' · click a row to open that sweep' : ''}
      </p>
    </div>
  )
}
