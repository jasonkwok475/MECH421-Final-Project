import { useState } from 'react'
import { api } from '../api'
import type { RecordingStatus, SweepSettings } from '../types'

interface Props {
  settings: SweepSettings
  recording: RecordingStatus | null
  folders: string[]
  disabled: boolean
  onChange: () => void
  onError: (m: string) => void
  onInfo: (m: string) => void
}

const fmtTime = (s: number | null | undefined) => {
  if (s === null || s === undefined) return '—'
  const m = Math.floor(s / 60)
  return `${m}:${String(Math.floor(s % 60)).padStart(2, '0')}`
}

/** Continuous recording: the backend sweeps in a loop and saves every sweep into a session folder. */
export function RecordingPanel({ settings, recording, disabled, onChange, onError, onInfo }: Props) {
  const [name, setName] = useState('session')
  const [folder, setFolder] = useState('')
  const [notes, setNotes] = useState('')
  const [interval, setInterval_] = useState(0)
  const [maxSweeps, setMaxSweeps] = useState<number | ''>('')
  const [maxMin, setMaxMin] = useState<number | ''>('')
  const [saveRefs, setSaveRefs] = useState(true)
  const [busy, setBusy] = useState(false)
  const active = !!recording?.active

  const start = async () => {
    setBusy(true)
    try {
      const r = await api.startSession({
        name, folder, notes, sweep: settings, interval_s: interval,
        max_sweeps: maxSweeps === '' ? null : maxSweeps,
        max_duration_s: maxMin === '' ? null : maxMin * 60,
        save_references: saveRefs,
      })
      onInfo(`Recording into ${r.path}`)
      onChange()
    } catch (e) {
      onError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const stop = async () => {
    setBusy(true)
    try {
      const r = await api.stopSession()
      onInfo(`Stopped ${r.path}: ${r.count} sweeps saved`)
      onChange()
    } catch (e) {
      onError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className={`panel ${active ? 'recording' : ''}`}>
      <div className="row spread">
        <h2>Record session</h2>
        {active && <span className="tag rec">● REC</span>}
      </div>
      {!active && (
        <>
          <div className="grid2">
            <label>
              Session name
              <input value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              Folder
              <input list="library-folders" value={folder} placeholder="(root)" onChange={(e) => setFolder(e.target.value)} />
            </label>
            <label>
              Interval [s]
              <input type="number" min={0} step={0.5} value={interval} onChange={(e) => setInterval_(+e.target.value)} />
            </label>
            <label>
              Stop after [sweeps]
              <input type="number" min={1} placeholder="∞" value={maxSweeps}
                onChange={(e) => setMaxSweeps(e.target.value === '' ? '' : Math.round(+e.target.value))} />
            </label>
            <label>
              Stop after [min]
              <input type="number" min={0.1} step={1} placeholder="∞" value={maxMin}
                onChange={(e) => setMaxMin(e.target.value === '' ? '' : +e.target.value)} />
            </label>
          </div>
          <label>
            Notes
            <input value={notes} placeholder="setup, ice, height…" onChange={(e) => setNotes(e.target.value)} />
          </label>
          <label className="check">
            <input type="checkbox" checked={saveRefs} onChange={(e) => setSaveRefs(e.target.checked)} />
            Save current background/plate with the session
          </label>
          <p className="hint">Interval 0 = sweep back to back. Uses the sweep settings above.</p>
        </>
      )}
      {recording && (
        <div className="rec-status">
          <div><span>Session</span><b>{recording.path}</b></div>
          <div><span>Sweeps</span><b>{recording.count}{recording.max_sweeps ? ` / ${recording.max_sweeps}` : ''}</b></div>
          <div><span>Elapsed</span><b>{active ? fmtTime(recording.elapsed_s) : 'done'}</b></div>
        </div>
      )}
      {recording?.error && <p className="warning">Stopped with error: {recording.error}</p>}
      {recording && !active && recording.stop_reason && !recording.error && (
        <p className="hint">Last session {recording.stop_reason}.</p>
      )}
      {active ? (
        <button className="danger" onClick={stop} disabled={busy}>Stop recording</button>
      ) : (
        <button className="primary" onClick={start} disabled={disabled || busy || !name.trim()}>Start recording</button>
      )}
    </section>
  )
}
