import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// During `npm run dev` the app runs on :5173 and proxies API + auth routes to
// the FastAPI backend on :8000, so everything stays same-origin (EventSource
// and OAuth redirects included). The production build is served by FastAPI
// itself, where no proxy is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/login': 'http://127.0.0.1:8000',
      '/callback': 'http://127.0.0.1:8000',
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
