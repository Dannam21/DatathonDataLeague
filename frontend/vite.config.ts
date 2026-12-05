import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { viteSingleFile } from 'vite-plugin-singlefile'

// Un solo dist/index.html: se abre con doble clic aunque no haya servidor (usa la instantánea).
export default defineConfig({
  plugins: [react(), viteSingleFile()],
  server: { port: 5173 },
})
