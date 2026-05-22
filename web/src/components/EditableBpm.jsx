import { useState } from 'react'
import { bpmWarning, suggestedBpm } from '../bpm'
import { setTrackBpm } from '../api'

// BPM cell that can be corrected in place. Click the number to edit; click the
// warning icon to edit pre-filled with the suggested half/double value.
export default function EditableBpm({ track, onChange }) {
  const [editing, setEditing] = useState(false)
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)

  const warn = bpmWarning(track.bpm)
  const suggestion = suggestedBpm(track.bpm)

  const startEdit = (initial) => {
    setValue(String(initial ?? track.bpm ?? ''))
    setEditing(true)
  }

  const save = async () => {
    const n = parseInt(value, 10)
    if (!n || n < 20 || n > 400) { setEditing(false); return }
    if (n === track.bpm) { setEditing(false); return }
    setBusy(true)
    try {
      await setTrackBpm({ rel_path: track.rel_path, bpm: n })
      onChange(track.rel_path, n)
      setEditing(false)
    } catch {
      /* keep editing so the value isn't lost */
    } finally {
      setBusy(false)
    }
  }

  if (editing) {
    return (
      <span className="bpm-edit">
        <input
          type="number"
          autoFocus
          value={value}
          disabled={busy}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') save()
            else if (e.key === 'Escape') setEditing(false)
          }}
        />
        <button className="icon-btn xs" disabled={busy} onClick={save} aria-label="Save">✓</button>
        <button className="icon-btn xs ghost" disabled={busy} onClick={() => setEditing(false)} aria-label="Cancel">✕</button>
      </span>
    )
  }

  return (
    <span className="bpm-cell">
      <button className="bpm-value" title="Click to edit BPM" onClick={() => startEdit(track.bpm)}>
        {track.bpm ?? '–'}
      </button>
      {warn && (
        <span
          className="bpm-warn"
          role="button"
          tabIndex={0}
          title={`${warn} Click to set ${suggestion}.`}
          onClick={() => startEdit(suggestion)}
          onKeyDown={(e) => { if (e.key === 'Enter') startEdit(suggestion) }}
        >⚠</span>
      )}
    </span>
  )
}
