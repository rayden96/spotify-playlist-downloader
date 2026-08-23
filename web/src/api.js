// Thin wrapper around the backend API. All paths are same-origin (Vite proxies
// them in dev; FastAPI serves both API and app in production).

async function asJson(res) {
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail || detail
    } catch {
      /* non-JSON error body */
    }
    throw new Error(detail)
  }
  return res.json()
}

export const getConfig = () => fetch('/api/config').then(asJson)

export const getMe = () =>
  fetch('/api/me').then((r) => (r.ok ? r.json() : null))

export const getPlaylists = () => fetch('/api/playlists').then(asJson)

export const startDownload = (body) =>
  fetch('/api/download', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const logout = () => fetch('/api/logout', { method: 'POST' })

export const saveSpotifyApp = (body) =>
  fetch('/api/spotify-app', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const clearSpotifyApp = () =>
  fetch('/api/spotify-app', { method: 'DELETE' }).then(asJson)

export const saveSettings = (body) =>
  fetch('/api/settings', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const getLibrary = () => fetch('/api/library').then(asJson)

export const libraryBuild = (body) =>
  fetch('/api/library/build', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const setTrackBpm = (body) =>
  fetch('/api/library/bpm', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const pickFolder = () =>
  fetch('/api/pick-folder', { method: 'POST' }).then(asJson)

export const pickFile = () =>
  fetch('/api/pick-file', { method: 'POST' }).then(asJson)

export const searchTracks = ({ q, source, limit = 20 }) =>
  fetch(
    `/api/search?q=${encodeURIComponent(q)}&source=${source}&limit=${limit}`
  ).then(asJson)

export const downloadSelection = (body) =>
  fetch('/api/download/selection', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const getApplePlaylist = (url) =>
  fetch(`/api/apple/playlist?url=${encodeURIComponent(url)}`).then(asJson)

export const startAppleDownload = (body) =>
  fetch('/api/apple/download', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const checkUpdate = () => fetch('/api/update/check').then(asJson)

export const applyUpdate = () =>
  fetch('/api/update/apply', { method: 'POST' }).then(asJson)

export const testYoutube = () =>
  fetch('/api/youtube/test', { method: 'POST' }).then(asJson)

export const updateYtdlp = () =>
  fetch('/api/youtube/update-ytdlp', { method: 'POST' }).then(asJson)

export const cancelJob = (jobId) =>
  fetch(`/api/jobs/${jobId}/cancel`, { method: 'POST' }).then(asJson)

export const libraryDelete = (body) =>
  fetch('/api/library/delete', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(asJson)

export const LOGIN_URL = '/login'
