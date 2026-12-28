import { cpSync } from 'node:fs'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const PROXY_PATHS = [
  '/upload',
  '/scrape_and_index',
  '/documents',
  '/stream_query',
  '/query',
  '/summarize',
  '/quiz',
  '/flashcards',
  '/reset',
  '/status',
  '/sessions',
]

// pdf.js fetches these by name while it opens a document: scans in some formats,
// fonts a PDF doesn't carry itself, and note icons.
for (const folder of ['wasm', 'cmaps', 'standard_fonts', 'web/images']) {
  cpSync(`node_modules/pdfjs-dist/${folder}`, `public/pdfjs/${folder.replace('web/', '')}`, { recursive: true })
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      PROXY_PATHS.map((path) => [
        path,
        {
          target: 'http://localhost:7860',
          changeOrigin: true,
        },
      ]),
    ),
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
  },
})
