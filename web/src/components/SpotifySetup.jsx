import { useState } from 'react'
import { saveSpotifyApp } from '../api'

export default function SpotifySetup({ redirectUri, onSaved, onCancel }) {
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  const save = async () => {
    setBusy(true)
    setError(null)
    try {
      await saveSpotifyApp({
        client_id: clientId.trim(),
        client_secret: clientSecret.trim(),
      })
      onSaved()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <p className="muted">
        Connect your <b>own</b> Spotify app so this reads your playlists. One-time setup:
      </p>
      <ol className="setup-steps muted small">
        <li>
          Open the{' '}
          <a href="https://developer.spotify.com/dashboard" target="_blank" rel="noreferrer">
            Spotify Developer Dashboard
          </a>{' '}
          and click <b>Create app</b>.
        </li>
        <li>Under “Which API/SDKs are you planning to use?”, tick <b>Web API</b>.</li>
        <li>Add this exact <b>Redirect URI</b>: <code>{redirectUri}</code></li>
        <li>Open the app's <b>Settings</b> and copy its Client ID and Client Secret below.</li>
      </ol>

      {error && <div className="banner banner-error">{error}</div>}

      <div className="form">
        <label>
          Client ID
          <input
            value={clientId}
            onChange={(e) => setClientId(e.target.value)}
            placeholder="e.g. 23c0…f0c"
            autoComplete="off"
          />
        </label>
        <label>
          Client Secret
          <input
            type="password"
            value={clientSecret}
            onChange={(e) => setClientSecret(e.target.value)}
            autoComplete="off"
          />
        </label>
        <div className="row">
          <button
            className="btn btn-primary"
            disabled={busy || !clientId.trim() || !clientSecret.trim()}
            onClick={save}
          >
            {busy ? 'Saving…' : 'Save & continue'}
          </button>
          {onCancel && (
            <button className="btn" onClick={onCancel}>Cancel</button>
          )}
        </div>
        <p className="muted small">
          Stored locally on this computer only. The redirect URI above must match
          exactly, and the account you log in with must be allowed on the app
          (its creator is automatically; add others under User Management).
        </p>
      </div>
    </div>
  )
}
