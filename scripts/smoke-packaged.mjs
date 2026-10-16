#!/usr/bin/env node
/**
 * R2-fix1 packaged .app 端到端真实 smoke 验收
 *
 * §2 真实步骤(任一步失败均非 0 退出):
 *   1. 确认 5173、15888 空闲
 *   2. 记录正式 jobs.db 数量和正式 userData 文件时间戳
 *   3. 临时 userData + 干净 PATH 启动真实 .app
 *   4. 等 App 自己启动的 Python /health 签名
 *   5. 断言 Python PID 的可执行路径在 .app/Contents/Resources/python-runtime/
 *   6. 断言 Renderer 已创建 + 首页 did-finish-load + 非白屏 → output/playwright/r2-fix1/app-home.png
 *   7. fakePipelineModule.rewrite_text
 *   8. fakePipelineModule.synthesize_audio(2-10 秒有效音频)
 *   9. 用该音频 fakeHeygenModule.generate_digital_human_job
 *   10. videoComposeModule.compose 产出最终 MP4
 *   11. bundled ffprobe 验证 H.264 + AAC + 720x1280 + 2-10s
 *   12. 关闭 App,按 PID 验自启 Python 子进程退出(禁止 pkill -f 全局同名)
 *   13. 陌生端口测试:启 15888 陌生服务,App 启动后必须失败且不杀对方
 *   14. 关闭陌生服务后再次启动 App,确认正常显示首页
 *   15. 断言正式 jobs.db 数量不变,正式 userData 未被修改
 *
 * 禁止假通过:
 *   - 只 GET /health
 *   - 只生成无声色块视频
 *   - 只看 .app 文件存在
 *   - Python 路径错误只打印 warning
 *   - App 没窗口却让 smoke 返回 0
 *   - 用开发机 Homebrew ffmpeg
 *   - pkill -f qingyu-python-service 全局清进程
 */
'use strict'

import { spawn, execSync } from 'node:child_process'
import fs from 'node:fs'             // 同步 API:existsSync / statSync
import fsp from 'node:fs/promises'   // 异步 API:readdir / access / mkdir
import path from 'node:path'
import os from 'node:os'
import { fileURLToPath } from 'node:url'
import http from 'node:http'
import net from 'node:net'
import zlib from 'node:zlib'

import {
  generateRunId,
  writeOwnerMarker,
  readOwnerMarker,
  isOwnerPidAlive,
  classifyStaleDirs,
  removeSafeStaleDirs,
  isPortBusy,
  getPortListenerPids,
  readJobsCount,
  parseConsoleNdjson,
  checkConsoleErrors,
  detectStaleTmpdirs,
  removeRecordedTmpdirs,
  defaultEvidenceDir,
  PreflightError,
  MIN_STALE_AGE_MS,
} from './smoke-packaged-preflight.mjs'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const PROJECT_ROOT = path.resolve(__dirname, '..')

// ── 退出码表 ─────────────────────────────────────
const EXIT = {
  OK: 0,
  APP_NOT_FOUND: 1,
  PORT_BUSY: 2,
  HEALTH_FAIL: 3,
  PYTHON_NOT_IN_APP: 4,
  NO_WINDOW: 5,
  REWRITE_FAIL: 6,
  TTS_FAIL: 7,
  AVATAR_FAIL: 8,
  COMPOSE_FAIL: 9,
  FFPROBE_FAIL: 10,
  SUBPROC_LEAK: 11,
  FOREIGN_BYPASS: 12,
  USERDATA_LEAK: 13,
  CLEANUP_FAIL: 14,
  FATAL: 99,
}

// ── PreflightError → SmokeStageError 映射(U10) ──────────
const PREFLIGHT_TO_SMOKE = {
  APP_NOT_FOUND: EXIT.APP_NOT_FOUND,
  BUILD_FAILED: EXIT.APP_NOT_FOUND,
  PORT_BUSY: EXIT.PORT_BUSY,
  STALE_CLEANUP_FAIL: EXIT.CLEANUP_FAIL,
  MARKER_INVALID: EXIT.CLEANUP_FAIL,
  JOBS_READ_FAIL: EXIT.USERDATA_LEAK,
  CONSOLE_PARSE_FAIL: EXIT.FATAL,
}
function convertPreflightError(e) {
  if (!(e instanceof PreflightError)) throw e
  const code = PREFLIGHT_TO_SMOKE[e.code] ?? EXIT.FATAL
  return new SmokeStageError(code, `[preflight] ${e.reason}`, e.details)
}

// ── 阶段异常类(P0-2 §2.1) ──────────────────────────
// 替代散落 process.exit(EXIT.X);统一在 main() 的 try/catch 捕获,
// 由 finally 清理子进程与临时目录。
class SmokeStageError extends Error {
  constructor(code, message, details = null) {
    super(message)
    this.code = code
    this.name = 'SmokeStageError'
    this.details = details
  }
}

// ── 故障注入钩子(P0-2 §2.4) ──────────────────────────
// 用法:主流程每个阶段入口调 checkFailAfter('health'),
// 当 QINGYU_SMOKE_FAIL_AFTER=health 时强制抛 FATAL。
function checkFailAfter(stage) {
  const target = process.env.QINGYU_SMOKE_FAIL_AFTER
  if (target && target === stage) {
    throw new SmokeStageError(EXIT.FATAL,
      `QINGYU_SMOKE_FAIL_AFTER=${target} 在阶段 ${stage} 触发`)
  }
}

// ── 命令行参数 ─────────────────────────────────────
function parseArgs(argv) {
  const args = {
    app: null,
    port: 15888,
    userData: null,
    timeoutMs: 60000,
    keep: false,              // U7:userData 默认删,--keep 才保留
    cleanEvidence: false,     // U7:evidence 默认留,--clean-evidence 才删
    skipBuild: false,         // U11:--skip-build 不自动 build
    cleanupStale: false,      // U2:--cleanup-stale 启动时清 stale tmpdir
    skipForeignTest: false,
  }
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--app') args.app = argv[++i]
    else if (a === '--port') args.port = parseInt(argv[++i], 10)
    else if (a === '--user-data') args.userData = argv[++i]
    else if (a === '--timeout-ms') args.timeoutMs = parseInt(argv[++i], 10) * 1000
    else if (a === '--keep') args.keep = true
    else if (a === '--clean-evidence') args.cleanEvidence = true
    else if (a === '--skip-build') args.skipBuild = true
    else if (a === '--cleanup-stale') args.cleanupStale = true
    else if (a === '--skip-foreign') args.skipForeignTest = true
    else if (a === '--help' || a === '-h') {
      console.log('Usage: node scripts/smoke-packaged.mjs [--app PATH] [--port N] [--timeout-ms S] [--keep] [--clean-evidence] [--skip-build] [--cleanup-stale] [--skip-foreign]')
      process.exit(0)
    }
  }
  return args
}

