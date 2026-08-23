import { useCallback, useEffect, useState } from 'react'
import {
  getConfig,
  getMe,
  getPlaylists,
  saveSettings,
  startDownload,
  startAppleDownload,
  downloadSelection,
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
import DownloadOptions from './components/DownloadOptions.jsx'
import SearchDownload from './components/SearchDownload.jsx'
import AppleMusicPanel from './components/AppleMusicPanel.jsx'
import UpdatePanel from './components/UpdatePanel.jsx'

export default function App() {
  const [config, setConfig] = useState(null)
  const [me, setMe] = useState(null)
  const [playlists, setPlaylists] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  const [view, setView] = useState('home') // home | downloading | done
  const [job, setJob] = useState(null) // { id, name, tab }
  const [tracks, setTracks] = useState({}) // index -> track state
  const [total, setTotal] = useState(0)
  const [stats, setStats] = useState(null)
  const [finalTracks, setFinalTracks] = useState([])
  const [analysis, setAnalysis] = useState({ active: false, done: 0, total: 0, label: '' })
  const [cancelling, setCancelling] = useState(false)
  const [tab, setTab] = useState('download') // download | search | build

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

  // Stream progress for the active job. Tracks arrive out of order because
  // downloads run in parallel, so everything is keyed by index.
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
        case 'track_note':
          setTracks((prev) => {
            const t = prev[ev.index]
            if (!t) return prev
            return { ...prev, [ev.index]: { ...t, note: ev.note } }
          })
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
        case 'retry_start':
          // The sequential mop-up re-runs each track (track_start/track_done),
          // so the affected rows animate again on their own; nothing to set.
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
        case 'analysis_skipped':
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

  const beginJob = useCallback((id, name, fromTab) => {
    setJob({ id, name, tab: fromTab })
    setView('downloading')
  }, [])

  const resetJobState = () => {
    setError(null)
    setTracks({})
    setTotal(0)
    setStats(null)
    setFinalTracks([])
    setAnalysis({ active: false, done: 0, total: 0, label: '' })
    setCancelling(false)
  }

  const downloadPlaylist = useCallback(async (p) => {
    resetJobState()
    try {
      const { job_id, name } = await startDownload({ playlist_id: p.id, name: p.name })
      beginJob(job_id, name || p.name, 'download')
    } catch (e) {
      setError(e.message)
    }
  }, [beginJob])

  const downloadApple = useCallback(async ({ url, name }) => {
    resetJobState()
    try {
      const { job_id, name: jobName } = await startAppleDownload({ url, name })
      beginJob(job_id, jobName || name, 'download')
    } catch (e) {
      setError(e.message)
    }
  }, [beginJob])

  const downloadPicks = useCallback(async (items, folder) => {
    resetJobState()
    try {
      const { job_id, name } = await downloadSelection({ items, folder })
      beginJob(job_id, name || folder, 'search')
    } catch (e) {
      setError(e.message)
    }
  }, [beginJob])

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
    resetJobState()
  }

  const doLogout = async () => {
    await logout()
    setMe(null)
    setPlaylists([])
    setConfig((c) => ({ ...c, authenticated: false }))
  }

  // The progress / results panels belong to whichever tab started the job.
  const jobTab = job?.tab || 'download'
  const showJob = view !== 'home' && tab === jobTab

  const jobView = (
    <>
      {view === 'downloading' && (
        <DownloadProgress
          name={job?.name}
          tracks={tracks}
          total={total}
          analysis={analysis}
          onCancel={cancelDownload}
          cancelling={cancelling}
        />
      )}
      {view === 'done' && stats && (
        <ResultsTable
          name={job?.name}
          stats={stats}
          tracks={finalTracks}
          downloadsDir={config?.downloads_dir}
          onReset={reset}
        />
      )}
      {view === 'done' && !stats && (
        <section className="panel">
          <h2>Something went wrong</h2>
          <p className="muted">{error || 'The download job failed.'}</p>
          <button className="btn" onClick={reset}>← Back</button>
        </section>
      )}
    </>
  )

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">Playlist Downloader</div>
        <nav className="tabs">
          {[
            ['download', 'Playlists'],
            ['search', 'Search'],
            ['build', 'Build'],
          ].map(([id, label]) => (
            <button
              key={id}
              className={tab === id ? 'tab active' : 'tab'}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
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

        {tab === 'search' && !loading && (
          <>
            {showJob ? jobView : <SearchDownload onDownload={downloadPicks} />}
            {!showJob && <DownloadOptions config={config} onChanged={refreshConfig} />}
            {!showJob && <CookieSettings config={config} onChanged={refreshConfig} />}
          </>
        )}

        {tab === 'download' && !loading && (
          showJob ? jobView : (
            <HomeView
              config={config}
              authenticated={config?.authenticated}
              playlists={playlists}
              onDownloadPlaylist={downloadPlaylist}
              onDownloadApple={downloadApple}
              onCredsSaved={refreshConfig}
            />
          )
        )}
      </main>

      <footer className="footer">
        made by Ray{config?.app_version ? ` · v${config.app_version}` : ''}
      </footer>
    </div>
  )
}

function HomeView({ config, authenticated, playlists, onDownloadPlaylist, onDownloadApple, onCredsSaved }) {
  const [editApp, setEditApp] = useState(false)
  const [service, setService] = useState(config?.music_service || 'spotify')
  const needSetup = !config?.has_credentials || editApp

  // Remember the chosen source so the app reopens on it next time.
  const pickService = (next) => {
    setService(next)
    saveSettings({ music_service: next }).catch(() => {})
  }

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <h2>Playlists</h2>
          <div className="seg">
            {[['spotify', 'Spotify'], ['applemusic', 'Apple Music']].map(([id, label]) => (
              <button
                key={id}
                type="button"
                className={service === id ? 'seg-btn active' : 'seg-btn'}
                onClick={() => pickService(id)}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {service === 'applemusic' ? (
          <AppleMusicPanel onDownload={onDownloadApple} />
        ) : needSetup ? (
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

      <DownloadOptions config={config} onChanged={onCredsSaved} />
      <CookieSettings config={config} onChanged={onCredsSaved} />
      <UpdatePanel version={config?.app_version} />
    </>
  )
}
