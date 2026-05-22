import { useCallback, useEffect, useState } from 'react'
import {
  getConfig,
  getMe,
  getPlaylists,
  startDownload,
  cancelJob,
  logout,
  LOGIN_URL,
} from './api'
import PlaylistGrid from './components/PlaylistGrid.jsx'
import DownloadProgress from './components/DownloadProgress.jsx'
import ResultsTable from './components/ResultsTable.jsx'
import SpotifySetup from './components/SpotifySetup.jsx'
import BuildLibrary from './components/BuildLibrary.jsx'
import CookieSettings from './components/CookieSettings.jsx'

export default function App() {
  const [config, setConfig] = useState(null)
  const [me, setMe] = useState(null)
  const [playlists, setPlaylists] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [view, setView] = useState('home') // home | downloading | done
  const [job, setJob] = useState(null) // { id, name }
  const [tracks, setTracks] = useState({}) // index -> track state
  const [total, setTotal] = useState(0)
  const [stats, setStats] = useState(null)
  const [finalTracks, setFinalTracks] = useState([])
  const [analysis, setAnalysis] = useState({ active: false, done: 0, total: 0, label: '' })
  const [cancelling, setCancelling] = useState(false)
  const [tab, setTab] = useState('download') // download | build

  // Load config, then profile + playlists when authenticated. Reused after
  // the user enters/changes their Spotify app credentials.
  const refreshConfig = useCallback(async () => {
    const cfg = await getConfig()
    setConfig(cfg)
    if (cfg.authenticated) {
      setMe(await getMe())
      try {
        const { playlists } = await getPlaylists()
        setPlaylists(playlists)
      } catch {
        setPlaylists([])
      }
    } else {
      setMe(null)
      setPlaylists([])
    }
    return cfg
  }, [])

  useEffect(() => {
    refreshConfig()
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false))
  }, [refreshConfig])

  // Stream progress for the active job.
  useEffect(() => {
    if (!job?.id) return
    const es = new EventSource(`/api/jobs/${job.id}/events`)
    es.onmessage = (e) => {
      const ev = JSON.parse(e.data)
      switch (ev.type) {
        case 'track_start':
          setTotal(ev.total)
          setTracks((prev) => ({
            ...prev,
            [ev.index]: {
              index: ev.index,
              label: ev.label,
              source: ev.source,
              note: ev.note,
              status: 'downloading',
              fraction: 0,
            },
          }))
          break
        case 'progress':
          setTracks((prev) => {
            const t = prev[ev.index] || { index: ev.index }
            return {
              ...prev,
              [ev.index]: {
                ...t,
                status: ev.stage === 'converting' ? 'converting' : 'downloading',
                stage: ev.stage,
                fraction: ev.fraction,
              },
            }
          })
          break
        case 'track_done':
          setTracks((prev) => {
            const t = prev[ev.index] || { index: ev.index }
            return {
              ...prev,
              [ev.index]: {
                ...t,
                label: ev.label ?? t.label,
                status: ev.status,
                reason: ev.reason,
              },
            }
          })
          break
        case 'analysis_start':
          setAnalysis({ active: ev.total > 0, done: 0, total: ev.total, label: '' })
          break
        case 'analysis_progress':
          setAnalysis((a) => ({ ...a, active: true, done: ev.done, total: ev.total, label: ev.label }))
          break
        case 'analysis_done':
          setAnalysis((a) => ({ ...a, done: a.done + 1 }))
          setTracks((prev) => {
            const t = prev[ev.index]
            if (!t) return prev
            return { ...prev, [ev.index]: { ...t, bpm: ev.bpm, key: ev.key, camelot: ev.camelot } }
          })
          break
        case 'analysis_unavailable':
          setAnalysis((a) => ({ ...a, active: false }))
          break
        case 'job_done':
          setStats(ev.stats)
          setFinalTracks(ev.tracks || [])
          setAnalysis((a) => ({ ...a, active: false }))
          setView('done')
          es.close()
          break
        case 'job_error':
          setError(ev.error)
          setView('done')
          es.close()
          break
        default:
          break
      }
    }
    es.onerror = () => {
      /* localhost: rely on terminal events to close; ignore transient errors */
    }
    return () => es.close()
  }, [job?.id])

  const downloadPlaylist = useCallback(async (p) => {
    setError(null)
    setTracks({})
    setTotal(0)
    setStats(null)
    setFinalTracks([])
    setAnalysis({ active: false, done: 0, total: 0, label: '' })
    setCancelling(false)
    try {
      const { job_id, name } = await startDownload({ playlist_id: p.id, name: p.name })
      setJob({ id: job_id, name: name || p.name })
      setView('downloading')
    } catch (e) {
      setError(e.message)
    }
  }, [])

  const cancelDownload = useCallback(async () => {
    if (!job?.id) return
    setCancelling(true)
    try {
      await cancelJob(job.id)
    } catch (e) {
      setError(e.message)
    }
  }, [job?.id])

  const reset = () => {
    setJob(null)
    setView('home')
    setTracks({})
    setStats(null)
    setFinalTracks([])
    setAnalysis({ active: false, done: 0, total: 0, label: '' })
    setCancelling(false)
    setError(null)
  }

  const doLogout = async () => {
    await logout()
    setMe(null)
    setPlaylists([])
    setConfig((c) => ({ ...c, authenticated: false }))
  }

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">Spotify Playlist Downloader</div>
        <nav className="tabs">
          <button className={tab === 'download' ? 'tab active' : 'tab'} onClick={() => setTab('download')}>
            Download
          </button>
          <button className={tab === 'build' ? 'tab active' : 'tab'} onClick={() => setTab('build')}>
            Build
          </button>
        </nav>
        <div className="topbar-right">
          {me && (
            <div className="user">
              {me.image && <img className="avatar" src={me.image} alt="" />}
              <span>{me.display_name || me.id}</span>
              <button className="btn btn-ghost" onClick={doLogout}>Log out</button>
            </div>
          )}
        </div>
      </header>

      <main className="content">
        {error && <div className="banner banner-error">{error}</div>}

        {loading && <p className="muted">Loading…</p>}

        {tab === 'build' && !loading && <BuildLibrary setsDir={config?.sets_dir} />}

        {tab === 'download' && !loading && view === 'home' && (
          <HomeView
            config={config}
            authenticated={config?.authenticated}
            playlists={playlists}
            onDownloadPlaylist={downloadPlaylist}
            onCredsSaved={refreshConfig}
          />
        )}

        {tab === 'download' && view === 'downloading' && (
          <DownloadProgress
            name={job?.name}
            tracks={tracks}
            total={total}
            analysis={analysis}
            onCancel={cancelDownload}
            cancelling={cancelling}
          />
        )}

        {tab === 'download' && view === 'done' && stats && (
          <ResultsTable
            name={job?.name}
            stats={stats}
            tracks={finalTracks}
            downloadsDir={config?.downloads_dir}
            onReset={reset}
          />
        )}

        {tab === 'download' && view === 'done' && !stats && (
          <section className="panel">
            <h2>Something went wrong</h2>
            <p className="muted">{error || 'The download job failed.'}</p>
            <button className="btn" onClick={reset}>← Back</button>
          </section>
        )}
      </main>

      <footer className="footer">made by Ray</footer>
    </div>
  )
}

function HomeView({ config, authenticated, playlists, onDownloadPlaylist, onCredsSaved }) {
  const [editApp, setEditApp] = useState(false)
  const needSetup = !config?.has_credentials || editApp

  return (
    <>
      <section className="panel">
        <h2>Spotify</h2>
        {needSetup ? (
          <SpotifySetup
            redirectUri={config?.redirect_uri}
            onSaved={async () => {
              setEditApp(false)
              await onCredsSaved()
            }}
            onCancel={config?.has_credentials ? () => setEditApp(false) : null}
          />
        ) : !authenticated ? (
          <div>
            <p className="muted">Connect your Spotify account to list your playlists.</p>
            <div className="row">
              <a className="btn btn-primary" href={LOGIN_URL}>Connect Spotify</a>
              <button className="btn btn-ghost" onClick={() => setEditApp(true)}>
                Use a different app
              </button>
            </div>
          </div>
        ) : (
          <PlaylistGrid playlists={playlists} onDownload={onDownloadPlaylist} />
        )}
      </section>

      <CookieSettings value={config?.cookies_browser} onChanged={onCredsSaved} />
    </>
  )
}
