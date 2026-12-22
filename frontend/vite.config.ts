/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The auth cookie is httpOnly and SameSite=Strict, so the browser must see the API on the same
// origin as the page: the dev server proxies /api to the FastAPI backend.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
  preview: { host: '127.0.0.1', port: 4173 },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // jsdom tests are slow on a busy laptop; avoid flaky timeouts
    testTimeout: 30000,
  },
})
