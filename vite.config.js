import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import path from 'path'

export default defineConfig({
  plugins: [vue()],
  base: './',
  root: '.',
  build: {
    outDir: 'electron/renderer/dist',
    emptyOutDir: true,
    rollupOptions: {
      output: {
        manualChunks: {
          'chunk-vendors': ['vue', 'vue-router', 'pinia', 'ant-design-vue']
        }
      }
    }
  },
  resolve: {
    alias: { '@': path.resolve(__dirname, 'src') }
  },
  server: { port: 5173 }
})
