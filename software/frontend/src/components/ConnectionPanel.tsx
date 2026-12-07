import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { PortInfo, Status } from '../types'

interface Props {
  status: Status | null
  onStatus: (s: Status) => void
  /** Stable setter used for silent background re-syncs (no log line). */
  onSync: (s: Status) => void
  onError: (msg: string) => void
}

type PortState = 'loading' | 'ok' | 'backend-down' | 'error'

export function ConnectionPanel({ status, onStatus, onSync, onError }: Props) {
  const [ports, setPorts] = useState<PortInfo[]>([])
  const [port, setPort] = useState('')
  const [maxPts, setMaxPts] = useState(101)
  const [busy, setBusy] = useState(false)
  const [portState, setPortState] = useState<PortState>('loading')
  const [portError, setPortError] = useState('')

  const refresh = useCallback(async () => {
    try {
      const p = await api.ports()
      setPorts(p)
      setPortState('ok')
      setPort((cur) => (cur && p.some((x) => x.device === cur) ? cur : (p[0]?.device ?? '')))
      // When the backend comes back after a restart, re-sync the connection status too.
      api.status().then(onSync).catch(() => {})
    } catch (e) {
      const msg = (e as Error).message
      // Vite answers 5xx with an empty body when nothing listens on :8000.
      const down = /^50[0234]\b/.test(msg) || /Failed to fetch|NetworkError/i.test(msg)
      setPortState(down ? 'backend-down' : 'error')
      setPortError(msg)
    }
  }, [onSync])

  // Poll while disconnected: picks up the backend starting late (make dev starts the GUI
  // first) and a NanoVNA being plugged in / switched on.
  useEffect(() => {
    if (status?.connected) return
    refresh()
    const id = setInterval(refresh, 3000)
    return () => clearInterval(id)
  }, [status?.connected, refresh])

  const run = async (fn: () => Promise<Status>) => {
    setBusy(true)
    try {
      onStatus(await fn())
    } catch (e) {
      onError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const info = status?.info as { version?: string; info?: string[] } | null | undefined
  const realPorts = ports.filter((p) => p.device !== 'mock')

  return (
    <section className="panel">
      <h2>Connection</h2>
      <label>
        Port
        <div className="row">
          <select value={port} onChange={(e) => setPort(e.target.value)} disabled={status?.connected}>
            {ports.map((p) => (
              <option key={p.device} value={p.device}>
                {p.device} {p.likely_nanovna ? '★ NanoVNA' : ''} {p.description && `– ${p.description}`}
              </option>
            ))}
          </select>
          <button className="ghost" onClick={refresh} disabled={status?.connected} title="Rescan ports">↻</button>
        </div>
      </label>
      {portState === 'backend-down' && (
        <p className="warning">Backend not reachable on :8000 – start it with <code>make backend</code> (retrying…)</p>
      )}
      {portState === 'error' && <p className="warning">Port scan failed: {portError}</p>}
      {portState === 'ok' && realPorts.length === 0 && !status?.connected && (
        <p className="warning">No serial ports found – is the NanoVNA switched on and plugged in? (rescanning…)</p>
      )}
      <label>
        Max points per scan
        <select value={maxPts} onChange={(e) => setMaxPts(+e.target.value)} disabled={status?.connected}>
          <option value={101}>101 (NanoVNA-H)</option>
          <option value={401}>401 (H4, DiSlord firmware)</option>
        </select>
      </label>
      {status?.connected ? (
        <button onClick={() => run(api.disconnect)} disabled={busy}>Disconnect</button>
      ) : (
        <button className="primary" onClick={() => run(() => api.connect(port, maxPts))} disabled={busy || !port}>
          {busy ? 'Connecting…' : 'Connect'}
        </button>
      )}
      <p className={`status ${status?.connected ? 'ok' : ''}`}>
        {status?.connected
          ? `Connected: ${status.port} (${status.kind}) · firmware ${info?.version ?? '?'}`
          : 'Not connected'}
      </p>
    </section>
  )
}
