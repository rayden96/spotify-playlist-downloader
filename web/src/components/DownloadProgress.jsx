const STATUS_ICON = {
  pending: '·',
  downloading: '↓',
  converting: '~',
  ok: '✓',
  failed: '✗',
  skipped: '–',
}

function pct(fraction) {
  if (fraction == null) return null
  return Math.round(Math.max(0, Math.min(1, fraction)) * 100)
}

export default function DownloadProgress({ name, tracks, total, analysis, onCancel, cancelling }) {
  const list = Object.values(tracks).sort((a, b) => a.index - b.index)
  const finished = list.filter((t) =>
    ['ok', 'failed', 'skipped'].includes(t.status)
  ).length
  const overall = total ? Math.round((finished / total) * 100) : 0
  const analyzing = analysis?.active && analysis.total > 0
  const analysisPct = analyzing ? Math.round((analysis.done / analysis.total) * 100) : 0

  return (
    <section className="panel">
      <div className="results-head">
        <h2>Downloading “{name}”</h2>
        {onCancel && (
          <button className="btn btn-danger" onClick={onCancel} disabled={cancelling}>
            {cancelling ? 'Stopping…' : 'Stop'}
          </button>
        )}
      </div>
      <div className="overall">
        <div className="bar">
          <div className="bar-fill" style={{ width: `${overall}%` }} />
        </div>
        <span className="muted small">
          {finished}/{total || '…'} done
        </span>
      </div>

      {analyzing && (
        <div className="overall">
          <div className="bar">
            <div className="bar-fill bar-fill-2" style={{ width: `${analysisPct}%` }} />
          </div>
          <span className="muted small">
            analyzing BPM & key {analysis.done}/{analysis.total}
          </span>
        </div>
      )}

      <ul className="tracklist">
        {list.map((t) => {
          const p = pct(t.fraction)
          const showBar = t.status === 'downloading' || t.status === 'converting'
          return (
            <li key={t.index} className={`track track-${t.status}`}>
              <span className="track-icon">{STATUS_ICON[t.status] || '·'}</span>
              <div className="track-main">
                <div className="track-label" title={t.label}>{t.label}</div>
                {showBar && (
                  <div className="bar thin">
                    <div
                      className="bar-fill"
                      style={{ width: p == null ? '100%' : `${p}%` }}
                    />
                  </div>
                )}
                {t.status === 'failed' && (
                  <div className="track-reason">{t.reason}</div>
                )}
                {t.note && t.status !== 'failed' && (
                  <div className="track-note muted small">{t.note}</div>
                )}
              </div>
              <span className="track-state muted small">
                {t.status === 'converting'
                  ? 'converting…'
                  : t.status === 'downloading'
                  ? p == null
                    ? 'downloading…'
                    : `${p}%`
                  : t.status}
              </span>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
