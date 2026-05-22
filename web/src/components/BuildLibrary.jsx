import { useEffect, useMemo, useState } from 'react'
import { getLibrary, libraryBuild, pickFolder, libraryDelete } from '../api'
import { camelotRank, camelotColor } from '../camelot'
import AudioPlayer from './AudioPlayer.jsx'
import EditableBpm from './EditableBpm.jsx'

const SORTERS = {
  label: (a, b) => (a.label || '').localeCompare(b.label || ''),
  playlist: (a, b) => (a.playlist || '').localeCompare(b.playlist || ''),
  bpm: (a, b) => (a.bpm ?? Infinity) - (b.bpm ?? Infinity),
  camelot: (a, b) => camelotRank(a.camelot) - camelotRank(b.camelot),
}

export default function BuildLibrary({ setsDir }) {
  const [tracks, setTracks] = useState([])
  const [playlists, setPlaylists] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [q, setQ] = useState('')
  const [plFilter, setPlFilter] = useState('')
  const [keyFilter, setKeyFilter] = useState('')
  const [bpmMin, setBpmMin] = useState('')
  const [bpmMax, setBpmMax] = useState('')
  const [sortKey, setSortKey] = useState('camelot')
  const [sortDir, setSortDir] = useState(1)

  const [selected, setSelected] = useState(() => new Set())
  const [folder, setFolder] = useState('')
  const [dest, setDest] = useState(setsDir || '')
  const [mode, setMode] = useState('copy')
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const [preview, setPreview] = useState(null)
  const [picking, setPicking] = useState(false)

  // Prefill the destination once config provides a default.
  useEffect(() => { if (setsDir && !dest) setDest(setsDir) }, [setsDir])

  const load = async () => {
    setLoading(true)
    setError(null)
    try {
      const d = await getLibrary()
      setTracks(d.tracks)
      setPlaylists(d.playlists)
    } catch (e) {
      setError(e.message)
    } finally {
      setLoading(false)
    }
  }
  useEffect(() => { load() }, [])

  const keys = useMemo(() => {
    const s = new Set(tracks.map((t) => t.camelot).filter(Boolean))
    return [...s].sort((a, b) => camelotRank(a) - camelotRank(b))
  }, [tracks])

  const filtered = useMemo(() => {
    const needle = q.trim().toLowerCase()
    const mn = bpmMin ? Number(bpmMin) : null
    const mx = bpmMax ? Number(bpmMax) : null
    const rows = tracks.filter((t) => {
      if (needle && !((t.label || '').toLowerCase().includes(needle) ||
                      (t.filename || '').toLowerCase().includes(needle))) return false
      if (plFilter && t.playlist !== plFilter) return false
      if (keyFilter && t.camelot !== keyFilter) return false
      if (mn != null && (t.bpm == null || t.bpm < mn)) return false
      if (mx != null && (t.bpm == null || t.bpm > mx)) return false
      return true
    })
    return [...rows].sort((a, b) => SORTERS[sortKey](a, b) * sortDir)
  }, [tracks, q, plFilter, keyFilter, bpmMin, bpmMax, sortKey, sortDir])

  const toggleSort = (k) => {
    if (k === sortKey) setSortDir((d) => -d)
    else { setSortKey(k); setSortDir(1) }
  }
  const arrow = (k) => (k === sortKey ? (sortDir > 0 ? ' ▲' : ' ▼') : '')
  const toggle = (rp) => setSelected((prev) => {
    const n = new Set(prev)
    n.has(rp) ? n.delete(rp) : n.add(rp)
    return n
  })
  const selectAllVisible = () => {
    const all = filtered.map((t) => t.rel_path)
    setSelected((prev) => (all.every((p) => prev.has(p)) ? new Set() : new Set(all)))
  }

  const updateBpm = (relPath, bpm) =>
    setTracks((prev) => prev.map((t) => (t.rel_path === relPath ? { ...t, bpm } : t)))

  const browse = async () => {
    setPicking(true)
    setMsg(null)
    try {
      const { path } = await pickFolder()
      if (path) setDest(path)
    } catch (e) {
      setMsg(`Error: ${e.message}`)
    } finally {
      setPicking(false)
    }
  }

  const deleteSelected = async () => {
    if (selected.size === 0) return
    if (!window.confirm(`Permanently delete ${selected.size} track(s) from your library? This cannot be undone.`)) return
    setBusy(true)
    setMsg(null)
    try {
      const res = await libraryDelete({ files: [...selected] })
      setMsg(`Deleted ${res.deleted.length} track(s).`)
      // stop previewing a track we may have just deleted
      setPreview((p) => (p && selected.has(p.rel_path) ? null : p))
      setSelected(new Set())
      await load()
    } catch (e) {
      setMsg(`Error: ${e.message}`)
    } finally {
      setBusy(false)
    }
  }

  const build = async () => {
    if (!folder.trim() || selected.size === 0) return
    setBusy(true)
    setMsg(null)
    try {
      const res = await libraryBuild({
        folder: folder.trim(),
        files: [...selected],
        dest: dest.trim() || null,
        mode,
      })
      setMsg(`${mode === 'move' ? 'Moved' : 'Copied'} ${res.added.length} track(s) into ${res.dest}`)
      setSelected(new Set())
      setFolder('')
      if (mode === 'move') await load()
    } catch (e) {
      setMsg(`Error: ${e.message}`)
    } finally {
      setBusy(false)
    }
  }

  if (loading) return <section className="panel"><p className="muted">Loading library…</p></section>
  if (error) return <section className="panel"><div className="banner banner-error">{error}</div></section>

  return (
    <>
      <section className="panel" style={preview ? { paddingBottom: 96 } : undefined}>
        <div className="results-head">
          <h2>Build a set <span className="muted small">({tracks.length} tracks in library)</span></h2>
          <button className="icon-btn refresh" onClick={load} title="Refresh library" aria-label="Refresh library">↻</button>
        </div>

        {tracks.length === 0 ? (
          <p className="muted">
            Nothing downloaded yet. Use the <b>Download</b> tab first — tracks show
            up here automatically with their BPM and key.
          </p>
        ) : (
          <>
            <div className="filters">
              <input className="search grow" type="search" placeholder="Search tracks…"
                     value={q} onChange={(e) => setQ(e.target.value)} />
              <select className="select" value={plFilter} onChange={(e) => setPlFilter(e.target.value)}>
                <option value="">All playlists</option>
                {playlists.map((p) => <option key={p} value={p}>{p}</option>)}
              </select>
              <select className="select" value={keyFilter} onChange={(e) => setKeyFilter(e.target.value)}>
                <option value="">Any key</option>
                {keys.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
              <input className="select bpm" type="number" placeholder="BPM min"
                     value={bpmMin} onChange={(e) => setBpmMin(e.target.value)} />
              <input className="select bpm" type="number" placeholder="BPM max"
                     value={bpmMax} onChange={(e) => setBpmMax(e.target.value)} />
            </div>

            <div className="lib-actions">
              <span className="muted small">{filtered.length} shown · {selected.size} selected</span>
              {selected.size > 0 && (
                <button className="btn btn-danger sm" disabled={busy} onClick={deleteSelected}>
                  Delete selected
                </button>
              )}
            </div>

            <div className="tbl-scroll">
              <table className="tbl">
                <thead>
                  <tr>
                    <th className="col-check">
                      <input type="checkbox" onChange={selectAllVisible}
                             checked={filtered.length > 0 && filtered.every((t) => selected.has(t.rel_path))} />
                    </th>
                    <th className="col-play"></th>
                    <th className="sortable" onClick={() => toggleSort('label')}>Track{arrow('label')}</th>
                    <th className="sortable" onClick={() => toggleSort('playlist')}>Playlist{arrow('playlist')}</th>
                    <th className="sortable num" onClick={() => toggleSort('bpm')}>BPM{arrow('bpm')}</th>
                    <th>Key</th>
                    <th className="sortable" onClick={() => toggleSort('camelot')}>Camelot{arrow('camelot')}</th>
                  </tr>
                </thead>
                <tbody>
                  {filtered.map((t) => (
                    <tr key={t.rel_path}>
                      <td className="col-check">
                        <input type="checkbox" checked={selected.has(t.rel_path)} onChange={() => toggle(t.rel_path)} />
                      </td>
                      <td className="col-play">
                        <button
                          className={`icon-btn${preview?.rel_path === t.rel_path ? ' is-playing' : ''}`}
                          onClick={() => setPreview(t)}
                          aria-label="Preview"
                        >▶</button>
                      </td>
                      <td>{t.label}</td>
                      <td className="muted">{t.playlist}</td>
                      <td className="num"><EditableBpm track={t} onChange={updateBpm} /></td>
                      <td className="muted">{t.key ?? '–'}</td>
                      <td>
                        {t.camelot
                          ? <span className="badge camelot" style={camelotColor(t.camelot) || undefined}>{t.camelot}</span>
                          : <span className="muted">–</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="build-bar">
              <div className="dest-row">
                <span className="muted small">Save sets to</span>
                <input className="search grow" value={dest} onChange={(e) => setDest(e.target.value)}
                       placeholder="A folder on your computer, e.g. C:\Users\you\Music\Sets" />
                <button className="btn" onClick={browse} disabled={picking}>
                  {picking ? 'Opening…' : 'Browse…'}
                </button>
              </div>
              <div className="row">
                <input className="search grow" placeholder="Set folder name (e.g. Friday warmup 124-128 8A)"
                       value={folder} onChange={(e) => setFolder(e.target.value)} />
                <select className="select" value={mode} onChange={(e) => setMode(e.target.value)}>
                  <option value="copy">Copy (keep in library)</option>
                  <option value="move">Move out of library</option>
                </select>
                <button className="btn btn-primary" disabled={busy || !folder.trim() || selected.size === 0} onClick={build}>
                  {busy ? 'Building…' : `Build set (${selected.size || ''})`}
                </button>
              </div>
            </div>
            {msg && <p className="muted small">{msg}</p>}
          </>
        )}
      </section>

      <AudioPlayer track={preview} onClose={() => setPreview(null)} />
    </>
  )
}
