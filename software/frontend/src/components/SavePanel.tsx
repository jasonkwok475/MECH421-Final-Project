import { useState } from 'react'
import { api } from '../api'
import type { Sweep } from '../types'

interface Props {
  sweep: Sweep | null
  folders: string[]
  onSaved: () => void
  onError: (m: string) => void
  onInfo: (m: string) => void
}

/** Save the current sweep as a single scan into a library folder. */
export function SavePanel({ sweep, folders, onSaved, onError, onInfo }: Props) {
  const [name, setName] = useState('')
  const [folder, setFolder] = useState('')
  const [notes, setNotes] = useState('')

  const save = async () => {
    if (!sweep) return
    try {
      const r = await api.save(name, folder, sweep.id, notes)
      onInfo(`Saved ${r.path}`)
      setName('')
      setNotes('')
      onSaved()
    } catch (e) {
      onError((e as Error).message)
    }
  }

  return (
    <section className="panel">
      <h2>Save scan</h2>
      <label>
        Name
        <input value={name} placeholder="e.g. tub_ice_30cm_h20" onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        Folder
        <input list="library-folders" value={folder} placeholder="(library root) or e.g. lab/day1"
          onChange={(e) => setFolder(e.target.value)} />
      </label>
      <datalist id="library-folders">
        {folders.filter(Boolean).map((f) => <option key={f} value={f} />)}
      </datalist>
      <label>
        Notes
        <input value={notes} placeholder="height, ice type, temperature…" onChange={(e) => setNotes(e.target.value)} />
      </label>
      <button onClick={save} disabled={!sweep || !name.trim()}>Save current sweep (.s2p)</button>
    </section>
  )
}
