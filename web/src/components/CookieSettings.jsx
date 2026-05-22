import { useState } from 'react'
import { saveSettings } from '../api'

const BROWSERS = ['chrome', 'edge', 'firefox', 'brave', 'opera', 'vivaldi']

export default function CookieSettings({ value, onChanged }) {
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState(false)

  const change = async (e) => {
    const v = e.target.value
    setBusy(true)
    setSaved(false)
    try {
      await saveSettings({ cookies_browser: v || null })
      await onChanged()
      setSaved(true)
      setTimeout(() => setSaved(false), 2000)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="panel">
      <h2>YouTube login <span className="muted small">(optional)</span></h2>
      <p className="muted small">
        Age-restricted tracks need a YouTube login. Pick a browser you're signed
        into YouTube on and the downloader will borrow its cookies. Leave as
        “None” if you don't need it.
      </p>
      <div className="row">
        <select className="select" value={value || ''} onChange={change} disabled={busy}>
          <option value="">None</option>
          {BROWSERS.map((b) => (
            <option key={b} value={b}>{b[0].toUpperCase() + b.slice(1)}</option>
          ))}
        </select>
        {busy && <span className="muted small">Saving…</span>}
        {saved && <span className="muted small">Saved ✓</span>}
      </div>
      <p className="muted small">
        Tip: close that browser before downloading if cookie reading fails.
      </p>
    </section>
  )
}
