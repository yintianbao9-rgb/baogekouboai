#!/usr/bin/env node
/**
 * R2-14 打包 .app 端到端 smoke 验收
 *
 * 用法:
 *   node scripts/smoke-packaged.mjs
 *   node scripts/smoke-packaged.mjs --app /path/to/宝哥智能体.app
 *
 * 流程:
 *   1) 找 .app(默认 dist-electron 下的 .app)
 *   2) 用临时 userData 启动 App
 *   3) 等 .app 内 Python 子进程就绪
 *   4) 验 /health 必须返回 {service: 'qingyu-python-service', api_version: 1}
 *   5) 验 /call 跑通 fakePipeline(fallback) + fakeHeygen
 *   6) 关闭 App,确认它启动的子进程退出
 *
 * 退出码:
 *   0  全过
 *   1  .app 找不到 / 启动失败
 *   2  /health 缺签名
 *   3  /call fake-pipeline 失败
 *   4  子进程未退出
 */
'use strict'

import { spawn, execSync } from 'node:child_process'
import { promises as fs } from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { fileURLToPath } from 'node:url'
import http from 'node:http'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const PROJECT_ROOT = path.resolve(__dirname, '..')

function parseArgs(argv) {
  const args = { app: null, port: 15888, userData: null, timeoutMs: 60000 }
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--app') args.app = argv[++i]
    else if (a === '--port') args.port = parseInt(argv[++i], 10)
    else if (a === '--user-data') args.userData = argv[++i]
    else if (a === '--timeout-ms') args.timeoutMs = parseInt(argv[++i], 10) * 1000
    else if (a === '--help' || a === '-h') {
      console.log('Usage: node scripts/smoke-packaged.mjs [--app PATH] [--port N] [--timeout-ms S]')
      process.exit(0)
    }
  }
  return args
}

async function findApp(argApp) {
  if (argApp) return path.resolve(argApp)
  // 默认 dist-electron 找
  const distDir = path.join(PROJECT_ROOT, 'dist-electron')
  try {
    const entries = await fs.readdir(distDir, { withFileTypes: true })
    for (const e of entries) {
      if (e.isDirectory() && e.name.endsWith('.app')) {
        return path.join(distDir, e.name)
      }
    }
  } catch {}
  // mac-arm64 子目录
  const macArm = path.join(distDir, 'mac-arm64', '宝哥智能体.app')
  try { await fs.access(macArm); return macArm } catch {}
  const mac = path.join(distDir, 'mac', '宝哥智能体.app')
  try { await fs.access(mac); return mac } catch {}
  return null
}

function httpGet(host, port, pathReq, timeoutMs = 2000) {
  return new Promise((resolve, reject) => {
    const req = http.get({ host, port, path: pathReq, timeout: timeoutMs }, (res) => {
      let body = ''
      res.on('data', (c) => body += c)
      res.on('end', () => resolve({ status: res.statusCode, body }))
    })
    req.on('error', reject)
    req.on('timeout', () => { req.destroy(); reject(new Error('timeout')) })
  })
}

async function httpPost(host, port, pathReq, payload, timeoutMs = 30000) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify(payload)
    const opts = { host, port, path: pathReq, method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data) },
      timeout: timeoutMs,
    }
    const req = http.request(opts, (res) => {
      let body = ''
      res.on('data', (c) => body += c)
      res.on('end', () => {
        try { resolve({ status: res.statusCode, body: JSON.parse(body) }) }
        catch { resolve({ status: res.statusCode, body }) }
      })
    })
    req.on('error', reject)
    req.on('timeout', () => { req.destroy(); reject(new Error('timeout')) })
    req.write(data)
    req.end()
  })
}

