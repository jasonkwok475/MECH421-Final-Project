import type { LibraryNode, RefKind, Status } from '../types'

interface Props {
  status: Status | null
  hasSweep: boolean
  savedItems: LibraryNode[]
  onSet: (k: RefKind) => void
  onSetFromLibrary: (k: RefKind, path: string, average: boolean) => void
  onClear: (k: RefKind) => void
}

const HELP: Record<RefKind, string> = {
  background: 'Antenna pointed at open sky / empty space. Subtracted from every sweep to remove antenna ringing.',
  plate: 'Metal plate where the ice surface will be. Used for ε from the surface echo and for the permittivity fit.',
}

export function ReferencePanel({ status, hasSweep, savedItems, onSet, onSetFromLibrary, onClear }: Props) {
  return (
    <section className="panel">
      <h2>References</h2>
      {(['background', 'plate'] as RefKind[]).map((k) => {
        const ref = status?.references?.[k]
        return (
          <div key={k} className="ref">
            <div className="row spread">
              <strong>{k === 'background' ? 'Background' : 'Metal plate'}</strong>
              <span className={`tag ${ref ? 'ok' : ''}`}>{ref ? `${ref.points} pts` : 'not set'}</span>
            </div>
            {ref && <p className="source" title={ref.source}>{ref.source}</p>}
            <p className="hint">{HELP[k]}</p>
            <div className="row">
              <button onClick={() => onSet(k)} disabled={!hasSweep}>Use current sweep</button>
              {ref && <button className="ghost" onClick={() => onClear(k)}>Clear</button>}
            </div>
            <select value="" onChange={(e) => {
              const p = e.target.value
              const n = savedItems.find((x) => x.path === p)
              if (n) onSetFromLibrary(k, p, n.type === 'session')
            }}>
              <option value="">Pick a saved scan…</option>
              {savedItems.map((n) => (
                <option key={n.path} value={n.path}>
                  {n.path}{n.type === 'session' ? ' (session average)' : ''}
                </option>
              ))}
            </select>
          </div>
        )
      })}
    </section>
  )
}
