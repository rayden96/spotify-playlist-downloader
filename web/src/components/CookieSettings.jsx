import { useState } from 'react'
import { saveSettings, pickFile, testYoutube, updateYtdlp } from '../api'

const BROWSERS = ['chrome', 'edge', 'firefox', 'brave', 'opera', 'vivaldi']

/**
 * YouTube / SoundCloud sign-in. Two ways in:
 *  - a cookies.txt export (works while the browser is open, survives Chrome's
 *    app-bound cookie encryption) — the reliable option, so it wins if set;
 *  - reading cookies straight out of an installed browser.
 * Plus a live test and a yt-dlp updater, since a stale yt-dlp is the usual
 * cause of "HTTP Error 403: Forbidden".
 */
export default function CookieSettings({ config, onChanged }) {
  const [busy, setBusy] = useState('')
  const [saved, setSaved] = useState(false)
  const [test, setTest] = useState(null)
  const [note, setNote] = useState('')

  const browser = config?.cookies_browser || ''
  const cookiesFile = config?.cookies_file || ''
  const fileOk = config?.cookies_file_ok
  const mode = config?.cookies_mode || 'none'

  const flashSaved = () => {
    setSaved(true)
    setTimeout(() => setSaved(false), 2000)
  }

  const save = async (patch, tag) => {
    setBusy(tag)
    setTest(null)
    try {
      await saveSettings(patch)
      await onChanged()
      flashSaved()
    } catch (e) {
      setNote(e.message)
    } finally {
      setBusy('')
    }
  }

  const chooseFile = async () => {
    setBusy('file')
    try {
      const { path } = await pickFile()
      if (path) await save({ cookies_file: path }, 'file')
    } catch (e) {
      setNote(e.message)
    } finally {
      setBusy('')
    }
  }

  const runTest = async () => {
    setBusy('test')
    setNote('')
    try {
      setTest(await testYoutube())
    } catch (e) {
      setTest({ ok: false, detail: e.message })
    } finally {
      setBusy('')
    }
  }

  const runUpdate = async () => {
    setBusy('update')
    setNote('')
    try {
      const r = await updateYtdlp()
      setNote(
        `yt-dlp updated (was ${r.before}). Restart the app (close the run.bat ` +
          `window and start it again) for the new version to load.`
      )
      await onChanged()
    } catch (e) {
      setNote(e.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <section className="panel">
      <h2>
        YouTube login <span className="muted small">(fixes 403s &amp; age-restricted tracks)</span>
      </h2>

      <div className="auth-state">
        <span className={`badge badge-${mode === 'none' ? 'skipped' : 'ok'}`}>
          {mode === 'file' ? 'cookies.txt' : mode === 'browser' ? `${browser} cookies` : 'signed out'}
        </span>
        <span className="muted small">yt-dlp {config?.ytdlp_version || '?'}</span>
        <button className="btn sm" onClick={runTest} disabled={!!busy}>
          {busy === 'test' ? 'Testing…' : 'Test'}
        </button>
        <button className="btn sm" onClick={runUpdate} disabled={!!busy}>
          {busy === 'update' ? 'Updating…' : 'Update yt-dlp'}
        </button>
        {saved && <span className="muted small">Saved ✓</span>}
      </div>

      {test && (
        <div className={`banner ${test.ok ? 'banner-ok' : 'banner-error'}`}>
          {test.ok ? '✓ ' : '✗ '}
          {test.detail}
        </div>
      )}
      {note && <div className="banner banner-info">{note}</div>}

      <div className="opt-row">
        <label className="opt">
          <span className="opt-title">cookies.txt file (recommended)</span>
          <span className="row">
            <button className="btn" onClick={chooseFile} disabled={!!busy}>
              {cookiesFile ? 'Change…' : 'Choose file…'}
            </button>
            {cookiesFile && (
              <button
                className="btn btn-ghost"
                onClick={() => save({ cookies_file: null }, 'file')}
                disabled={!!busy}
              >
                Clear
              </button>
            )}
          </span>
          {cookiesFile ? (
            <span className={fileOk ? 'muted small' : 'small warn-text'}>
              <code>{cookiesFile}</code>
              {!fileOk && ' — file is missing'}
            </span>
          ) : (
            <span className="muted small">
              Export with a “Get cookies.txt” browser extension while signed in to
              YouTube, then pick the file here. This keeps working with the browser
              open, unlike reading its cookie database.
            </span>
          )}
        </label>

        <label className="opt">
          <span className="opt-title">
            Or borrow cookies from a browser {cookiesFile && <em className="muted">(unused while a file is set)</em>}
          </span>
          <select
            className="select"
            value={browser}
            disabled={!!busy}
            onChange={(e) => save({ cookies_browser: e.target.value || null }, 'browser')}
          >
            <option value="">None</option>
            {BROWSERS.map((b) => (
              <option key={b} value={b}>
                {b[0].toUpperCase() + b.slice(1)}
              </option>
            ))}
          </select>
          <span className="muted small">
            Chrome must be fully closed (and recent Chrome versions encrypt cookies
            so this can fail anyway) — Firefox works best here.
          </span>
        </label>
      </div>

      <p className="muted small">
        Downloads never fail just because cookies can't be read: the track is
        retried signed-out, then on other YouTube player clients, which is what
        clears most <code>HTTP 403</code> errors.
      </p>
    </section>
  )
}
