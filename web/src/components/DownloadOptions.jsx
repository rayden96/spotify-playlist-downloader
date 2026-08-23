import { useState } from 'react'
import { saveSettings } from '../api'

/**
 * Job-wide download settings: how many tracks run at once and whether the
 * BPM/key pass runs afterwards. Saved server-side so they stick between runs.
 */
export default function DownloadOptions({ config, onChanged }) {
  const [busy, setBusy] = useState(false)
  const concurrency = config?.concurrency ?? 4
  const max = config?.max_concurrency ?? 8
  const analyze = config?.analyze !== false

  const save = async (patch) => {
    setBusy(true)
    try {
      await saveSettings(patch)
      await onChanged()
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel">
      <h2>Download options</h2>
      <div className="opt-row">
        <label className="opt">
          <span className="opt-title">Parallel downloads</span>
          <select
            className="select"
            value={concurrency}
            disabled={busy}
            onChange={(e) => save({ concurrency: Number(e.target.value) })}
          >
            {Array.from({ length: max }, (_, i) => i + 1).map((n) => (
              <option key={n} value={n}>
                {n} at a time
              </option>
            ))}
          </select>
          <span className="muted small">
            Higher is faster; very high can make YouTube throttle you.
          </span>
        </label>

        <label className="opt">
          <span className="opt-title">BPM &amp; key analysis</span>
          <span className="check-row">
            <input
              type="checkbox"
              checked={analyze}
              disabled={busy}
              onChange={(e) => save({ analyze: e.target.checked })}
            />
            <span>{analyze ? 'On' : 'Off — download only'}</span>
          </span>
          <span className="muted small">
            Off skips the slow librosa pass. You can still set BPM by hand in the
            Build tab.
          </span>
        </label>
      </div>
    </section>
  )
}
