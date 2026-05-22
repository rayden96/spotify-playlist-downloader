import { useEffect, useRef, useState } from 'react'
import { camelotColor } from '../camelot'
import { bpmWarning } from '../bpm'

function fmt(s) {
  if (!s || Number.isNaN(s)) return '0:00'
  const m = Math.floor(s / 60)
  const ss = Math.floor(s % 60)
  return `${m}:${ss < 10 ? '0' : ''}${ss}`
}

export default function AudioPlayer({ track, onClose }) {
  const ref = useRef(null)
  const [playing, setPlaying] = useState(false)
  const [cur, setCur] = useState(0)
  const [dur, setDur] = useState(0)

  // Load + auto-play whenever the selected track changes.
  useEffect(() => {
    const a = ref.current
    if (!a || !track) return
    setCur(0)
    a.load()
    a.play().then(() => setPlaying(true)).catch(() => setPlaying(false))
  }, [track?.rel_path])

  if (!track) return null

  const src = `/api/audio?path=${encodeURIComponent(track.rel_path)}`
  const toggle = () => {
    const a = ref.current
    if (!a) return
    if (a.paused) {
      a.play().then(() => setPlaying(true)).catch(() => {})
    } else {
      a.pause()
      setPlaying(false)
    }
  }
  const seek = (e) => {
    const a = ref.current
    if (a) a.currentTime = Number(e.target.value)
  }
  const pct = dur ? (cur / dur) * 100 : 0

  return (
    <div className="player">
      <audio
        ref={ref}
        src={src}
        onTimeUpdate={() => setCur(ref.current?.currentTime || 0)}
        onLoadedMetadata={() => setDur(ref.current?.duration || 0)}
        onEnded={() => setPlaying(false)}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
      />
      <button className="player-btn" onClick={toggle} aria-label={playing ? 'Pause' : 'Play'}>
        {playing ? '❚❚' : '▶'}
      </button>
      <div className="player-main">
        <div className="player-title">
          <span className="player-name">{track.label}</span>
          {track.camelot && (
            <span className="badge camelot" style={camelotColor(track.camelot) || undefined}>
              {track.camelot}
            </span>
          )}
          {track.bpm != null && (
            <span className="muted small">
              {track.bpm} BPM
              {bpmWarning(track.bpm) && (
                <span className="bpm-warn" title={bpmWarning(track.bpm)}>⚠</span>
              )}
            </span>
          )}
        </div>
        <div className="player-seek">
          <span className="muted small mono">{fmt(cur)}</span>
          <input
            className="seekbar"
            type="range"
            min="0"
            max={dur || 0}
            step="0.1"
            value={cur}
            onChange={seek}
            style={{ '--pct': `${pct}%` }}
          />
          <span className="muted small mono">{fmt(dur)}</span>
        </div>
      </div>
      <button className="player-btn ghost" onClick={onClose} aria-label="Close">✕</button>
    </div>
  )
}
