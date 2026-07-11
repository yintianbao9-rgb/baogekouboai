/**
 * Vitest setup - R1-B
 *
 * - jsdom 环境已由 vite.config.js test.environment 提供
 * - mock window.api(不依赖 Electron preload)
 * - 提供 localStorage / fetch mock 钩子
 */
import { vi, beforeEach } from 'vitest'

// 干净的 localStorage(jsdom 自带,但隔离一下)
beforeEach(() => {
  try {
    localStorage.clear()
  } catch {}
  if (typeof window !== 'undefined') {
    delete window.api
  }
})

/**
 * 工具:测试中调用 backendClient.call() 时,axios 会走 fetch。
 * 提供一个可控的 fetch mock,测试里通过 setFetchMock(...) 注入。
 */
export function setFetchMock(impl) {
  global.fetch = vi.fn(impl)
}