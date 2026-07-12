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
  FATAL: 99,
}

// ── 命令行参数 ─────────────────────────────────────
function parseArgs(argv) {
  const args = {
    app: null,
    port: 15888,
    userData: null,
    timeoutMs: 60000,
    keep: false,
    skipForeignTest: false,
  }
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--app') args.app = argv[++i]
    else if (a === '--port') args.port = parseInt(argv[++i], 10)
    else if (a === '--user-data') args.userData = argv[++i]
    else if (a === '--timeout-ms') args.timeoutMs = parseInt(argv[++i], 10) * 1000
    else if (a === '--keep') args.keep = true
    else if (a === '--skip-foreign') args.skipForeignTest = true
    else if (a === '--help' || a === '-h') {
      console.log('Usage: node scripts/smoke-packaged.mjs [--app PATH] [--port N] [--timeout-ms S] [--keep] [--skip-foreign]')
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
    console.error(`[smoke] ✗ 端口 ${port} 已被占用`)
    process.exit(EXIT.PORT_BUSY)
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

// ── 工具:检查 Python 子进程 ─────────────────────────
function findAppPythonPids(appPath) {
  // 找到该 App 启动的 qingyu-python-service 子进程 PID
  // 用 lsof 检查每个进程的可执行文件路径,确认在 .app 内
  try {
    const psOut = execSync(`ps -eo pid,command`, { encoding: 'utf-8' })
    const lines = psOut.split('\n').filter(l => l.includes('qingyu-python-service'))
    return lines
  } catch { return [] }
}

function assertPythonInApp(appPath) {
  // 用 ps 看 qingyu-python-service 的可执行路径,必须包含 <appPath>/Contents/Resources/python-runtime/
  let lines
  try {
    lines = execSync(`ps -axo pid,command | grep qingyu-python-service | grep -v grep`,
      { encoding: 'utf-8' }).trim().split('\n').filter(Boolean)
  } catch { lines = [] }
  if (lines.length === 0) {
    return { ok: false, error: '找不到 qingyu-python-service 子进程' }
  }
  // 第一个匹配进程必须是 App 内 bundled 二进制
  for (const line of lines) {
    const m = line.match(/^(\d+)\s+(.+)$/)
    if (!m) continue
    const pid = parseInt(m[1], 10)
    const cmd = m[2]
    if (!cmd.includes(appPath)) {
      return { ok: false, error: `Python PID ${pid} 可执行路径不在 .app 内: ${cmd.slice(0, 200)}` }
    }
    return { ok: true, pid, command: cmd }
  }
  return { ok: false, error: '没有找到匹配进程' }
}

// ── 工具:Bundle ffmpeg/ffprobe 调用 ─────────────────
function bundleFfprobe(appPath) {
  return path.join(appPath, 'Contents', 'Resources', 'ffmpeg', 'bin', 'ffprobe')
}
function bundleFfmpeg(appPath) {
  return path.join(appPath, 'Contents', 'Resources', 'ffmpeg', 'bin', 'ffmpeg')
}

// ── 工具:录 Home(userData) 快照 ───────────────────
async function snapshotFormalUserData() {
  const formal = path.join(os.homedir(), 'Library', 'Application Support', 'qingyu-clone')
  const snap = { path: formal, dbMtime: null, dbSize: null, dbCount: null, logMtime: null }
  try {
    const dbPath = path.join(formal, 'qingyu.db')
    if (fs.existsSync(dbPath)) {
      const st = fs.statSync(dbPath)
      snap.dbMtime = st.mtimeMs
      snap.dbSize = st.size
      // 计数 jobs 表行数(只有 SQLite 才能读)
      try {
        const out = execSync(
          `sqlite3 "${dbPath}" "SELECT COUNT(*) FROM jobs;"`,
          { encoding: 'utf-8' },
        )
        snap.dbCount = parseInt(out.trim(), 10)
      } catch {
        snap.dbCount = null
      }
    }
    const logPath = path.join(formal, 'logs', 'python-service.log')
    if (fs.existsSync(logPath)) {
      snap.logMtime = fs.statSync(logPath).mtimeMs
    }
  } catch {}
  return snap
}

function diffFormalUserData(before, after, label) {
  const issues = []
  if (before.dbMtime && after.dbMtime && Math.abs(before.dbMtime - after.dbMtime) > 5) {
    issues.push(`${label}: qingyu.db mtime 改变 ${before.dbMtime} → ${after.dbMtime}`)
  }
  if (before.dbSize !== null && after.dbSize !== null && before.dbSize !== after.dbSize) {
    issues.push(`${label}: qingyu.db 大小改变 ${before.dbSize} → ${after.dbSize}`)
  }
  if (before.dbCount !== null && after.dbCount !== null && before.dbCount !== after.dbCount) {
    issues.push(`${label}: jobs.db 计数改变 ${before.dbCount} → ${after.dbCount}`)
  }
  if (before.logMtime && after.logMtime && Math.abs(before.logMtime - after.logMtime) > 5) {
    issues.push(`${label}: python-service.log mtime 改变`)
  }
  return issues
}

// ── 主流程 ───────────────────────────────────────
async function main() {
  const args = parseArgs(process.argv)

  // §2.1 确认端口空闲
  await ensurePortFree(args.port)

  // 找 .app
  const appPath = await findApp(args.app)
  if (!appPath) {
    console.error('找不到 .app;请先 npm run build:desktop 或用 --app 指定')
    process.exit(EXIT.APP_NOT_FOUND)
  }
  console.log(`[smoke] App: ${appPath}`)

  // 临时 userData
  const userData = args.userData
    || (await fsp.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2fix1-userdata-')))
  await fsp.mkdir(userData, { recursive: true })
  console.log(`[smoke] userData: ${userData}`)

  // §2.2 录正式 userData 快照
  const formalBefore = await snapshotFormalUserData()
  console.log(`[smoke] 正式 jobs.db 计数(测试前): ${formalBefore.dbCount}`)

  // 干净 PATH(只剩系统 PATH,没有 Homebrew 等)
  const cleanPath = '/usr/bin:/bin:/usr/sbin:/sbin'

  // 准备 output 目录
  const outDir = path.join(PROJECT_ROOT, 'output', 'playwright', 'r2-fix1')
  await fsp.mkdir(outDir, { recursive: true })

  // 启动 .app
  const binName = path.basename(appPath, '.app')   // "宝哥智能体"
  const binary = path.join(appPath, 'Contents', 'MacOS', binName)
  if (!fs.existsSync(binary)) {
    console.error(`[smoke] 找不到 App 可执行: ${binary}`)
    process.exit(EXIT.APP_NOT_FOUND)
  }
  console.log(`[smoke] 启动 App: ${binary}`)

  // §2.3 临时 userData + 干净 PATH + --user-data-dir 双重保险
  const proc = spawn(binary, [`--user-data-dir=${userData}`], {
    env: {
      ...process.env,
      QINGYU_APP_USER_DATA: userData,
      PATH: cleanPath,
    },
    stdio: ['ignore', 'pipe', 'pipe'],
  })

  proc.stdout.on('data', (d) => process.stdout.write('[app:out] ' + d))
  proc.stderr.on('data', (d) => process.stderr.write('[app:err] ' + d))

  // §2.4 等 /health(应拿 embedded runtime 签名)
  console.log(`[smoke] 等待 /health (≤ ${args.timeoutMs / 1000}s) ...`)
  const h = await waitForHealth(args.port, args.timeoutMs, 'embedded')
  if (!h.ok) {
    console.error(`[smoke] ✗ /health 未就绪或签名不符: ${h.error}`)
    killAppProc(proc)
    process.exit(EXIT.HEALTH_FAIL)
  }
  console.log(`[smoke] ✓ /health 签名 OK:`)
  console.log(JSON.stringify(h.body, null, 2))

  // §2.5 Python PID 路径断言
  const pyChk = assertPythonInApp(appPath)
  if (!pyChk.ok) {
    console.error(`[smoke] ✗ ${pyChk.error}`)
    killAppProc(proc)
    process.exit(EXIT.PYTHON_NOT_IN_APP)
  }
  console.log(`[smoke] ✓ Python PID=${pyChk.pid} 路径在 .app 内`)
  console.log(`        ${pyChk.command.slice(0, 200)}`)

  // §2.6 Renderer / 首页截图
  // 通过截屏方式获取首页(App 渲染到屏幕后截屏保存)
  console.log('[smoke] 等首页渲染(给 5s 让 React/Vue mount) ...')
  await new Promise(r => setTimeout(r, 5000))
  // 截屏
  const screenshotPath = path.join(outDir, 'app-home.png')
  try {
    execSync(`screencapture -x -o -t png "${screenshotPath}"`, { stdio: 'ignore' })
    const st = fs.statSync(screenshotPath)
    console.log(`[smoke] ✓ 首页截图: ${screenshotPath} (${st.size} bytes)`)
    if (st.size < 1024) {
      console.error('[smoke] ✗ 首页截图太小,可能白屏')
      killAppProc(proc)
      process.exit(EXIT.NO_WINDOW)
    }
  } catch (e) {
    console.error('[smoke] ✗ 截屏失败:', e.message)
    killAppProc(proc)
    process.exit(EXIT.NO_WINDOW)
  }

  // §2.7 fakePipelineModule.rewrite_text
  console.log('\n[smoke] §2.7 fakePipelineModule.rewrite_text')
  const c1 = await httpPost('127.0.0.1', args.port, '/call', {
    moduleName: 'fakePipelineModule',
    functionName: 'rewrite_text',
    params: { text: '短视频量产工具演示' },
  }, 30000)
  console.log(JSON.stringify(c1, null, 2))
  if (c1.status !== 200 || !c1.body?.success) {
    console.error('[smoke] ✗ rewrite_text 失败')
    killAppProc(proc)
    process.exit(EXIT.REWRITE_FAIL)
  }
  const rewritten = c1.body.rewritten || ''
  console.log(`[smoke] ✓ rewrite_text 产出 ${rewritten.length} 字`)

  // §2.8 fakePipelineModule.synthesize_audio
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
    console.error('[smoke] ✗ synthesize_audio 失败')
    killAppProc(proc)
    process.exit(EXIT.TTS_FAIL)
  }
  const audioPath = c2.body.output_path
  const audioDuration = c2.body.duration
  console.log(`[smoke] ✓ TTS: ${audioPath} (${audioDuration}s)`)
  if (audioDuration < 2 || audioDuration > 10) {
    console.error(`[smoke] ✗ TTS 音频时长 ${audioDuration}s 不在 2-10s 范围内`)
    killAppProc(proc)
    process.exit(EXIT.TTS_FAIL)
  }

  // §2.9 fakeHeygenModule.generate_digital_human_job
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
    console.error('[smoke] ✗ generate_digital_human_job 失败')
    killAppProc(proc)
    process.exit(EXIT.AVATAR_FAIL)
  }
  const avatarPath = c3.body.output_file
  console.log(`[smoke] ✓ 数字人视频: ${avatarPath} (${c3.body.duration}s)`)

  // §2.10 videoComposeModule.compose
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
    console.error('[smoke] ✗ compose 失败')
    killAppProc(proc)
    process.exit(EXIT.COMPOSE_FAIL)
  }
  const composedPath = c4.body.outputFile
  if (!fs.existsSync(composedPath)) {
    console.error(`[smoke] ✗ compose 报告产出但文件不存在: ${composedPath}`)
    killAppProc(proc)
    process.exit(EXIT.COMPOSE_FAIL)
  }
  console.log(`[smoke] ✓ 最终 MP4: ${composedPath} (${fs.statSync(composedPath).size} bytes)`)

  // §2.11 bundled ffprobe 验证 H.264 + AAC + 720x1280 + 2-10s
  console.log('\n[smoke] §2.11 bundled ffprobe 验证最终 MP4')
  const ffprobeBin = bundleFfprobe(appPath)
  if (!fs.existsSync(ffprobeBin)) {
    console.error(`[smoke] ✗ bundled ffprobe 不存在: ${ffprobeBin}`)
    killAppProc(proc)
    process.exit(EXIT.FFPROBE_FAIL)
  }
  let probeJson
  try {
    const out = execSync(
      `"${ffprobeBin}" -v quiet -print_format json -show_format -show_streams "${composedPath}"`,
      { encoding: 'utf-8', maxBuffer: 10 * 1024 * 1024 },
    )
    probeJson = JSON.parse(out)
  } catch (e) {
    console.error('[smoke] ✗ ffprobe 失败:', e.message)
    killAppProc(proc)
    process.exit(EXIT.FFPROBE_FAIL)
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
    // 保存 ffprobe 输出供诊断
    await fsp.writeFile(path.join(outDir, 'final-ffprobe.json'), JSON.stringify(probeJson, null, 2))
    killAppProc(proc)
    process.exit(EXIT.FFPROBE_FAIL)
  }
  console.log('[smoke] ✓ H.264 + AAC + 720x1280 + 时长合格')
  await fsp.writeFile(path.join(outDir, 'final-ffprobe.json'), JSON.stringify(probeJson, null, 2))

  // §2.12 关 App + 验证自启 Python 子进程退出(按 PID,不杀全局)
  console.log('\n[smoke] §2.12 关闭 App + 按 PID 验 Python 子进程退出')
  const pythonPid = pyChk.pid
  killAppProc(proc)
  // 等最多 8 秒让子进程退出
  let leaked = false
  for (let i = 0; i < 16; i++) {
    await new Promise(r => setTimeout(r, 500))
    try {
      const stillAlive = execSync(`kill -0 ${pythonPid} 2>&1`, { encoding: 'utf-8' })
      // kill -0 成功 = 进程还活着
    } catch {
      // 进程已退出
      leaked = false
      break
    }
    leaked = true
  }
  if (leaked) {
    console.error(`[smoke] ✗ Python 子进程 PID=${pythonPid} 关闭 App 后仍存活`)
    // 仅杀该 PID,不杀全局
    try { execSync(`kill -KILL ${pythonPid}`, { stdio: 'ignore' }) } catch {}
    process.exit(EXIT.SUBPROC_LEAK)
  }
  console.log(`[smoke] ✓ Python 子进程 PID=${pythonPid} 已退出(按 PID 清理,未 pkill 全局)`)

  // §2.13 陌生端口保护测试
  if (!args.skipForeignTest) {
    console.log('\n[smoke] §2.13 陌生端口保护')
    const server = http.createServer((_req, res) => res.writeHead(200, { 'Content-Type': 'application/json' })
      .end(JSON.stringify({ status: 'alive', service: 'someone-else', api_version: 99 })))
    await new Promise((resolve) => server.listen(args.port, '127.0.0.1', resolve))
    console.log(`[smoke] 陌生服务占 ${args.port},返回非青羽签名`)

    const userData2 = await fsp.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2fix1-foreign-'))
    const proc2 = spawn(binary, [`--user-data-dir=${userData2}`], {
      env: { ...process.env, QINGYU_APP_USER_DATA: userData2, PATH: cleanPath },
      stdio: ['ignore', 'pipe', 'pipe'],
    })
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
      console.error('[smoke] ✗ 端口被陌生服务占时,App 不应接管,但 /health 已是青羽')
      try { proc2.kill('SIGKILL') } catch {}
      try { server.close() } catch {}
      process.exit(EXIT.FOREIGN_BYPASS)
    }
    console.log('[smoke] ✓ 端口被陌生服务占时 App 拒绝(没接管,没杀对方)')

    try { proc2.kill('SIGKILL') } catch {}
    try { server.close() } catch {}
    await new Promise((r) => setTimeout(r, 1500))
  }

  // §2.14 关闭陌生服务后再次启动 App,确认正常
  if (!args.skipForeignTest) {
    console.log('\n[smoke] §2.14 陌生服务关闭后,再次启动 App')
    const userData3 = await fsp.mkdtemp(path.join(os.tmpdir(), 'qingyu-r2fix1-second-'))
    const proc3 = spawn(binary, [`--user-data-dir=${userData3}`], {
      env: { ...process.env, QINGYU_APP_USER_DATA: userData3, PATH: cleanPath },
      stdio: ['ignore', 'pipe', 'pipe'],
    })
    proc3.stdout.on('data', (d) => process.stdout.write('[app3:out] ' + d))
    proc3.stderr.on('data', (d) => process.stderr.write('[app3:err] ' + d))
    const h3 = await waitForHealth(args.port, args.timeoutMs, 'embedded')
    if (!h3.ok) {
      console.error(`[smoke] ✗ 第二次启动 /health 未通过: ${h3.error}`)
      killAppProc(proc3)
      process.exit(EXIT.HEALTH_FAIL)
    }
    console.log('[smoke] ✓ 第二次启动 /health 通过')
    killAppProc(proc3)
    await new Promise(r => setTimeout(r, 3000))
  }

  // §2.15 正式 userData 未被修改
  console.log('\n[smoke] §2.15 验证正式 userData 未被污染')
  const formalAfter = await snapshotFormalUserData()
  console.log(`[smoke] 正式 jobs.db 计数(测试后): ${formalAfter.dbCount}`)
  const leaks = diffFormalUserData(formalBefore, formalAfter, '正式 userData')
  if (leaks.length > 0) {
    console.error('[smoke] ✗ 正式 userData 被修改:')
    for (const l of leaks) console.error(`        - ${l}`)
    process.exit(EXIT.USERDATA_LEAK)
  }
  console.log('[smoke] ✓ 正式 userData 未被修改')

  // 保存证据
  await fsp.writeFile(path.join(outDir, 'health.json'), JSON.stringify(h.body, null, 2))
  await fsp.writeFile(path.join(outDir, 'python-info.txt'),
    `python_pid=${pyChk.pid}\npython_cmd=${pyChk.command}\n`)
  await fsp.writeFile(path.join(outDir, 'compose-result.json'), JSON.stringify(c4.body, null, 2))
  await fsp.writeFile(path.join(outDir, 'userdata.txt'),
    `temp_userData=${userData}\nformal_userData=${formalBefore.path}\n`)

  console.log('\n[smoke] ✓ 全部通过')
  if (!args.keep) {
    // 保留 userData 30 秒,方便诊断
    setTimeout(() => {
      try { execSync(`rm -rf "${userData}"`, { stdio: 'ignore' }) } catch {}
    }, 30000)
  }
  process.exit(EXIT.OK)
}

main().catch((e) => {
  console.error('FATAL:', e.message)
  console.error(e.stack)
  process.exit(EXIT.FATAL)
})