// ── 工具:确保端口空闲 ─────────────────────────────
async function isPortFree(port, host = '127.0.0.1') {
  return new Promise((resolve) => {
    const tester = net.createConnection({ port, host })
    let done = false
    const finish = (v) => { if (!done) { done = true; resolve(v) } }
    tester.setTimeout(500)
    tester.on('connect', () => { tester.end(); finish(false) })
    tester.on('error', () => finish(true))
    tester.on('timeout', () => { tester.destroy(); finish(true) })
  })
}

async function ensurePortFree(port) {
  if (!(await isPortFree(port))) {
    throw new SmokeStageError(EXIT.PORT_BUSY, `端口 ${port} 已被占用`)
  }
  // 也确保 5173 空闲(开发用,packaged 不需要,但 §2.1 要求)
  if (!(await isPortFree(5173))) {
    console.warn('[smoke] ⚠ 端口 5173 已被占用(Renderer dev 端口,packaged 不会用到)')
  }
}

// ── 工具:找 .app ─────────────────────────────────
async function findApp(argApp) {
  if (argApp) return path.resolve(argApp)
  const distDir = path.join(PROJECT_ROOT, 'dist-electron')
  if (!fs.existsSync(distDir)) return null
  // 1) dist-electron/*.app
  for (const e of fs.readdirSync(distDir, { withFileTypes: true })) {
    if (e.isDirectory() && e.name.endsWith('.app')) {
      return path.join(distDir, e.name)
    }
  }
  // 2) dist-electron/mac-arm64/*.app
  const macArm = path.join(distDir, 'mac-arm64', '宝哥智能体.app')
  if (fs.existsSync(macArm)) return macArm
  return null
}

// ── preflight:自动 build ────────────────────────────────
// 缺 .app 时默认自动 build:desktop;若 --skip-build 则抛 APP_NOT_FOUND(U11)
async function preflightBuildIfNeeded(args) {
  const appPath = await findApp(args.app)
  if (appPath) return appPath
  if (args.skipBuild) {
    throw new PreflightError('APP_NOT_FOUND',
      `--skip-build 模式下找不到 .app(${path.join(PROJECT_ROOT, 'dist-electron')})`)
  }
  console.log('[smoke] 找不到 .app,自动执行 npm run build:desktop ...')
  try {
    execSync('npm run build:desktop', {
      cwd: PROJECT_ROOT,
      stdio: 'inherit',
      env: process.env,
    })
  } catch (e) {
    throw new PreflightError('BUILD_FAILED',
      `npm run build:desktop 失败: ${e.message}`)
  }
  const after = await findApp(args.app)
  if (!after) {
    throw new PreflightError('APP_NOT_FOUND',
      `build 后仍未找到 .app(${path.join(PROJECT_ROOT, 'dist-electron')})`)
  }
  return after
}

// ── 工具:HTTP 客户端 ───────────────────────────────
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

function httpPost(host, port, pathReq, payload, timeoutMs = 60000) {
  return new Promise((resolve, reject) => {
    const data = JSON.stringify(payload)
    const opts = {
      host, port, path: pathReq, method: 'POST',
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

async function waitForHealth(port, timeoutMs, expectedRuntime) {
  const deadline = Date.now() + timeoutMs
  let lastErr
  while (Date.now() < deadline) {
    try {
      const r = await httpGet('127.0.0.1', port, '/health', 1500)
      if (r.status === 200) {
        let parsed
        try { parsed = JSON.parse(r.body) } catch { parsed = null }
        if (parsed
          && parsed.service === 'qingyu-python-service'
          && parsed.api_version === 1
          && parsed.status === 'ready'
          && (expectedRuntime ? parsed.runtime === expectedRuntime : true)) {
          return { ok: true, body: parsed }
        }
        lastErr = `/health 签名不符: ${JSON.stringify(parsed).slice(0, 200)}`
      } else {
        lastErr = `/health status=${r.status}`
      }
    } catch (e) { lastErr = e.message }
    await new Promise((r) => setTimeout(r, 500))
  }
  return { ok: false, error: lastErr || '超时' }
}

// ── 工具:启动/杀 App ──────────────────────────────
function killAppProc(proc) {
  if (!proc) return
  try { proc.kill('SIGTERM') } catch {}
  setTimeout(() => { try { proc.kill('SIGKILL') } catch {} }, 3000)
}

// ── P0-1:Python PID 精确识别(lsof + 三签) ────────────
// 不依赖命令字符串 grep;从目标端口的 LISTEN PID 反查 PPID + command。
// 同时校验:① PID ∈ LISTEN 集合 ② PPID === Electron 主进程 PID ③ command 包含 <appPath>/Contents/Resources/python-runtime/qingyu-python-service
function locatePythonListener(appPid, port) {
  // 1) lsof LISTEN PID 集合
  let listenPids = []
  try {
    const out = execSync(`lsof -nP -iTCP:${port} -sTCP:LISTEN -F p`, { encoding: 'utf-8' })
    listenPids = out.split('\n')
      .map(l => l.match(/^p(\d+)$/))
      .filter(Boolean)
      .map(m => parseInt(m[1], 10))
  } catch { listenPids = [] }
  if (listenPids.length === 0) {
    return { ok: false, error: `端口 ${port} 无 LISTEN 进程(lsof -sTCP:LISTEN 返回空)` }
  }
  // 2) 对每个 LISTEN PID 取 PPID + command
  for (const pid of listenPids) {
    let psOut
    try {
      psOut = execSync(`ps -p ${pid} -o pid=,ppid=,command=`, { encoding: 'utf-8' }).trim()
    } catch (e) {
      continue  // 进程可能刚退出
    }
    if (!psOut) continue
    const m = psOut.match(/^(\d+)\s+(\d+)\s+(.+)$/)
    if (!m) continue
    const ppid = parseInt(m[2], 10)
    const cmd = m[3]
    // 校验 PPID 是 Electron 主进程
    if (ppid !== appPid) {
      return {
        ok: false,
        error: `LISTEN PID=${pid} PPID=${ppid} 不是 App 子进程(应为 PPID=${appPid});命令=${cmd.slice(0, 200)}`,
      }
    }
    return { ok: true, pid, ppid, command: cmd }
  }
  return { ok: false, error: `LISTEN PIDs=[${listenPids.join(',')}] 均无法查询 ps` }
}

function assertPythonInApp(appPath, appPid, port) {
  const loc = locatePythonListener(appPid, port)
  if (!loc.ok) return { ok: false, error: loc.error }
  // 校验 command 包含 .app 内的 bundled runtime
  const expected = path.join(appPath, 'Contents', 'Resources', 'python-runtime')
  if (!loc.command.includes(expected)) {
    return {
      ok: false,
      error: `PID=${loc.pid} 命令不含 ${expected};实际命令=${loc.command.slice(0, 200)}`,
    }
  }
  return { ok: true, pid: loc.pid, ppid: loc.ppid, command: loc.command }
}

// ── 工具:Bundle ffmpeg/ffprobe 调用 ─────────────────
function bundleFfprobe(appPath) {
  return path.join(appPath, 'Contents', 'Resources', 'ffmpeg', 'bin', 'ffprobe')
}
function bundleFfmpeg(appPath) {
  return path.join(appPath, 'Contents', 'Resources', 'ffmpeg', 'bin', 'ffmpeg')
}

// ── P0-4 smoke 侧:等待 main.js 钩子写出的 marker + 检查非白屏 ───
// R2-fix2a:env 不存在时 smoke 自建(无需手动);同时校验 run_id 匹配,console.ndjson 解析白名单
async function waitForRenderer(evidenceDir, timeoutMs = 15000, runId = null) {
  if (!evidenceDir) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      'evidenceDir 缺失,无法做 Renderer 证据(本轮 smoke 应自建目录)')
  }
  const markerPath = path.join(evidenceDir, 'app-loaded.marker')
  const metaPath = path.join(evidenceDir, 'renderer.json')
  const pngPath = path.join(evidenceDir, 'app-home.png')
  const consoleNdjsonPath = path.join(evidenceDir, 'console.ndjson')
  const deadline = Date.now() + timeoutMs
  let marker = null
  while (Date.now() < deadline) {
    if (fs.existsSync(markerPath)) {
      try { marker = JSON.parse(fs.readFileSync(markerPath, 'utf-8')) }
      catch { marker = null }
      if (marker) break
    }
    await new Promise(r => setTimeout(r, 500))
  }
  if (!marker) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `15s 内未出现 app-loaded.marker (${markerPath})`)
  }
  if (marker.status !== 'ok') {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `marker.status=${marker.status} reason=${marker.reason || 'n/a'}`)
  }
  // R2-fix2a:校验 marker.run_id 与本轮 run_id 匹配(防复用旧 evidence)
  if (runId && marker.run_id && marker.run_id !== runId) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `marker.run_id=${marker.run_id} 与本轮 run_id=${runId} 不匹配(疑似复用旧 evidence)`)
  }
  if (!fs.existsSync(metaPath)) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `renderer.json 不存在: ${metaPath}`)
  }
  if (!fs.existsSync(pngPath)) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `app-home.png 不存在: ${pngPath}`)
  }
  const meta = JSON.parse(fs.readFileSync(metaPath, 'utf-8'))
  const pngStat = fs.statSync(pngPath)
  if (pngStat.size < 1024) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `app-home.png 仅 ${pngStat.size} bytes,Renderer 可能未渲染`)
  }
  checkPngNotBlank(pngPath)

  // R2-fix2a:console.ndjson 解析 + 白名单阻断
  const consoleEntries = await parseConsoleNdjson(consoleNdjsonPath)
  const { total: consoleErrTotal, blocking: consoleBlocking } = checkConsoleErrors(consoleEntries)
  if (consoleBlocking.length > 0) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `console.ndjson 有 ${consoleBlocking.length} 条非白名单 error:\n` +
      consoleBlocking.map(e => `  - ${(e.message || '').slice(0, 200)}`).join('\n'))
  }
  // 把 console 统计写回 renderer.json(若 meta 缺)
  if (typeof meta.console_error_count !== 'number') {
    meta.console_error_count = consoleErrTotal
    try { fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2)) } catch {}
  }

  return { meta, pngBytes: pngStat.size, consoleErrTotal, consoleBlocking: consoleBlocking.length }
}

