import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const apiProxy = process.env.VITE_API_PROXY || 'http://127.0.0.1:8005'

export default defineConfig(({ command }) => ({
  plugins: [react(), tailwindcss()],
  base: command === 'build' ? '/static/app/' : '/',
  build: {
    outDir: '../static/app',
    emptyOutDir: true,
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': { target: apiProxy, changeOrigin: true },
      '/admin': { target: apiProxy, changeOrigin: true },
      '/media': { target: apiProxy, changeOrigin: true },
    },
  },
}))