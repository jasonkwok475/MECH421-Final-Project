import { useEffect, useMemo, useState } from 'react'
import { api, flattenFolders } from '../api'
import type { AScan, AScanOptions, LibraryNode, RefKind, SessionInfo, Status, Sweep, Waterfall as WF } from '../types'
import { FrequencyPlot } from './FrequencyPlot'
import { LineChart } from './LineChart'
import { ThicknessPanel } from './ThicknessPanel'
import { Waterfall } from './Waterfall'

interface Props {
  tree: LibraryNode | null
  status: Status | null
  ascanOptions: AScanOptions
  onRefresh: () => void
  onStatus: (s: Status) => void
  onOpen: (s: Sweep) => void
  onError: (m: string) => void
  onInfo: (m: string) => void
}

const parentOf = (p: string) => (p.includes('/') ? p.slice(0, p.lastIndexOf('/')) : '')
const join = (a: string, b: string) => (a ? `${a}/${b}` : b)
const icon = { folder: '📁', scan: '〰', session: '⏺' } as const

function findNode(n: LibraryNode | null, path: string): LibraryNode | null {
  if (!n) return null
  if (n.path === path) return n
  for (const c of n.children ?? []) {
    const f = findNode(c, path)
    if (f) return f
  }
  return null
}

export function LibraryTab({ tree, status, ascanOptions, onRefresh, onStatus, onOpen, onError, onInfo }: Props) {
  const [expanded, setExpanded] = useState<Set<string>>(new Set(['']))
  const [selPath, setSelPath] = useState<string>('')
  const [session, setSession] = useState<SessionInfo | null>(null)
  const [index, setIndex] = useState<number | null>(null)
  const [preview, setPreview] = useState<Sweep | null>(null)
  const [ascan, setAscan] = useState<AScan | null>(null)
  const [wf, setWf] = useState<WF | null>(null)
  const [wfRange, setWfRange] = useState(2)
  const [moveTo, setMoveTo] = useState('')
  const [useAvg, setUseAvg] = useState(true)

  const sel = useMemo(() => findNode(tree, selPath), [tree, selPath])
  const selType = sel?.type
  const folders = useMemo(() => (tree ? flattenFolders(tree) : []), [tree])
  const currentFolder = sel ? (sel.type === 'folder' ? sel.path : parentOf(sel.path)) : ''

  const guard = async (fn: () => Promise<unknown>, ok?: string) => {
    try {
      await fn()
      if (ok) onInfo(ok)
    } catch (e) {
      onError((e as Error).message)
    }
  }

  // Load session details when a session is selected.
  useEffect(() => {
    setSession(null)
    setWf(null)
    setPreview(null)
    setAscan(null)
    if (!selType || selType === 'folder') return
    if (selType === 'session') {
      api.session(selPath).then((s) => {
        setSession(s)
        setIndex(s.sweeps[0]?.index ?? null)
      }).catch((e) => onError(e.message))
    } else {
      setIndex(null)
    }
  }, [selPath, selType, onError])

  // Waterfall for sessions.
  useEffect(() => {
    if (!session || session.sweeps.length < 2) return
    api.waterfall(session.path, wfRange, true).then(setWf).catch((e) => onError(`Waterfall: ${e.message}`))
  }, [session, wfRange, onError, status?.references?.background?.id])

  // Preview the selected scan / session sweep.
  useEffect(() => {
    if (!selType || selType === 'folder') return
    if (selType === 'session' && index === null) return
    let alive = true
    api.load(selPath, selType === 'session' ? index : null)
      .then(async (sw) => {
        if (!alive) return
        setPreview(sw)
        const a = await api.ascan(sw.id, { ...ascanOptions, max_range_m: wfRange })
        if (alive) setAscan(a)
      })
      .catch((e) => alive && onError(e.message))
    return () => {
      alive = false
    }
  }, [selPath, selType, index, ascanOptions, wfRange, onError, status?.references?.background?.id, status?.references?.plate?.id])

  const toggle = (p: string) =>
    setExpanded((s) => {
      const n = new Set(s)
      if (n.has(p)) n.delete(p)
      else n.add(p)
      return n
    })

  const renderNode = (n: LibraryNode, depth: number): React.ReactNode => {
    const isOpen = expanded.has(n.path)
    return (
      <div key={n.path || 'root'}>
        <div
          className={`tree-row ${selPath === n.path ? 'selected' : ''}`}
          style={{ paddingLeft: 8 + depth * 14 }}
          onClick={() => {
            setSelPath(n.path)
            if (n.type === 'folder') toggle(n.path)
          }}
        >
          {n.type === 'folder' ? <span className="caret">{isOpen ? '▾' : '▸'}</span> : <span className="caret" />}
          <span className="ico">{icon[n.type]}</span>
          <span className="tname">{n.path === '' ? 'measurements' : n.name}</span>
          {n.type === 'session' && <span className="hint"> {n.meta?.sweep_count ?? 0}</span>}
        </div>
        {n.type === 'folder' && isOpen && n.children?.map((c) => renderNode(c, depth + 1))}
      </div>
    )
  }

  const avg = sel?.type === 'session' && useAvg
  const setRef = (k: RefKind) =>
    sel && guard(async () => onStatus(await api.setReferenceFromLibrary(k, sel.path, sel.type === 'session' ? index : null, avg)),
      `${k} ← ${sel.path}${sel.type === 'session' ? (avg ? ' (average)' : ` #${index}`) : ''}`)

  const refMatches = (src?: string) => {
    if (!src || !sel) return false
    if (avg) return src.startsWith(`${sel.path} (average`)
    return !!preview && src === preview.label
  }
  const isBg = refMatches(status?.references?.background?.source)
  const isPlate = refMatches(status?.references?.plate?.source)

  return (
    <div className="library">
      <section className="panel tree">
        <div className="row spread">
          <h2>Library</h2>
          <div className="row">
            <button className="ghost" title="Refresh" onClick={onRefresh}>↻</button>
            <button onClick={() => {
              const name = window.prompt(`New folder inside "${currentFolder || 'measurements'}":`)
              if (name) guard(async () => {
                await api.newFolder(join(currentFolder, name))
                setExpanded((s) => new Set(s).add(currentFolder))
                onRefresh()
              })
            }}>+ Folder</button>
          </div>
        </div>
        <div className="tree-list">{tree ? renderNode(tree, 0) : <p className="hint">Loading…</p>}</div>
        <p className="hint">〰 scan · ⏺ recording session (number = sweeps) · deleted items go to .trash</p>
      </section>

      <div className="library-main">
        {!sel || sel.type === 'folder' ? (
          <section className="panel empty">
            {sel ? `${sel.children?.length ?? 0} items in ${sel.path || 'measurements'}` : 'Select a scan or session'}
          </section>
        ) : (
          <>
            <section className="panel">
              <div className="row spread">
                <h2>{icon[sel.type]} {sel.name}</h2>
                <span className="hint">{sel.path}</span>
              </div>
              <div className="meta">
                <span>{sel.meta?.timestamp?.replace('T', ' ').slice(0, 19) ?? 'no timestamp'}</span>
                {sel.meta?.settings && (
                  <span>{(sel.meta.settings.start_hz / 1e6).toFixed(0)}–{(sel.meta.settings.stop_hz / 1e6).toFixed(0)} MHz · {sel.meta.settings.points} pts</span>
                )}
                {sel.type === 'session' && <span>{session?.sweeps.length ?? '…'} sweeps · interval {sel.meta?.interval_s ?? 0} s</span>}
                {sel.meta?.notes && <span>“{sel.meta.notes}”</span>}
              </div>
              {session && session.sweeps.length > 0 && (
                <label>
                  Sweep #{index} {session.sweeps.find((s) => s.index === index)?.elapsed_s.toFixed(1)} s
                  <input type="range" min={session.sweeps[0].index} max={session.sweeps[session.sweeps.length - 1].index}
                    value={index ?? 1} onChange={(e) => setIndex(+e.target.value)} />
                </label>
              )}
              {sel.type === 'session' && (
                <div className="row seg">
                  <span className="hint">Use</span>
                  <button className={useAvg ? 'active' : ''} onClick={() => setUseAvg(true)}>
                    Average of all {session?.sweeps.length ?? ''} sweeps
                  </button>
                  <button className={!useAvg ? 'active' : ''} onClick={() => setUseAvg(false)}>
                    Only sweep #{index}
                  </button>
                </div>
              )}
              <div className="row">
                <button className="primary" onClick={() => guard(async () => onOpen(await api.load(sel.path, index, avg)))}>
                  Open {avg ? 'average ' : ''}in Measure
                </button>
                <button onClick={() => setRef('background')} className={isBg ? 'active-ref' : ''}>
                  {isBg ? '✓ Background' : 'Use as background'}
                </button>
                <button onClick={() => setRef('plate')} className={isPlate ? 'active-ref' : ''}>
                  {isPlate ? '✓ Metal plate' : 'Use as metal plate'}
                </button>
              </div>
              <div className="row">
                <button onClick={() => {
                  const n = window.prompt('New name:', sel.name)
                  if (n && n !== sel.name) guard(async () => {
                    const r = await api.move(sel.path, parentOf(sel.path), n)
                    onRefresh()
                    setSelPath(r.path)
                  })
                }}>Rename</button>
                <select value={moveTo} onChange={(e) => setMoveTo(e.target.value)}>
                  <option value="">Move to…</option>
                  {folders.filter((f) => f !== parentOf(sel.path)).map((f) => (
                    <option key={f || 'root'} value={f || '/'}>{f || '(measurements root)'}</option>
                  ))}
                </select>
                <button disabled={!moveTo} onClick={() => guard(async () => {
                  const r = await api.move(sel.path, moveTo === '/' ? '' : moveTo)
                  setMoveTo('')
                  onRefresh()
                  setSelPath(r.path)
                }, 'Moved')}>Move</button>
                <button className="danger" onClick={() => {
                  if (window.confirm(`Move "${sel.path}" to the trash folder?`)) guard(async () => {
                    await api.trash(sel.path)
                    setSelPath(parentOf(sel.path))
                    onRefresh()
                  }, `Trashed ${sel.path}`)
                }}>Trash</button>
              </div>
            </section>

            {wf && (
              <section className="panel plot">
                <div className="row spread">
                  <h2>Session waterfall</h2>
                  <label className="inline">
                    Range [m]
                    <input type="number" min={0.5} step={0.5} value={wfRange} onChange={(e) => setWfRange(+e.target.value)} />
                  </label>
                </div>
                <Waterfall data={wf} selectedIndex={index} onPick={setIndex} />
              </section>
            )}

            {sel.type === 'session' && session && session.sweeps.length > 0 && (
              <ThicknessPanel key={sel.path} path={sel.path} tree={tree} onError={onError} />
            )}

            <FrequencyPlot sweep={preview} background={null} />
            {ascan && (
              <section className="panel plot">
                <div className="row spread">
                  <h2>A-scan</h2>
                  <span className={`tag ${ascan.background_subtracted ? 'ok' : 'warn'}`}>
                    {ascan.background_subtracted ? 'background subtracted' : 'raw (no background)'}
                  </span>
                </div>
                <LineChart series={[{ name: 'S11', x: ascan.range_m, y: ascan.mag_db, color: '#d9480f' }]}
                  xLabel="Distance in air (one-way) [m]" yLabel="Echo [dB]" height={240}
                  formatX={(v) => v.toFixed(2)} formatY={(v) => v.toFixed(0)} />
              </section>
            )}
          </>
        )}
      </div>
    </div>
  )
}
