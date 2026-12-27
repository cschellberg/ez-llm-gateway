import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The backend runs on port 8080. Requests to its API prefixes are forwarded there, so
// the browser only talks to port 3000 and the backend needs no CORS setup. Screens
// must not use these prefixes as their own URLs (the admin screens live under /admin).
// Override with BACKEND_URL, e.g. BACKEND_URL=http://127.0.0.1:9000 npm run dev
const backendUrl = process.env.BACKEND_URL ?? 'http://127.0.0.1:8080'

const proxy = {
  '/auth': { target: backendUrl, changeOrigin: true },
  '/gateway-models': { target: backendUrl, changeOrigin: true },
  '/llm-models': { target: backendUrl, changeOrigin: true },
  '/llm-providers': { target: backendUrl, changeOrigin: true },
  // Exactly /chat (a key starting with ^ is a regex), so the /chat-window screen isn't forwarded.
  '^/chat$': { target: backendUrl, changeOrigin: true },
  // Uploads of files to send with a query.
  '^/chat/files': { target: backendUrl, changeOrigin: true },
  // Images, audio and video generated in a chat, and the uploaded files.
  '^/chat/media/': { target: backendUrl, changeOrigin: true },
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: { port: 3000, strictPort: true, proxy },
  preview: { port: 3000, strictPort: true, proxy },
})