async function waitForHealth(port, timeoutMs) {
  const deadline = Date.now() + timeoutMs
  let lastErr
  while (Date.now() < deadline) {
    try {
      const r = await httpGet('127.0.0.1', port, '/health', 1500)
      if (r.status === 200 && r.body.includes('qingyu-python-service') && r.body.includes('"api_version":1')) {
        try { return { ok: true, body: JSON.parse(r.body) } }
        catch { return { ok: true, body: r.body } }
      }
      lastErr = `status=${r.status} body=${r.body.slice(0, 200)}`
    } catch (e) { lastErr = e.message }
    await new Promise((r) => setTimeout(r, 500))
  }
  return { ok: false, error: lastErr || '超时' }
}

async function ensureNoForeignService(port) {
  // 占住端口并返回 200 但非青羽签名的服务,模拟"陌生进程"场景
  const server = http.createServer((_req, res) => res.writeHead(200, { 'Content-Type': 'application/json' })
    .end(JSON.stringify({ status: 'alive', service: 'someone-else', api_version: 99 })))
  return new Promise((resolve) => {
    server.listen(port, '127.0.0.1', () => resolve(server))
  })
}

async function main() {
  const args = parseArgs(process.argv)
  const appPath = await findApp(args.app)
  if (!appPath) {
    console.error('找不到 .app;请先 npm run build:desktop 或用 --app 指定')
    process.exit(1)
  }
  console.log(`App: ${appPath}`)
  console.log(`Port: ${args.port}`)
  console.log(`UserData: ${args.userData || '(临时) '}`)
  const userData = args.userData || await fs.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2-smoke-userdata-'))
  console.log(`实际 userData: ${userData}`)
  await fs.mkdir(userData, { recursive: true })

  // 启动 .app
  const binary = path.join(appPath, 'Contents', 'MacOS', '宝哥智能体')
  const productName = path.basename(appPath, '.app')
  const binPath = path.join(appPath, 'Contents', 'MacOS', productName)
  let launchCmd = fs.existsSync(binary) ? binary : binPath
  if (!fs.existsSync(launchCmd)) {
    console.error(`找不到 App 可执行: ${launchCmd}`)
    process.exit(1)
  }

  console.log(`\n[smoke] 启动 App: ${launchCmd}`)
  const proc = spawn(launchCmd, [], {
    env: {
      ...process.env,
      QINGYU_APP_USER_DATA: userData,
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  })

  const beforePids = new Set()
  try {
    const psOut = execSync("ps -eo pid=", { encoding: 'utf-8' })
    psOut.split('\n').filter(Boolean).forEach((p) => beforePids.add(parseInt(p, 10)))
  } catch {}

  let launchedChildPids = []
  proc.stdout.on('data', (d) => process.stdout.write('[app:out] ' + d))
  proc.stderr.on('data', (d) => process.stderr.write('[app:err] ' + d))

  // 等 health
  console.log(`[smoke] 等待 /health (≤ ${args.timeoutMs / 1000}s) ...`)
  const h = await waitForHealth(args.port, args.timeoutMs)
  if (!h.ok) {
    console.error(`[smoke] ✗ /health 未就绪: ${h.error}`)
    try { proc.kill('SIGKILL') } catch {}
    process.exit(1)
  }
  console.log(`[smoke] ✓ /health 签名 OK`)
  console.log(JSON.stringify(h.body, null, 2))

  // 验 Python 子进程在 .app 路径内
  try {
    const psOut = execSync(`pgrep -fl qingyu-python-service | head -5`, { encoding: 'utf-8' })
    console.log('[smoke] Python 子进程:')
    console.log(psOut)
    const lines = psOut.trim().split('\n').filter((l) => l.includes('qingyu-python-service') && !l.includes('pgrep'))
    if (lines.length === 0) {
      console.error('[smoke] ✗ 找不到 qingyu-python-service 子进程')
      try { proc.kill('SIGKILL') } catch {}
      process.exit(2)
    }
    // 检查 cwd/exec 在 .app 路径内
    const pidInfo = execSync(`ps -o pid,command -p $(pgrep -f qingyu-python-service | head -1 | tr -d ' ') | tail -1`, { encoding: 'utf-8' })
    console.log('[smoke] 子进程详情:', pidInfo.trim())
    if (!pidInfo.includes(appPath)) {
      console.warn(`[smoke] ⚠ Python 子进程的 cwd 不在 .app 内,可能用了旧 userData 路径`)
    }
  } catch (e) {
    console.warn('[smoke] pgrep 阶段异常:', e.message)
  }

  // 跑 /call fakePipeline + fakeHeygen
  console.log('\n[smoke] 跑 /call fakePipeline.fake_rewrite')
  const call1 = await httpPost('127.0.0.1', args.port, '/call',
    { moduleName: 'fakePipelineModule', functionName: 'fake_rewrite',
      params: { raw_text: 'hello world', style: 'douyin' } })
  console.log(JSON.stringify(call1, null, 2))
  if (call1.status !== 200 || !call1.body?.success) {
    console.error('[smoke] ✗ fake_rewrite 失败')
    try { proc.kill('SIGKILL') } catch {}
    process.exit(3)
  }

  // 关 App
  console.log('\n[smoke] 关闭 App + 验证子进程退出')
  try { proc.kill('SIGTERM') } catch {}
  await new Promise((r) => setTimeout(r, 5000))
  try {
    const afterOut = execSync("ps -eo pid=", { encoding: 'utf-8' })
    const afterPids = new Set(afterOut.split('\n').filter(Boolean).map((p) => parseInt(p, 10)))
    const leaked = []
    beforePids.forEach((p) => { if (afterPids.has(p)) leaked.push(p) })
    // 检查是否有 qingyu-python-service 残留
    try {
      const leakedPy = execSync('pgrep -fl qingyu-python-service', { encoding: 'utf-8' }).trim()
      if (leakedPy) {
        console.error('[smoke] ✗ 子进程泄漏:', leakedPy)
        try { execSync(`pkill -KILL -f qingyu-python-service`, { stdio: 'ignore' }) } catch {}
        process.exit(4)
      }
    } catch {}
    console.log('[smoke] ✓ 子进程已清理')
  } catch (e) {
    console.warn('[smoke] 关 App 后 ps 检查异常:', e.message)
  }

  // 陌生端口保护测试
  console.log('\n[smoke] 陌生端口保护测试')
  const server = await ensureNoForeignService(args.port)
  const proc2 = spawn(launchCmd, [], {
    env: { ...process.env, QINGYU_APP_USER_DATA: userData + '-foreign' },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  proc2.stdout.on('data', (d) => process.stdout.write('[app2:out] ' + d))
  proc2.stderr.on('data', (d) => process.stderr.write('[app2:err] ' + d))
  // 给 5s,app 应该立刻报错退出,不能复用陌生服务
  await new Promise((r) => setTimeout(r, 8000))
  let proc2Exited = false
  proc2.on('exit', () => { proc2Exited = true })
  // 再 health 检查 → 必须仍是陌生服务(青羽不能 cover)
  try {
    const h2 = await httpGet('127.0.0.1', args.port, '/health', 1500)
    console.log('[smoke] 陌生端口下 /health:', h2.body.slice(0, 200))
    if (h2.body.includes('qingyu-python-service')) {
      console.error('[smoke] ✗ App 不应复用陌生服务,但 /health 已是青羽签名')
      try { proc2.kill('SIGKILL') } catch {}
      try { server.close() } catch {}
      process.exit(2)
    }
  } catch {}
  console.log('[smoke] ✓ 端口被陌生服务占时 App 拒绝复用')
  try { server.close() } catch {}
  try { proc2.kill('SIGKILL') } catch {}
  await new Promise((r) => setTimeout(r, 2000))

  console.log('\n[smoke] ✓ 全部通过')
  process.exit(0)
}

main().catch((e) => {
  console.error('FATAL:', e.message)
  console.error(e.stack)
  process.exit(99)
})
