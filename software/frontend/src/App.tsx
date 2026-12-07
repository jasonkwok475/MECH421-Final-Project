import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, flattenFolders, flattenLibrary } from './api'
import { AScanPanel } from './components/AScanPanel'
import { ConnectionPanel } from './components/ConnectionPanel'
import { FrequencyPlot } from './components/FrequencyPlot'
import { CompareTab } from './components/CompareTab'
import { LibraryTab } from './components/LibraryTab'
import { ThicknessTab } from './components/ThicknessTab'
import { MockScenePanel } from './components/MockScenePanel'
import { PermittivityTab } from './components/PermittivityTab'
import { RecordingPanel } from './components/RecordingPanel'
import { ReferencePanel } from './components/ReferencePanel'
import { SavePanel } from './components/SavePanel'
import { SweepPanel } from './components/SweepPanel'
import type { AScan, AScanOptions, LibraryNode, RecordingStatus, RefKind, Status, Sweep, SweepSettings } from './types'

interface LogLine {
  t: string
  kind: 'info' | 'error'
  msg: string
}

type Tab = 'measure' | 'library' | 'compare' | 'thickness' | 'permittivity'
const TAB_NAMES: Record<Tab, string> = { measure: 'Measure', library: 'Library', compare: 'Compare', thickness: 'Thickness', permittivity: 'Permittivity' }

const DEFAULT_SWEEP: SweepSettings = { start_hz: 500e6, stop_hz: 1500e6, points: 101, averages: 1 }
const DEFAULT_ASCAN: AScanOptions = {
  param: 's11', subtract_background: true, use_plate_for_eps: true, window: 'hann',
  gate_ns: 0, eps_r: 3.2, max_range_m: 3, min_sep_ns: 0.6,
}

