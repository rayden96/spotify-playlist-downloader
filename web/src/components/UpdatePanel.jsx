import { useState } from 'react'
import { checkUpdate, applyUpdate } from '../api'

/**
 * Update the app from GitHub Releases.
 *
 * The app ships as a zip rather than an installer, so updating downloads the
 * newest release zip and unpacks it over the install. Downloads, sets,
 * settings and credentials are on a protected list in updater.py and are never
 * overwritten, so the worst case is a restart.
 */
export default function UpdatePanel({ version }) {
  const [state, setState] = useState(null) // check result
  const [busy, setBusy] = useState('')
  const [done, setDone] = useState(null)
  const [error, setError] = useState('')

  const check = async () => {
    setBusy('check')
    setError('')
    setDone(null)
    try {
      setState(await checkUpdate())
    } catch (e) {
      setError(e.message)
      setState(null)
    } finally {
      setBusy('')
    }
  }

  const install = async () => {
    setBusy('apply')
    setError('')
    try {
      setDone(await applyUpdate())
      setState(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <section className="panel">
      <div className="panel-head">
        <h2>App version</h2>
        <div className="auth-state" style={{ marginBottom: 0 }}>
          <span className="badge badge-ok">v{version || '?'}</span>
          <button className="btn sm" onClick={check} disabled={!!busy}>
            {busy === 'check' ? 'Checking…' : 'Check for updates'}
          </button>
        </div>
      </div>

      {error && <div className="banner banner-error">{error}</div>}

      {state && !state.update_available && (
        <div className="banner banner-ok">
          You're on the latest version ({state.current}).
        </div>
      )}

      {state && state.update_available && (
        <div className="upd">
          <div className="banner banner-info">
            <b>{state.latest}</b> is available — you have {state.current}.
          </div>
          {state.notes && <pre className="upd-notes">{state.notes}</pre>}
          <div className="row">
            <button className="btn btn-primary" onClick={install} disabled={!!busy}>
              {busy === 'apply' ? 'Installing…' : `Download & install ${state.latest}`}
            </button>
            {state.release_url && (
              <a className="btn btn-ghost" href={state.release_url} target="_blank" rel="noreferrer">
                View on GitHub
              </a>
            )}
          </div>
          <p className="muted small">
            Your downloads, sets, settings and logins are never touched — only
            the app's own files are replaced.
          </p>
        </div>
      )}

      {done && (
        <div className="banner banner-ok">
          Updated {done.from} → {done.to}. {done.updated.length} file
          {done.updated.length === 1 ? '' : 's'} replaced
          {done.added.length ? `, ${done.added.length} added` : ''}.
          <b> Close the run.bat window and start it again</b> to load the new
          version.
        </div>
      )}
    </section>
  )
}
