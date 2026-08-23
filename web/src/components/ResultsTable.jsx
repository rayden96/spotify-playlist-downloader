import { useMemo, useState } from 'react'
import { camelotRank, camelotColor } from '../camelot'
import { bpmWarning } from '../bpm'

const SORTERS = {
  label: (a, b) => (a.label || '').localeCompare(b.label || ''),
  bpm: (a, b) => (a.bpm ?? Infinity) - (b.bpm ?? Infinity),
  camelot: (a, b) => camelotRank(a.camelot) - camelotRank(b.camelot),
  status: (a, b) => (a.status || '').localeCompare(b.status || ''),
}

export default function ResultsTable({ name, stats, tracks, downloadsDir, onReset }) {
  const [sortKey, setSortKey] = useState('camelot')
  const [sortDir, setSortDir] = useState(1)

  const sorted = useMemo(() => {
    const copy = [...tracks]
    copy.sort((a, b) => SORTERS[sortKey](a, b) * sortDir)
    return copy
  }, [tracks, sortKey, sortDir])

  const needsLogin = tracks.some(
    (t) => t.status === 'failed' && /sign in|confirm your age|age.?restrict|cookies/i.test(t.reason || '')
  )

  const toggleSort = (key) => {
    if (key === sortKey) setSortDir((d) => -d)
    else { setSortKey(key); setSortDir(1) }
  }
  const arrow = (k) => (k === sortKey ? (sortDir > 0 ? ' ▲' : ' ▼') : '')

  return (
    <section className="panel">
      <div className="results-head">
        <h2>“{name}” complete</h2>
        <button className="btn" onClick={onReset}>← Back</button>
      </div>

      <div className="stat-row">
        <div className="stat stat-ok"><div className="stat-num">{stats.downloaded}</div><div className="stat-label">downloaded</div></div>
        <div className="stat stat-fail"><div className="stat-num">{stats.failed}</div><div className="stat-label">failed</div></div>
        <div className="stat stat-skip"><div className="stat-num">{stats.skipped}</div><div className="stat-label">skipped</div></div>
        <div className="stat"><div className="stat-num">{stats.total}</div><div className="stat-label">total</div></div>
      </div>

      {downloadsDir && (
        <p className="muted small">Saved to: <code>{downloadsDir}</code></p>
      )}

      {needsLogin && (
        <div className="banner banner-info">
          Some tracks failed because YouTube wanted a login (e.g. age-restricted,
          or a 403 block). Open <b>YouTube login</b> below the playlists, add a
          cookies.txt export or update yt-dlp, then run these again.
        </div>
      )}

      <div className="tbl-scroll">
        <table className="tbl">
          <thead>
            <tr>
              <th>#</th>
              <th className="sortable" onClick={() => toggleSort('label')}>Track{arrow('label')}</th>
              <th className="sortable num" onClick={() => toggleSort('bpm')}>BPM{arrow('bpm')}</th>
              <th>Key</th>
              <th className="sortable" onClick={() => toggleSort('camelot')}>Camelot{arrow('camelot')}</th>
              <th className="sortable" onClick={() => toggleSort('status')}>Status{arrow('status')}</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((t, i) => (
              <tr key={t.filename || `${t.label}-${i}`} className={`row-${t.status}`}>
                <td className="muted">{i + 1}</td>
                <td>
                  {t.label}
                  {t.reason && <div className="track-reason">{t.reason}</div>}
                </td>
                <td className="num">
                  {t.bpm ?? '–'}
                  {bpmWarning(t.bpm) && (
                    <span className="bpm-warn" title={bpmWarning(t.bpm)}>⚠</span>
                  )}
                </td>
                <td className="muted">{t.key ?? '–'}</td>
                <td>
                  {t.camelot
                    ? <span className="badge camelot" style={camelotColor(t.camelot) || undefined}>{t.camelot}</span>
                    : <span className="muted">–</span>}
                </td>
                <td><span className={`badge badge-${t.status}`}>{t.status}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <p className="muted small">
        Head to the <b>Build</b> tab to assemble these into set folders.
      </p>
    </section>
  )
}
