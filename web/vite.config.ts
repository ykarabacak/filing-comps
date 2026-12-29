import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Two pages: index.html is the tool, proof.html is the older test of the PDF reader.
// Relative paths, so the built folder works in any subfolder.
export default defineConfig({
  plugins: [react()],
  base: './',
  build: { rolldownOptions: { input: ['index.html', 'proof.html'] } },
  server: { proxy: { '/api': 'http://127.0.0.1:8321' } },
})
