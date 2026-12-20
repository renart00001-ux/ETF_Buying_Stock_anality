import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const isWindows =
  typeof globalThis !== 'undefined' &&
  (globalThis as unknown as { process?: { platform?: string } }).process?.platform === 'win32'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    preserveSymlinks: isWindows,
  },
  server: {
    port: 5173,
  },
})