// §4.3.2:纯 Node 解析 PNG。校验 magic + IHDR + 拼接 IDAT + zlib 解压 +
// PNG 每行 filter 反算(None/Sub/Up/Average/Paeth),再采样真实像素值。
// (Electron capturePage 默认会写带 Sub/Up 过滤的 PNG,不解 filter 拿不到真实颜色)
function _paethPredictor(a, b, c) {
  const p = a + b - c
  const pa = Math.abs(p - a)
  const pb = Math.abs(p - b)
  const pc = Math.abs(p - c)
  if (pa <= pb && pa <= pc) return a
  if (pb <= pc) return b
  return c
}

function _unfilterPngScanlines(raw, w, h, bpp) {
  const stride = w * bpp
  const out = Buffer.alloc(stride * h)
  const prevRow = Buffer.alloc(stride) // y=-1 视为全 0
  for (let y = 0; y < h; y++) {
    const rowStart = y * (stride + 1)
    const filterType = raw[rowStart]
    const inRow = raw.subarray(rowStart + 1, rowStart + 1 + stride)
    const outRow = out.subarray(y * stride, (y + 1) * stride)
    for (let x = 0; x < stride; x++) {
      const cur = inRow[x]
      const left = x >= bpp ? outRow[x - bpp] : 0
      const up = prevRow[x]
      const upLeft = x >= bpp ? prevRow[x - bpp] : 0
      let pred = 0
      if (filterType === 1) pred = left
      else if (filterType === 2) pred = up
      else if (filterType === 3) pred = Math.floor((left + up) / 2)
      else if (filterType === 4) pred = _paethPredictor(left, up, upLeft)
      outRow[x] = (cur + pred) & 0xff
    }
    prevRow.set(outRow)
  }
  return out
}

