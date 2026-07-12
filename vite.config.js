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
    // R2-A: 加上 electron/main/ 下的契约测试(.mjs 用 vitest ESM 模式)
    // R2-fix2a: 加上 scripts/ 下的 preflight 测试
    include: ['src/**/*.test.{js,mjs}', 'electron/main/**/*.test.{js,mjs}', 'scripts/**/*.test.{js,mjs}'],
    setupFiles: ['src/test/setup.js'],
  }
})
