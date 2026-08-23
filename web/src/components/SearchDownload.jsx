import { useState } from 'react'
import { searchTracks } from '../api'

const SOURCES = [
  { id: 'youtube', label: 'YouTube' },
  { id: 'soundcloud', label: 'SoundCloud' },
]

function duration(seconds) {
  if (!seconds && seconds !== 0) return ''
  const s = Math.round(seconds)
  const m = Math.floor(s / 60)
  return `${m}:${String(s % 60).padStart(2, '0')}`
}

/**
 * Search YouTube / SoundCloud (or paste a link — a playlist link expands into
 * its tracks) and download the picks straight to WAV.
 */
export default function SearchDownload({ onDownload }) {
  const [source, setSource] = useState('youtube')
  const [query, setQuery] = useState('')
  const [results, setResults] = useState([])
  const [picked, setPicked] = useState({}) // url -> result
  const [folder, setFolder] = useState('Singles')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [searched, setSearched] = useState(false)

  const run = async (e) => {
    e?.preventDefault()
    if (!query.trim()) return
    setBusy(true)
    setError('')
    try {
      const { results } = await searchTracks({ q: query, source, limit: 20 })
      setResults(results)
      setSearched(true)
    } catch (err) {
      setError(err.message)
      setResults([])
    } finally {
      setBusy(false)
    }
  }

  const toggle = (r) =>
    setPicked((p) => {
      const next = { ...p }
      if (next[r.url]) delete next[r.url]
      else next[r.url] = r
      return next
    })

  const chosen = Object.values(picked)

  const start = (items) => {
    if (!items.length) return
    onDownload(
      items.map((r) => ({
        url: r.url,
        title: r.title,
        label: r.label || r.title,
        source: r.source,
      })),
      folder
    )
    setPicked({})
  }

  return (
    <>
      <section className="panel">
        <h2>Search &amp; download</h2>
        <form className="search-bar" onSubmit={run}>
          <div className="seg">
            {SOURCES.map((s) => (
              <button
                key={s.id}
                type="button"
                className={source === s.id ? 'seg-btn active' : 'seg-btn'}
                onClick={() => setSource(s.id)}
              >
                {s.label}
              </button>
            ))}
          </div>
          <input
            className="search grow"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={`Search ${source === 'youtube' ? 'YouTube' : 'SoundCloud'}, or paste a link…`}
          />
          <button className="btn btn-primary" type="submit" disabled={busy || !query.trim()}>
            {busy ? 'Searching…' : 'Search'}
          </button>
        </form>

        {error && <div className="banner banner-error">{error}</div>}
        {searched && !busy && !results.length && !error && (
          <p className="muted">No results.</p>
        )}

        {!!results.length && (
          <>
            <ul className="hits">
              {results.map((r) => (
                <li
                  key={r.url}
                  className={picked[r.url] ? 'hit picked' : 'hit'}
                  onClick={() => toggle(r)}
                >
                  <input
                    type="checkbox"
                    checked={!!picked[r.url]}
                    onChange={() => toggle(r)}
                    onClick={(e) => e.stopPropagation()}
                  />
                  <div
                    className="hit-thumb"
                    style={r.thumbnail ? { backgroundImage: `url(${r.thumbnail})` } : undefined}
                  >
                    {!r.thumbnail && <span>♪</span>}
                  </div>
                  <div className="hit-main">
                    <div className="hit-title" title={r.title}>{r.title}</div>
                    <div className="muted small">
                      {r.uploader}
                      {r.duration ? ` · ${duration(r.duration)}` : ''}
                      {` · ${r.source}`}
                    </div>
                  </div>
                  <button
                    className="btn sm"
                    onClick={(e) => {
                      e.stopPropagation()
                      start([r])
                    }}
                  >
                    Download
                  </button>
                </li>
              ))}
            </ul>

            <div className="build-bar">
              <div className="dest-row">
                <span className="muted small">Save into</span>
                <code>downloads/</code>
                <input
                  className="search grow"
                  value={folder}
                  onChange={(e) => setFolder(e.target.value)}
                  placeholder="folder name"
                />
              </div>
              <button
                className="btn btn-primary"
                disabled={!chosen.length}
                onClick={() => start(chosen)}
              >
                Download {chosen.length || ''} selected
              </button>
            </div>
          </>
        )}
      </section>
    </>
  )
}