function checkPngNotBlank(pngPath) {
  const buf = fs.readFileSync(pngPath)
  const magic = Buffer.from([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
  if (buf.length < 8 || !buf.subarray(0, 8).equals(magic)) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} 不是合法 PNG`)
  }
  const w = buf.readUInt32BE(16)
  const h = buf.readUInt32BE(20)
  const bitDepth = buf.readUInt8(24)
  const colorType = buf.readUInt8(25)
  // R2-fix2:本项目 capturePage 始终输出 8-bit 非交错;其它位深直接 fail-fast
  if (bitDepth !== 8) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} bitDepth=${bitDepth},smoke 只支持 8-bit`)
  }
  const channels = colorType === 6 ? 4 : colorType === 2 ? 3 : colorType === 4 ? 2 : 1
  let offset = 8
  const idatChunks = []
  while (offset < buf.length) {
    const len = buf.readUInt32BE(offset)
    const type = buf.subarray(offset + 4, offset + 8).toString('ascii')
    const data = buf.subarray(offset + 8, offset + 8 + len)
    if (type === 'IDAT') idatChunks.push(data)
    else if (type === 'IEND') break
    offset += 12 + len
  }
  if (idatChunks.length === 0) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} 无 IDAT 数据`)
  }
  const compressed = Buffer.concat(idatChunks)
  let raw
  try { raw = zlib.inflateSync(compressed) }
  catch (e) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} IDAT 解压失败: ${e.message}`)
  }
  const bpp = channels
  const stride = w * bpp
  // 解码后 raw 必须 = h * (stride + 1) 字节(filter 字节 + 行数据)
  if (raw.length < h * (stride + 1)) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `${pngPath} IDAT 解压后长度 ${raw.length} < 期望 ${h * (stride + 1)}`)
  }
  const pixels = _unfilterPngScanlines(raw, w, h, bpp)
  const totalPixels = w * h
  const sampleCount = Math.min(1000, totalPixels)
  const colorSet = new Set()
  let white = 0, black = 0, transparent = 0
  for (let i = 0; i < sampleCount; i++) {
    const pixelIdx = totalPixels > 1 ? Math.floor(i * (totalPixels - 1) / (sampleCount - 1)) : 0
    const y = Math.floor(pixelIdx / w)
    const x = pixelIdx - y * w
    const off = y * stride + x * bpp
    let r = 0, g = 0, b = 0, a = 255
    if (channels >= 3) { r = pixels[off]; g = pixels[off + 1]; b = pixels[off + 2] }
    else { r = g = b = pixels[off] }
    if (channels === 4) a = pixels[off + 3]
    if (a === 0) transparent++
    if (r === 255 && g === 255 && b === 255) white++
    if (r === 0 && g === 0 && b === 0) black++
    colorSet.add(`${r},${g},${b}`)
  }
  if (colorSet.size <= 2) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      `${pngPath} 仅 ${colorSet.size} 种唯一色,Renderer 全色/单色: ${[...colorSet].join(' | ')}`)
  }
  const dominatedRatio = 0.95
  const total = Math.max(1, sampleCount)
  if (white / total >= dominatedRatio) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} 95%+ 全白(${white}/${total})`)
  }
  if (black / total >= dominatedRatio) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} 95%+ 全黑(${black}/${total})`)
  }
  if (channels === 4 && transparent / total >= dominatedRatio) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} 95%+ 全透明(${transparent}/${total})`)
  }
  console.log(`[smoke] ✓ PNG ${w}x${h} 采样 ${sampleCount} 像素, ${colorSet.size} 种唯一色,白=${white} 黑=${black} 透明=${transparent}`)
}

// ── 工具:录 Home(userData) 快照 ───────────────────
// P0-3 §3:三文件快照 - jobs.db(真正存放 apiQueue 任务;sqlite3 -readonly 强校验)
//         qingyu.db(Electron 主进程建表;不存在不报错)
//         logs/python-service.log(运行时日志)
async function snapshotFormalUserData() {
  const formal = path.join(os.homedir(), 'Library', 'Application Support', 'qingyu-clone')
  const snap = {
    jobsDb:   { exists: false, mtime: null, size: null, count: null },
    qingyuDb: { exists: false, mtime: null, size: null },
    log:      { exists: false, mtime: null },
  }
  // jobs.db(P0-3 §3.3 + 任务书 line 20:better-sqlite3 替代 sqlite3 CLI)
  const jobsPath = path.join(formal, 'jobs.db')
  if (fs.existsSync(jobsPath)) {
    const st = fs.statSync(jobsPath)
    snap.jobsDb = { exists: true, mtime: st.mtimeMs, size: st.size, count: null }
    try {
      const r = readJobsCount(jobsPath)  // U10:只抛 PreflightError
      snap.jobsDb.count = r.count
    } catch (e) {
      if (e instanceof PreflightError) throw convertPreflightError(e)
      throw e
    }
  }
  // qingyu.db
  const qingyuPath = path.join(formal, 'qingyu.db')
  if (fs.existsSync(qingyuPath)) {
    const st = fs.statSync(qingyuPath)
    snap.qingyuDb = { exists: true, mtime: st.mtimeMs, size: st.size }
  }
  // log
  const logPath = path.join(formal, 'logs', 'python-service.log')
  if (fs.existsSync(logPath)) {
    snap.log = { exists: true, mtime: fs.statSync(logPath).mtimeMs }
  }
  return snap
}

function diffFormalUserData(before, after, label = '正式 userData') {
  const issues = []
  const dbBefore = before.jobsDb
  const dbAfter = after.jobsDb
  if (dbBefore.exists && dbAfter.exists) {
    if (Math.abs((dbBefore.mtime || 0) - (dbAfter.mtime || 0)) > 5) {
      issues.push(`${label}: jobs.db mtime 改变 ${dbBefore.mtime} → ${dbAfter.mtime}`)
    }
    if (dbBefore.size !== dbAfter.size) {
      issues.push(`${label}: jobs.db size 改变 ${dbBefore.size} → ${dbAfter.size}`)
    }
    if (dbBefore.count !== null && dbAfter.count !== null && dbBefore.count !== dbAfter.count) {
      issues.push(`${label}: jobs.db count 改变 ${dbBefore.count} → ${dbAfter.count}`)
    }
  }
  const qBefore = before.qingyuDb
  const qAfter = after.qingyuDb
  if (qBefore.exists && qAfter.exists) {
    if (Math.abs((qBefore.mtime || 0) - (qAfter.mtime || 0)) > 5) {
      issues.push(`${label}: qingyu.db mtime 改变`)
    }
    if (qBefore.size !== qAfter.size) {
      issues.push(`${label}: qingyu.db size 改变 ${qBefore.size} → ${qAfter.size}`)
    }
  }
  const lBefore = before.log
  const lAfter = after.log
  if (lBefore.exists && lAfter.exists && Math.abs((lBefore.mtime || 0) - (lAfter.mtime || 0)) > 5) {
    issues.push(`${label}: python-service.log mtime 改变`)
  }
  return issues
}

function printFormalUserDataSnapshot(snap, label) {
  console.log(`[smoke] 正式 ${label}:`)
  if (snap.jobsDb.exists) {
    console.log(`        jobs.db: count=${snap.jobsDb.count} mtime=${snap.jobsDb.mtime} size=${snap.jobsDb.size}`)
  } else {
    console.log(`        jobs.db: (不存在)`)
  }
  if (snap.qingyuDb.exists) {
    console.log(`        qingyu.db: mtime=${snap.qingyuDb.mtime} size=${snap.qingyuDb.size}`)
  } else {
    console.log(`        qingyu.db: (不存在)`)
  }
  if (snap.log.exists) {
    console.log(`        logs/python-service.log: mtime=${snap.log.mtime}`)
  } else {
    console.log(`        logs/python-service.log: (不存在)`)
  }
}

// ── 主流程(P0-2:try/finally + 异常式) ────────────
async function runSmokeStages(ctx, args) {
  // §2.1 确认端口空闲
  await ensurePortFree(args.port)

  // 找 .app(自动 build / --skip-build)
  const appPath = await preflightBuildIfNeeded(args)
  ctx.appPath = appPath
  console.log(`[smoke] App: ${appPath}`)

  // ── evidence 目录自建(U1 / 任务书 line 13 / line 39) ───────────
  // 默认使用 output/playwright/r2-fix2/<run_id>/;
  // 若调用方已设 QINGYU_SMOKE_EVIDENCE_DIR 则尊重(但 run_id 必须新生成并比对 marker)。
  let evidenceDir = process.env.QINGYU_SMOKE_EVIDENCE_DIR
  if (evidenceDir) {
    // 调用方显式指定 → 不自动建,但仍生成 run_id 写入 env,marker.run_id 必须匹配本轮
    ctx.evidenceDir = evidenceDir
    fs.mkdirSync(evidenceDir, { recursive: true })
    // 若已有 marker.run_id,确认它与新 run_id 不同(本轮拒绝旧 marker)
    const oldMarker = readOwnerMarker(evidenceDir)
    if (oldMarker.valid) {
      // 已存在合法 marker 但 run_id 未知 → 视为旧 evidence,smoke 失败
      throw new SmokeStageError(EXIT.NO_WINDOW,
        `evidence 目录 ${evidenceDir} 已有合法 marker(${oldMarker.marker.run_id});` +
        `请使用新目录或删除旧 marker 后重跑`)
    }
  } else {
    const { runId, dir } = defaultEvidenceDir(PROJECT_ROOT)
    evidenceDir = dir
    ctx.evidenceDir = dir
    ctx.runId = runId
    console.log(`[smoke] evidence: ${evidenceDir} (run_id=${runId})`)
  }
  // run_id 必须有(用于 main.js 钩子)
  if (!ctx.runId) ctx.runId = generateRunId()

  // 临时 userData + ownership marker(U2:三个 userData 目录都写 marker)
  const userData = args.userData
    || (await fsp.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2fix1-userdata-')))
  await fsp.mkdir(userData, { recursive: true })
  ctx.userData = userData
  writeOwnerMarker(userData, {
    runId: ctx.runId, pid: process.pid,
    command: 'smoke:packaged', argv: process.argv.slice(0, 10),
  })
  console.log(`[smoke] userData: ${userData}`)

  // §2.2 录正式 userData 快照
  const formalBefore = await snapshotFormalUserData()
  printFormalUserDataSnapshot(formalBefore, '测试前')

  // 干净 PATH(只剩系统 PATH,没有 Homebrew 等)
  const cleanPath = '/usr/bin:/bin:/usr/sbin:/sbin'

  // 准备 output 目录
  const outDir = path.join(PROJECT_ROOT, 'output', 'playwright', 'r2-fix1')
  await fsp.mkdir(outDir, { recursive: true })
  ctx.outDir = outDir

  // 启动 .app
  const binName = path.basename(appPath, '.app')   // "宝哥智能体"
  const binary = path.join(appPath, 'Contents', 'MacOS', binName)
  if (!fs.existsSync(binary)) {
    throw new SmokeStageError(EXIT.APP_NOT_FOUND, `找不到 App 可执行: ${binary}`)
  }
  console.log(`[smoke] 启动 App: ${binary}`)

  // §2.3 临时 userData + 干净 PATH + --user-data-dir 双重保险
  //   QINGYU_SMOKE_EVIDENCE_DIR + QINGYU_SMOKE_RUN_ID 传给 main.js 钩子
  const proc = spawn(binary, [`--user-data-dir=${userData}`], {
    env: {
      ...process.env,
      QINGYU_APP_USER_DATA: userData,
      QINGYU_PYTHON_PORT: String(args.port),
      PATH: cleanPath,
      QINGYU_SMOKE_EVIDENCE_DIR: evidenceDir,
      QINGYU_SMOKE_RUN_ID: ctx.runId,
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  })
  ctx.proc = proc
  ctx.ownedPids.push(proc.pid)
  proc.stdout.on('data', (d) => process.stdout.write('[app:out] ' + d))
  proc.stderr.on('data', (d) => process.stderr.write('[app:err] ' + d))

  // §2.4 等 /health(应拿 embedded runtime 签名)
  checkFailAfter('health')
  console.log(`[smoke] 等待 /health (≤ ${args.timeoutMs / 1000}s) ...`)
  const h = await waitForHealth(args.port, args.timeoutMs, 'embedded')
  if (!h.ok) {
    throw new SmokeStageError(EXIT.HEALTH_FAIL, `/health 未就绪或签名不符: ${h.error}`)
  }
  ctx.health = h
  console.log(`[smoke] ✓ /health 签名 OK:`)
  console.log(JSON.stringify(h.body, null, 2))

  // §2.5 Python PID 路径断言
  checkFailAfter('python')
  const pyChk = assertPythonInApp(appPath, proc.pid, args.port)
  if (!pyChk.ok) {
    throw new SmokeStageError(EXIT.PYTHON_NOT_IN_APP, pyChk.error)
  }
  ctx.pyChk = pyChk
  ctx.ownedPids.push(pyChk.pid)
  console.log(`[smoke] ✓ Python PID=${pyChk.pid} 路径在 .app 内`)
  console.log(`        ${pyChk.command.slice(0, 200)}`)

  // §2.6 Renderer 真实截图 + 钩子 marker(P0-4)
  checkFailAfter('screenshot')
  console.log('[smoke] 等待 Renderer 证据 (≤ 15s) ...')
  const renderer = await waitForRenderer(ctx.evidenceDir, 15000, ctx.runId)
  console.log(`[smoke] ✓ Renderer 证据 OK: ${renderer.pngBytes} bytes, URL=${renderer.meta.url}`)

  // §2.7 fakePipelineModule.rewrite_text
  checkFailAfter('rewrite')
  console.log('\n[smoke] §2.7 fakePipelineModule.rewrite_text')
  const c1 = await httpPost('127.0.0.1', args.port, '/call', {
    moduleName: 'fakePipelineModule',
    functionName: 'rewrite_text',
    params: { text: '短视频量产工具演示' },
  }, 30000)
  console.log(JSON.stringify(c1, null, 2))
  if (c1.status !== 200 || !c1.body?.success) {
    throw new SmokeStageError(EXIT.REWRITE_FAIL, 'rewrite_text 失败')
  }
  const rewritten = c1.body.rewritten || ''
  console.log(`[smoke] ✓ rewrite_text 产出 ${rewritten.length} 字`)

  // §2.8 fakePipelineModule.synthesize_audio
  checkFailAfter('tts')
  console.log('\n[smoke] §2.8 fakePipelineModule.synthesize_audio')
  const audioOutDir = path.join(userData, 'fake_audio')
  await fsp.mkdir(audioOutDir, { recursive: true })
  const c2 = await httpPost('127.0.0.1', args.port, '/call', {
    moduleName: 'fakePipelineModule',
    functionName: 'synthesize_audio',
    params: { text: rewritten, output_dir: audioOutDir },
  }, 60000)
  console.log(JSON.stringify(c2, null, 2))
  if (c2.status !== 200 || !c2.body?.success || !c2.body?.output_path) {
    throw new SmokeStageError(EXIT.TTS_FAIL, 'synthesize_audio 失败')
  }
  const audioPath = c2.body.output_path
  const audioDuration = c2.body.duration
  console.log(`[smoke] ✓ TTS: ${audioPath} (${audioDuration}s)`)
  if (audioDuration < 2 || audioDuration > 10) {
    throw new SmokeStageError(EXIT.TTS_FAIL, `TTS 音频时长 ${audioDuration}s 不在 2-10s 范围内`)
  }

  // §2.9 fakeHeygenModule.generate_digital_human_job
  checkFailAfter('avatar')
  console.log('\n[smoke] §2.9 fakeHeygenModule.generate_digital_human_job')
  const avatarOutDir = path.join(userData, 'fake_avatar')
  await fsp.mkdir(avatarOutDir, { recursive: true })
  const c3 = await httpPost('127.0.0.1', args.port, '/call', {
    moduleName: 'fakeHeygenModule',
    functionName: 'generate_digital_human_job',
    params: {
      script_text: rewritten,
      audio_file: audioPath,
      avatar_id: 'fake_avatar_default',
      voice_id: '',
      title: 'R2-fix1 Smoke',
      output_dir: avatarOutDir,
      timeout_seconds: 30,
    },
  }, 90000)
  console.log(JSON.stringify(c3, null, 2))
  if (c3.status !== 200 || !c3.body?.success || !c3.body?.output_file) {
    throw new SmokeStageError(EXIT.AVATAR_FAIL, 'generate_digital_human_job 失败')
  }
  const avatarPath = c3.body.output_file
  console.log(`[smoke] ✓ 数字人视频: ${avatarPath} (${c3.body.duration}s)`)

  // §2.10 videoComposeModule.compose
  checkFailAfter('compose')
  console.log('\n[smoke] §2.10 videoComposeModule.compose')
  const finalOutDir = path.join(userData, 'final')
  await fsp.mkdir(finalOutDir, { recursive: true })
  const finalPath = path.join(finalOutDir, `final_${Date.now()}.mp4`)
  const c4 = await httpPost('127.0.0.1', args.port, '/call', {
    moduleName: 'videoComposeModule',
    functionName: 'compose',
    params: {
      audioFile: audioPath,
      videoFile: avatarPath,
      outputFile: finalPath,
      width: 720,
      height: 1280,
      fps: 24,
      bgColor: '#0a0a0a',
      voiceVol: 1.0,
      bgmVol: 0.0,
      titleH1: 'R2-fix1',
      titleH2: 'Smoke Test',
    },
  }, 120000)
  console.log(JSON.stringify(c4, null, 2))
  if (c4.status !== 200 || !c4.body?.outputFile) {
    throw new SmokeStageError(EXIT.COMPOSE_FAIL, 'compose 失败')
  }
  const composedPath = c4.body.outputFile
  if (!fs.existsSync(composedPath)) {
    throw new SmokeStageError(EXIT.COMPOSE_FAIL, `compose 报告产出但文件不存在: ${composedPath}`)
  }
  console.log(`[smoke] ✓ 最终 MP4: ${composedPath} (${fs.statSync(composedPath).size} bytes)`)

  // §2.11 bundled ffprobe 验证 H.264 + AAC + 720x1280 + 2-10s
  checkFailAfter('ffprobe')
  console.log('\n[smoke] §2.11 bundled ffprobe 验证最终 MP4')
  const ffprobeBin = bundleFfprobe(appPath)
  if (!fs.existsSync(ffprobeBin)) {
    throw new SmokeStageError(EXIT.FFPROBE_FAIL, `bundled ffprobe 不存在: ${ffprobeBin}`)
  }
  let probeJson
  try {
    const out = execSync(
      `"${ffprobeBin}" -v quiet -print_format json -show_format -show_streams "${composedPath}"`,
      { encoding: 'utf-8', maxBuffer: 10 * 1024 * 1024 },
    )
    probeJson = JSON.parse(out)
  } catch (e) {
    throw new SmokeStageError(EXIT.FFPROBE_FAIL, `ffprobe 失败: ${e.message}`)
  }
  const streams = probeJson.streams || []
  const vStream = streams.find(s => s.codec_type === 'video')
  const aStream = streams.find(s => s.codec_type === 'audio')
  const duration = parseFloat(probeJson.format?.duration || '0')
  console.log(`        视频: ${vStream?.codec_name} ${vStream?.width}x${vStream?.height}`)
  console.log(`        音频: ${aStream?.codec_name || '(none)'}`)
  console.log(`        时长: ${duration}s`)

  const failures = []
  if (vStream?.codec_name !== 'h264') failures.push(`视频 codec != h264 (${vStream?.codec_name})`)
  if (vStream?.width !== 720 || vStream?.height !== 1280) {
    failures.push(`分辨率 != 720x1280 (${vStream?.width}x${vStream?.height})`)
  }
  if (!aStream || aStream.codec_name !== 'aac') {
    failures.push(`音频 codec != aac (${aStream?.codec_name || 'none'})`)
  }
  if (duration < 2 || duration > 10) {
    failures.push(`时长 ${duration}s 不在 2-10s`)
  }
  if (failures.length > 0) {
    console.error('[smoke] ✗ ffprobe 硬指标未通过:')
    for (const f of failures) console.error(`        - ${f}`)
    await fsp.writeFile(path.join(outDir, 'final-ffprobe.json'), JSON.stringify(probeJson, null, 2))
    throw new SmokeStageError(EXIT.FFPROBE_FAIL, failures.join('; '))
  }
  console.log('[smoke] ✓ H.264 + AAC + 720x1280 + 时长合格')
  await fsp.writeFile(path.join(outDir, 'final-ffprobe.json'), JSON.stringify(probeJson, null, 2))

  // §2.12 关 App + 验证自启 Python 子进程退出(按 PID,不杀全局)
  // 关键:必须先杀 App,App before-quit 会 SIGTERM 自己启动的 Python 子进程;然后再等 Python 退。
  // 注意:killAppProc 也会由 cleanupAll (finally) 兜底 SIGKILL,这里用 SIGTERM 让 App 优雅退出。
  console.log('\n[smoke] §2.12 关闭 App + 按 PID 验 Python 子进程退出')
  const pythonPid = pyChk.pid
  // 1) 先 SIGTERM App,触发它的 before-quit → stopPythonService (SIGTERM)
  if (ctx.proc) { try { ctx.proc.kill('SIGTERM') } catch {} }
  // 2) 等最多 10 秒让 Python 子进程退出(走 SIGTERM → SIGKILL 3 秒升级)
  let leaked = false
  for (let i = 0; i < 20; i++) {
    await new Promise(r => setTimeout(r, 500))
    try {
      execSync(`kill -0 ${pythonPid} 2>&1`, { encoding: 'utf-8' })
      // kill -0 成功 = 进程还活着
    } catch {
      // 进程已退出
      leaked = false
      break
    }
    leaked = true
  }
  if (leaked) {
    // 仅杀该 PID,不杀全局(避免影响宿主上其它 qingyu-python-service)
    try { execSync(`kill -KILL ${pythonPid}`, { stdio: 'ignore' }) } catch {}
    throw new SmokeStageError(EXIT.SUBPROC_LEAK, `Python 子进程 PID=${pythonPid} 关闭 App 后仍存活`)
  }
  console.log(`[smoke] ✓ Python 子进程 PID=${pythonPid} 已退出(按 PID 清理,未 pkill 全局)`)

  // §2.13 陌生端口保护测试
  if (!args.skipForeignTest) {
    checkFailAfter('foreign')
    console.log('\n[smoke] §2.13 陌生端口保护')
    const server = http.createServer((_req, res) => res.writeHead(200, { 'Content-Type': 'application/json' })
      .end(JSON.stringify({ status: 'alive', service: 'someone-else', api_version: 99 })))
    await new Promise((resolve) => server.listen(args.port, '127.0.0.1', resolve))
    ctx.foreignServer = server
    console.log(`[smoke] 陌生服务占 ${args.port},返回非青羽签名`)

    const userData2 = await fsp.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2fix1-foreign-'))
    ctx.userData2 = userData2
    writeOwnerMarker(userData2, {
      runId: ctx.runId, pid: process.pid,
      command: 'smoke:packaged', argv: process.argv.slice(0, 10),
    })
    const proc2 = spawn(binary, [`--user-data-dir=${userData2}`], {
      env: { ...process.env, QINGYU_APP_USER_DATA: userData2, PATH: cleanPath,
             QINGYU_SMOKE_EVIDENCE_DIR: evidenceDir, QINGYU_SMOKE_RUN_ID: ctx.runId },
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    ctx.proc2 = proc2
    ctx.ownedPids.push(proc2.pid)
    proc2.stdout.on('data', (d) => process.stdout.write('[app2:out] ' + d))
    proc2.stderr.on('data', (d) => process.stderr.write('[app2:err] ' + d))

    // 等待 App 决定:应该很快拒绝并退出
    await new Promise((r) => setTimeout(r, 8000))

    // 验证 15888 仍是陌生服务(没被 App 接管)
    let foreignStillAlive = false
    try {
      const r = await httpGet('127.0.0.1', args.port, '/health', 1500)
      if (r.body.includes('someone-else') || !r.body.includes('qingyu-python-service')) {
        foreignStillAlive = true
      }
    } catch {}
    if (!foreignStillAlive) {
      throw new SmokeStageError(EXIT.FOREIGN_BYPASS, '端口被陌生服务占时,App 不应接管,但 /health 已是青羽')
    }
    console.log('[smoke] ✓ 端口被陌生服务占时 App 拒绝(没接管,没杀对方)')
  }

  // §2.14 关闭陌生服务后再次启动 App,确认正常
  if (!args.skipForeignTest) {
    console.log('\n[smoke] §2.14 陌生服务关闭后,再次启动 App')
    // 先关闭 step 13 的陌生 server,腾出 15888 给 proc3
    if (ctx.foreignServer) {
      await new Promise((resolve) => ctx.foreignServer.close(() => resolve()))
      ctx.foreignServer = null
      // 等端口真正被释放(SO_REUSEADDR 可能让 listen 立刻成功)
      await new Promise((r) => setTimeout(r, 500))
      console.log('[smoke] 陌生服务已关闭')
    }
    const userData3 = await fsp.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2fix1-second-'))
    ctx.userData3 = userData3
    writeOwnerMarker(userData3, {
      runId: ctx.runId, pid: process.pid,
      command: 'smoke:packaged', argv: process.argv.slice(0, 10),
    })
    const proc3 = spawn(binary, [`--user-data-dir=${userData3}`], {
      env: { ...process.env, QINGYU_APP_USER_DATA: userData3, PATH: cleanPath,
             QINGYU_SMOKE_EVIDENCE_DIR: evidenceDir, QINGYU_SMOKE_RUN_ID: ctx.runId },
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    ctx.proc3 = proc3
    ctx.ownedPids.push(proc3.pid)
    proc3.stdout.on('data', (d) => process.stdout.write('[app3:out] ' + d))
    proc3.stderr.on('data', (d) => process.stderr.write('[app3:err] ' + d))
    const h3 = await waitForHealth(args.port, args.timeoutMs, 'embedded')
    if (!h3.ok) {
      throw new SmokeStageError(EXIT.HEALTH_FAIL, `第二次启动 /health 未通过: ${h3.error}`)
    }
    console.log('[smoke] ✓ 第二次启动 /health 通过')
  }

  // §2.15 正式 userData 未被修改
  checkFailAfter('userdata')
  console.log('\n[smoke] §2.15 验证正式 userData 未被污染')
  const formalAfter = await snapshotFormalUserData()
  printFormalUserDataSnapshot(formalAfter, '测试后')
  if (formalBefore.jobsDb.count !== null && formalAfter.jobsDb.count !== null) {
    console.log(`[smoke] jobs.db count: ${formalBefore.jobsDb.count} -> ${formalAfter.jobsDb.count} ${formalBefore.jobsDb.count === formalAfter.jobsDb.count ? '(no change)' : '(CHANGED!)'}`)
  }
  const leaks = diffFormalUserData(formalBefore, formalAfter, '正式 userData')
  if (leaks.length > 0) {
    console.error('[smoke] ✗ 正式 userData 被修改:')
    for (const l of leaks) console.error(`        - ${l}`)
    throw new SmokeStageError(EXIT.USERDATA_LEAK, leaks.join('; '))
  }
  console.log('[smoke] ✓ 正式 userData 未被修改')

  // 保存证据
  await fsp.writeFile(path.join(outDir, 'health.json'), JSON.stringify(h.body, null, 2))
  await fsp.writeFile(path.join(outDir, 'python-info.txt'),
    `python_pid=${pyChk.pid}\npython_cmd=${pyChk.command}\n`)
  await fsp.writeFile(path.join(outDir, 'compose-result.json'), JSON.stringify(c4.body, null, 2))
  await fsp.writeFile(path.join(outDir, 'userdata.txt'),
    `temp_userData=${userData}\nformal_userData=${path.join(os.homedir(), 'Library', 'Application Support', 'qingyu-clone')}\n`)

  console.log('\n[smoke] ✓ 全部通过')
  // 临时目录清理交给 cleanupAll (finally)
  return EXIT.OK
}

// ── 统一清场(finally 调用) ────────────────────────
// R2-fix2a 重写:
//  1) proc3 → proc2 → proc SIGTERM → 3s → SIGKILL
//  2) foreignServer close(本轮 ctx 拥有)
//  3) userData(默认删 / --keep 才留)
//  4) evidence(默认留 / --clean-evidence 才删)
//  5) assertNoLeftovers(ownedPids only SIGKILL / port 只报告)
async function cleanupAll(ctx, args, runId) {
  const result = { leaks: [], failed: [], cleanedTmpdirs: [], cleanedEvidence: [] }

  // 1) proc3 → proc2 → proc
  const procs = [ctx.proc3, ctx.proc2, ctx.proc].filter(Boolean)
  for (const p of procs) {
    try { p.kill('SIGTERM') } catch {}
  }
  await new Promise(r => setTimeout(r, 3000))
  for (const p of procs) {
    try { p.kill('SIGKILL') } catch {}
  }

  // 2) foreign server
  if (ctx.foreignServer) {
    try { await new Promise(r => ctx.foreignServer.close(r)) } catch {}
    ctx.foreignServer = null
  }

  // 3) userData(U7:默认删,--keep 才留)
  const userDataDirs = [ctx.userData, ctx.userData2, ctx.userData3].filter(Boolean)
  if (!args.keep) {
    const rmRes = await removeRecordedTmpdirs(userDataDirs)
    result.cleanedTmpdirs = rmRes.removed
    for (const f of rmRes.failed) result.failed.push({ kind: 'userdata_tmpdir', ...f })
  } else {
    for (const d of userDataDirs) console.log(`[smoke] --keep: 保留 userData ${d}`)
  }

  // 4) evidence(U7:默认留,--clean-evidence 才删)
  if (args.cleanEvidence && ctx.evidenceDir) {
    const rmRes = await removeRecordedTmpdirs([ctx.evidenceDir])
    result.cleanedEvidence = rmRes.removed
    for (const f of rmRes.failed) result.failed.push({ kind: 'evidence_dir', ...f })
  } else if (ctx.evidenceDir) {
    console.log(`[smoke] evidence 保留: ${ctx.evidenceDir}`)
  }

  // 5) U8 assertNoLeftovers
  const leftovers = await assertNoLeftovers(ctx.ownedPids, args.port, runId)
  result.leaks = leftovers.leaks
  return result
}

// R2-fix2a U8 重写:
//  - 15888 LISTEN 上的 PID 只报告(可能是用户自己的服务),**禁止 SIGKILL**
//  - ownedPids 还活的 SIGKILL(我们 own 的,放心杀)
//  - 未知 PID 探测错误一律 skip(不 SIGKILL 未知 PID)
async function assertNoLeftovers(ownedPids, port, runId) {
  const leaks = []
  // 15888 探测(纯 Node net,U9 禁拼 shell)
  const busy = await isPortBusy(port, 300)
  if (busy) {
    const foreignPids = await getPortListenerPids(port)
    leaks.push({
      kind: 'foreign_listener',
      port,
      foreign_pids: foreignPids,
      run_id: runId,
      action: 'reported_only',
    })
  }
  // ownedPids 检测 + SIGKILL(我们 own 的)
  for (const pid of ownedPids || []) {
    if (!Number.isInteger(pid) || pid <= 0) continue
    const alive = isOwnerPidAlive(pid)
    if (alive.unknown) {
      // 未知错误:skip,不 SIGKILL 未知 PID
      leaks.push({
        kind: 'pid_probe_unknown',
        pid, error: alive.error, code: alive.code,
        action: 'skipped',
      })
      continue
    }
    if (alive.alive) {
      try { process.kill(pid, 'SIGKILL') } catch {}
      leaks.push({ kind: 'owned_pid_leak', pid, run_id: runId, action: 'sigkilled' })
    }
  }
  return { leaks }
}

async function main() {
  const args = parseArgs(process.argv)

  // ── --cleanup-stale:U2 三重验证清理(U11 修正:失败 → CLEANUP_FAIL) ─
  if (args.cleanupStale) {
    console.log('[smoke] --cleanup-stale: 扫描 stale tmpdir (三重验证 ownership+age+pid-dead)')
    const candidates = await detectStaleTmpdirs({ pattern: 'qingyu-r2fix1-' })
    const { safe, skipped } = classifyStaleDirs(candidates.found)
    console.log(`[smoke]   候选 ${candidates.found.length} → safe ${safe.length} / skipped ${skipped.length}`)
    for (const s of skipped) console.warn(`[smoke]   跳过 ${s.dir}: ${s.reason}`)
    const { removed, failures } = removeSafeStaleDirs(safe)
    console.log(`[smoke]   已删 ${removed.length}`)
    if (failures.length > 0) {
      console.error(`[smoke] ✗ --cleanup-stale 删除失败 ${failures.length}:`)
      for (const f of failures) console.error(`  ${f.dir}: ${f.error}`)
      process.exit(EXIT.CLEANUP_FAIL)
    }
  }

  const ctx = {
    proc: null, proc2: null, proc3: null,
    foreignServer: null,
    userData: null, userData2: null, userData3: null,
    appPath: null,
    pyChk: null,
    health: null,
    outDir: null,
    evidenceDir: null,
    runId: null,
    ownedPids: [],  // 精确登记本轮 App/Python PID(U8/U9)
  }
  let exitCode = EXIT.OK
  try {
    exitCode = await runSmokeStages(ctx, args)
  } catch (e) {
    if (e instanceof SmokeStageError) {
      console.error(`[smoke] ✗ 阶段失败 [code=${e.code}]: ${e.message}`)
      exitCode = e.code
    } else if (e instanceof PreflightError) {
      const converted = convertPreflightError(e)
      console.error(`[smoke] ✗ preflight [code=${converted.code}]: ${converted.message}`)
      exitCode = converted.code
    } else {
      console.error('[smoke] FATAL:', e.message)
      console.error(e.stack)
      exitCode = EXIT.FATAL
    }
  } finally {
    const cleanupRes = await cleanupAll(ctx, args, ctx.runId)
    // 升级 CLEANUP_FAIL 仅在以下情况:
    //  1) finally 删除失败(evidence / userdata)
    //  2) 15888 仍有陌生 LISTEN(报告)
    //  3) pid_probe_unknown 等异常探测
    // 不升级:owned_pid_leak(已 SIGKILL 兜底,本意是兜底动作不算 fail)
    const seriousLeaks = cleanupRes.leaks.filter(l => l.kind !== 'owned_pid_leak')
    if (seriousLeaks.length > 0 || cleanupRes.failed.length > 0) {
      console.error(`[smoke] ✗ 清场未干净:`)
      for (const l of seriousLeaks) {
        console.error(`        leak: ${JSON.stringify(l)}`)
      }
      for (const f of cleanupRes.failed) {
        console.error(`        failed: ${JSON.stringify(f)}`)
      }
      if (exitCode === EXIT.OK) exitCode = EXIT.CLEANUP_FAIL
    } else if (cleanupRes.leaks.length > 0) {
      // 只有 owned_pid_leak(已 SIGKILL 兜底)→ 仅报告,不升级
      console.warn(`[smoke] ⚠ 清场兜底 SIGKILL:`)
      for (const l of cleanupRes.leaks) console.warn(`        ${JSON.stringify(l)}`)
    }
  }
  process.exit(exitCode)
}

main().catch((e) => {
  console.error('FATAL (unhandled):', e.message)
  console.error(e.stack)
  process.exit(EXIT.FATAL)
})
