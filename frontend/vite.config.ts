import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'path'

const localDaemonTarget = process.env.VITE_LOCAL_DAEMON_PROXY_TARGET || 'http://127.0.0.1:8765'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    sourcemap: true,
    manifest: true,
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  server: {
    port: 5173,
    host: true,
    proxy: {
      '/api': {
        target: 'http://backend:8000',
        changeOrigin: true,
      },
      '/local-daemon': {
        target: localDaemonTarget,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/local-daemon/, ''),
      },
      '/static': {
        target: 'http://backend:8000',
        changeOrigin: true,
      },
      '/uploads': {
        target: 'http://backend:8000',
        changeOrigin: true,
      },
    },
    allowedHosts: [
      'pixelperfectui.io',
      '.pixelperfectui.io',
      '192.168.12.35'
    ]
  },
})