export default function App() {
  const [tab, setTab] = useState<Tab>('measure')
  const [status, setStatus] = useState<Status | null>(null)
  const [settings, setSettings] = useState(DEFAULT_SWEEP)
  const [sweep, setSweep] = useState<Sweep | null>(null)
  const [ascanOpts, setAscanOpts] = useState(DEFAULT_ASCAN)
  const [ascan, setAscan] = useState<AScan | null>(null)
  const [busy, setBusy] = useState(false)
  const [continuous, setContinuous] = useState(false)
  const [log, setLog] = useState<LogLine[]>([])
  const [tree, setTree] = useState<LibraryNode | null>(null)
  const [recording, setRecording] = useState<RecordingStatus | null>(null)
  const continuousRef = useRef(false)
  const lastRecSweep = useRef<string | null>(null)

  const push = useCallback((kind: LogLine['kind'], msg: string) => {
    setLog((l) => [{ t: new Date().toLocaleTimeString(), kind, msg }, ...l].slice(0, 80))
  }, [])
  const onError = useCallback((m: string) => push('error', m), [push])
  const onInfo = useCallback((m: string) => push('info', m), [push])

  const refreshTree = useCallback(() => {
    api.library().then(setTree).catch(() => {})
  }, [])

  useEffect(() => {
    api.status().then((s) => {
      setStatus(s)
      setRecording(s.recording)
    }).catch((e) => onError(`Backend not reachable: ${e.message}`))
    refreshTree()
  }, [onError, refreshTree])

  // Background subtraction reference sweep (for the frequency plot overlay).
  const [background, setBackground] = useState<Sweep | null>(null)
  const bgId = status?.references?.background?.id
  useEffect(() => {
    if (!bgId) {
      setBackground(null)
      return
    }
    api.getSweep(bgId).then(setBackground).catch(() => setBackground(null))
  }, [bgId])

  // Recompute the A-scan whenever the sweep, the options or the references change.
  const refKey = `${bgId}|${status?.references?.plate?.id}`
  useEffect(() => {
    if (!sweep) return
    api.ascan(sweep.id, ascanOpts).then(setAscan).catch((e) => onError(`A-scan: ${e.message}`))
  }, [sweep, ascanOpts, refKey, onError])

  const doSweep = useCallback(async () => {
    setBusy(true)
    try {
      setSweep(await api.sweep(settings))
      return true
    } catch (e) {
      onError(`Sweep failed: ${(e as Error).message}`)
      return false
    } finally {
      setBusy(false)
    }
  }, [settings, onError])

  // Unsaved live preview loop (the recording session is the saved version).
  useEffect(() => {
    continuousRef.current = continuous
    if (!continuous) return
    let alive = true
    ;(async () => {
      while (alive && continuousRef.current) {
        if (!(await doSweep())) {
          setContinuous(false)
          break
        }
      }
    })()
    return () => {
      alive = false
    }
  }, [continuous, doSweep])

  // While recording: poll the session and show its newest sweep live.
  const recActive = !!recording?.active
  useEffect(() => {
    if (!recActive) return
    const id = setInterval(async () => {
      try {
        const r = await api.activeSession()
        if (!('path' in r)) return
        setRecording(r)
        if (r.last_sweep_id && r.last_sweep_id !== lastRecSweep.current) {
          lastRecSweep.current = r.last_sweep_id
          setSweep(await api.getSweep(r.last_sweep_id))
        }
        if (!r.active) {
          onInfo(`Recording finished: ${r.count} sweeps in ${r.path}${r.error ? ` (error: ${r.error})` : ''}`)
          refreshTree()
        }
      } catch (e) {
        onError(`Recording status: ${(e as Error).message}`)
      }
    }, 1000)
    return () => clearInterval(id)
  }, [recActive, onError, onInfo, refreshTree])

  const refreshRecording = useCallback(async () => {
    const r = await api.activeSession()
    setRecording('path' in r ? r : null)
    refreshTree()
  }, [refreshTree])

  const setRef = async (kind: RefKind) => {
    if (!sweep) return
    try {
      setStatus(await api.setReference(kind, sweep.id))
      onInfo(`${kind} ← ${sweep.label ?? `sweep ${sweep.id}`}`)
    } catch (e) {
      onError((e as Error).message)
    }
  }
  const setRefFromLibrary = async (kind: RefKind, path: string, average: boolean) => {
    try {
      setStatus(await api.setReferenceFromLibrary(kind, path, null, average))
      onInfo(`${kind} ← ${path}${average ? ' (average)' : ''}`)
    } catch (e) {
      onError((e as Error).message)
    }
  }
  const clearRef = async (kind: RefKind) => setStatus(await api.clearReference(kind))

  const connected = !!status?.connected
  const folders = useMemo(() => (tree ? flattenFolders(tree) : []), [tree])
  const savedItems = useMemo(() => (tree ? flattenLibrary(tree) : []), [tree])

  return (
    <div className="app">
      <header>
        <h1>MECH 421 Ice Radar</h1>
        <nav className="tabs main-tabs">
          {(['measure', 'library', 'compare', 'thickness', 'permittivity'] as Tab[]).map((t) => (
            <button key={t} className={tab === t ? 'active' : ''} onClick={() => { setTab(t); if (t !== 'measure') refreshTree() }}>
              {TAB_NAMES[t]}
            </button>
          ))}
        </nav>
        <span className="sub">
          {connected ? `● ${status?.port}` : '○ not connected'}
          {recActive && <b className="rec-dot"> ● REC {recording?.count}</b>}
        </span>
      </header>

      {tab === 'measure' && (
        <div className="measure">
          <aside>
            <ConnectionPanel status={status}
              onStatus={(s) => { setStatus(s); onInfo(s.connected ? `Connected to ${s.port}` : 'Disconnected') }}
              onSync={setStatus} onError={onError} />
            {status?.kind === 'mock' && <MockScenePanel onError={onError} />}
            <SweepPanel settings={settings} onChange={setSettings} onSweep={doSweep} continuous={continuous}
              onContinuous={setContinuous} busy={busy} disabled={!connected || recActive} />
            <RecordingPanel settings={settings} recording={recording} folders={folders}
              disabled={!connected || continuous} onChange={refreshRecording} onError={onError} onInfo={onInfo} />
            <ReferencePanel status={status} hasSweep={!!sweep} savedItems={savedItems}
              onSet={setRef} onSetFromLibrary={setRefFromLibrary} onClear={clearRef} />
            <SavePanel sweep={sweep} folders={folders} onSaved={refreshTree} onError={onError} onInfo={onInfo} />
          </aside>
          <main>
            <FrequencyPlot sweep={sweep} background={background} />
            <AScanPanel ascan={ascan} options={ascanOpts} onOptions={setAscanOpts} />
            <LogPanel log={log} />
          </main>
        </div>
      )}

      {tab === 'library' && (
        <div className="page">
          <LibraryTab tree={tree} status={status} ascanOptions={ascanOpts} onRefresh={refreshTree}
            onStatus={setStatus} onError={onError} onInfo={onInfo}
            onOpen={(s) => { setSweep(s); setTab('measure'); onInfo(`Opened ${s.label}`) }} />
          <LogPanel log={log} />
        </div>
      )}

      {tab === 'compare' && (
        <div className="page">
          <CompareTab status={status} tree={tree} onError={onError} />
          <LogPanel log={log} />
        </div>
      )}

      {tab === 'thickness' && (
        <div className="page">
          <ThicknessTab tree={tree} onError={onError} onInfo={onInfo} />
          <LogPanel log={log} />
        </div>
      )}

      {tab === 'permittivity' && (
        <div className="page">
          <PermittivityTab status={status} sweep={sweep} tree={tree} onError={onError} />
          <LogPanel log={log} />
        </div>
      )}
    </div>
  )
}

function LogPanel({ log }: { log: LogLine[] }) {
  return (
    <section className="panel log">
      <h2>Log</h2>
      {log.length === 0 && <p className="hint">Messages appear here.</p>}
      {log.map((l, i) => (
        <div key={i} className={l.kind}><span>{l.t}</span> {l.msg}</div>
      ))}
    </section>
  )
}
