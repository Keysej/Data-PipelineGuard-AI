// Vite config: React plugin, dev server bound to all interfaces so the
// Docker container's port mapping (5173:5173) can actually reach it.
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    // Docker Desktop's bind mount doesn't reliably forward inotify events on
    // macOS, so HMR misses file edits without polling.
    watch: {
      usePolling: true,
    },
  },
})
