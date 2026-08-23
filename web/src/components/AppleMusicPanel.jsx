import { useState } from 'react'
import { getApplePlaylist } from '../api'

/**
 * Apple Music playlists via a public share link.
 *
 * Apple's official API (MusicKit) needs a paid Apple Developer membership, so
 * instead we read the public music.apple.com page for a shared playlist or
 * album — no account, no key. Private playlists have to be shared first, which
 * the error message from the backend explains.
 */
export default function AppleMusicPanel({ onDownload, busy }) {
  const [url, setUrl] = useState('')
  const [info, setInfo] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const load = async (e) => {
    e?.preventDefault()
    if (!url.trim()) return
    setLoading(true)
    setError('')
    setInfo(null)
    try {
      setInfo(await getApplePlaylist(url.trim()))
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div>
      <p className="muted small">
        Paste a link to an Apple Music playlist or album. Your own playlists need
        to be shared first: open the playlist in Apple Music → the “…” menu →
        <b> Share Playlist</b>, then copy that link. No Apple ID or subscription
        is needed here — only the track names are read, and the audio comes from
        the same YouTube/SoundCloud sources as everything else.
      </p>

      <form className="search-bar" onSubmit={load}>
        <input
          className="search grow"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://music.apple.com/us/playlist/…/pl.xxxxxxxx"
        />
        <button className="btn" type="submit" disabled={loading || !url.trim()}>
          {loading ? 'Loading…' : 'Load playlist'}
        </button>
      </form>

      {error && <div className="banner banner-error">{error}</div>}

      {info && (
        <div className="am-preview">
          <div
            className="am-art"
            style={info.image ? { backgroundImage: `url(${info.image})` } : undefined}
          >
            {!info.image && <span className="cover-fallback"></span>}
          </div>
          <div className="am-main">
            <div className="am-title">{info.name}</div>
            <div className="muted small">
              {info.tracks_total} tracks · {info.kind === 'album' ? 'album' : 'playlist'}
            </div>
            <ul className="am-tracks">
              {info.preview.map((t, i) => (
                <li key={i} className="muted small">
                  {t.artist ? `${t.artist} — ${t.name}` : t.name}
                </li>
              ))}
              {info.tracks_total > info.preview.length && (
                <li className="muted small">
                  …and {info.tracks_total - info.preview.length} more
                </li>
              )}
            </ul>
            {info.truncated && (
              <div className="banner banner-info">
                Apple's page only listed {info.tracks_total} of {info.reported_total}{' '}
                tracks, so only those will download.
              </div>
            )}
            <button
              className="btn btn-primary"
              disabled={busy}
              onClick={() => onDownload({ url: info.url, name: info.name })}
            >
              Download {info.tracks_total} tracks
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
