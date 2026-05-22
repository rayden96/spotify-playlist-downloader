import { useMemo, useState } from 'react'

export default function PlaylistGrid({ playlists, onDownload, busy }) {
  const [query, setQuery] = useState('')

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return playlists
    return playlists.filter((p) => p.name.toLowerCase().includes(q))
  }, [playlists, query])

  if (!playlists.length) {
    return <p className="muted">No playlists found on your account.</p>
  }

  return (
    <div>
      <input
        className="search"
        type="search"
        placeholder={`Search ${playlists.length} playlists…`}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="grid">
        {filtered.map((p) => (
          <div className="card" key={p.id}>
            <div
              className="cover"
              style={p.image ? { backgroundImage: `url(${p.image})` } : undefined}
            >
              {!p.image && <span className="cover-fallback">♪</span>}
            </div>
            <div className="card-body">
              <div className="card-title" title={p.name}>{p.name}</div>
              <div className="muted small">
                {p.tracks_total} tracks{p.owner ? ` · ${p.owner}` : ''}
              </div>
              <button
                className="btn btn-primary full"
                disabled={busy}
                onClick={() => onDownload(p)}
              >
                Download
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
