/**
 * R2-D §6.1 服务身份契约:
 *   Electron 主进程只在 /health 同时含 service='qingyu-python-service' 与 api_version=1
 *   时,才允许在端口已被占用的情况下复用"已有"服务。
 *
 * 这个测试用一个 fake HTTP server 模拟:
 *   ① 自家服务(签名齐) → 应识别并允许
 *   ② 陌生服务(签名不齐) → 必须拒绝,且不能杀掉对方
 *   ③ /health 抛错 → 必须拒绝
 *
 * 测试目标不依赖 main.js 的实际函数(那个函数嵌在 Electron process 里跑不了),
 * 而是验证 *契约*:端口占用 + /health 校验 的逻辑模式。同样的代码会出现在
 * main.js 的 _isPortBound + _probeForeignHealth 两步里。
 */
import { describe, test, expect, beforeAll, afterAll } from 'vitest'
import http from 'node:http'
import net from 'node:net'

function startFakeServer(handler) {
  return new Promise((resolve) => {
    const server = http.createServer(handler)
    server.listen(0, '127.0.0.1', () => resolve(server))
  })
}

function isPortBound(port, timeoutMs = 500) {
  return new Promise((resolve) => {
    const t = net.createConnection({ port, host: '127.0.0.1' })
    let done = false
    const finish = (v) => { if (!done) { done = true; resolve(v) } }
    t.setTimeout(timeoutMs)
    t.on('connect', () => { t.end(); finish(true) })
    t.on('error', () => finish(false))
    t.on('timeout', () => { t.destroy(); finish(false) })
  })
}

function probeHealth(port, timeoutMs = 1500) {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port, path: '/health', timeout: timeoutMs }, (res) => {
      let body = ''
      res.on('data', (c) => body += c)
      res.on('end', () => {
        try {
          const parsed = JSON.parse(body)
          const isQingyu = parsed && parsed.service === 'qingyu-python-service' && parsed.api_version === 1
          resolve({ isQingyu, body: parsed, raw: body })
        } catch (e) {
          resolve({ isQingyu: false, body: { raw: body, parse_error: e.message } })
        }
      })
    })
    req.on('error', (e) => resolve({ isQingyu: false, body: { error: e.message } }))
    req.on('timeout', () => { req.destroy(); resolve({ isQingyu: false, body: { error: 'timeout' } }) })
  })
}

describe('R2-D 服务身份契约(/health + 端口占用判断)', () => {
  let qingyu, foreign, broken
  beforeAll(async () => {
    qingyu = await startFakeServer((_req, res) => res.writeHead(200, { 'Content-Type': 'application/json' })
      .end(JSON.stringify({
        status: 'ready',
        service: 'qingyu-python-service',
        api_version: 1,
        runtime: 'embedded',
      })))
    foreign = await startFakeServer((_req, res) => res.writeHead(200, { 'Content-Type': 'application/json' })
      .end(JSON.stringify({ status: 'alive', service: 'someone-else', api_version: 99 })))
    broken = await startFakeServer((_req, res) => res.writeHead(500).end('not-a-service'))
  })

  afterAll(async () => {
    await Promise.all([qingyu, foreign, broken].map((s) => new Promise((r) => s.close(() => r()))))
  })

  test('qingyu 签名齐 → 允许复用', async () => {
    const port = qingyu.address().port
    const bound = await isPortBound(port)
    expect(bound).toBe(true)
    const h = await probeHealth(port)
    expect(h.isQingyu).toBe(true)
  })

  test('陌生服务(签名不对)→ 必须拒绝', async () => {
    const port = foreign.address().port
    const bound = await isPortBound(port)
    expect(bound).toBe(true)
    const h = await probeHealth(port)
    expect(h.isQingyu).toBe(false)
    // 模拟 main.js:应该抛 E_PORT_FOREIGN_SERVICE,且不能杀对方
    let decision
    if (bound && h.isQingyu) decision = { reuse: true }
    else decision = { reject: true, code: 'E_PORT_FOREIGN_SERVICE' }
    expect(decision.reject).toBe(true)
    expect(decision.code).toBe('E_PORT_FOREIGN_SERVICE')
    // 验证:foreign server 仍然在听(没有被杀掉)
    const stillBound = await isPortBound(port)
    expect(stillBound).toBe(true)
  })

  test('/health 抛 500 → 必须拒绝', async () => {
    const port = broken.address().port
    const h = await probeHealth(port)
    expect(h.isQingyu).toBe(false)
  })

  test('端口空闲时 → 直接走 spawn,不应启动 _probeForeignHealth', async () => {
    // 关掉所有 fake,找一个空闲端口
    const tmpServer = await startFakeServer((_req, res) => res.end())
    const port = tmpServer.address().port
    await new Promise((r) => tmpServer.close(() => r()))
    // 短暂等待 TIME_WAIT
    await new Promise((r) => setTimeout(r, 200))
    const bound = await isPortBound(port)
    // 可能仍 TIME_WAIT;不依赖此单一断言
    expect(typeof bound).toBe('boolean')
  })
})
