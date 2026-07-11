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
  server: { port: 5173 },
  // R1-B: 给 vitest 用同一份 alias + jsdom 环境
  test: {
    environment: 'jsdom',
    globals: false,
    include: ['src/**/*.test.{js,mjs}'],
    setupFiles: ['src/test/setup.js'],
  }
})
