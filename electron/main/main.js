'use strict'

const { app, BrowserWindow, ipcMain, dialog, shell, Menu, clipboard } = require('electron')
const path = require('path')
const fs = require('fs')
const { spawn, exec } = require('child_process')
const net = require('net')
const http = require('http')
const Database = require('better-sqlite3')
const { computePaths, buildRuntimeEnv } = require('./runtimePaths')
const { migrateLegacyDbLayout } = require('./userDataMigration')

// ─── 临时 userData 处理 (R2-fix1 §1.6) ────────────────────
// 测试场景:QINGYU_APP_USER_DATA 环境变量或 --user-data-dir= 参数指向临时目录
// 必须在调用 app.getPath('userData') 之前生效,否则 SQLite / 日志 / 输出都会写到正式目录
function _resolveOverrideUserData() {
  // 1) QINGYU_APP_USER_DATA 环境变量(优先,因为 packaged smoke 也用它)
  const envUd = process.env.QINGYU_APP_USER_DATA
  if (envUd && envUd.trim()) {
    const abs = path.resolve(envUd)
    fs.mkdirSync(abs, { recursive: true })
    return abs
  }
  // 2) --user-data-dir=<path>(Chromium 标准 flag,Electron 自动识别;但我们仍要
  //    同步 app.setPath('userData', ...),否则 app.getPath('userData') 拿到的是 Electron 默认值)
  const cli = process.argv.find(a => typeof a === 'string' && a.startsWith('--user-data-dir='))
  if (cli) {
    const abs = path.resolve(cli.slice('--user-data-dir='.length))
    fs.mkdirSync(abs, { recursive: true })
    return abs
  }
  return null
}

// 必须在 require 后第一行调用(同步)
const _overrideUd = _resolveOverrideUserData()
if (_overrideUd) {
  app.setPath('userData', _overrideUd)
  console.log(`[Init] 测试覆盖 userData → ${_overrideUd}`)
}

// ─── 路径配置 (R2-A 契约模块) ────────────────────
const isDev = !app.isPackaged
const USER_DATA = app.getPath('userData')
const configuredPythonPort = Number.parseInt(process.env.QINGYU_PYTHON_PORT, 10)
const RUNTIME_PATHS = computePaths({
  isPackaged: app.isPackaged,
  appRoot: isDev ? path.join(__dirname, '..', '..') : process.resourcesPath,
  resourcesPath: isDev ? path.join(__dirname, '..', '..') : process.resourcesPath,
  userData: USER_DATA,
  pythonPort: Number.isInteger(configuredPythonPort) && configuredPythonPort > 0 ? configuredPythonPort : 15888,
})
// 兼容旧引用,R1/R2 切换期不要直接 rename
const APP_ROOT = RUNTIME_PATHS.appRoot
const PYTHON_MODULES_DIR = RUNTIME_PATHS.pythonModulesDir
const PYTHON_PORT = RUNTIME_PATHS.pythonPort

// ─── 全局状态 ────────────────────────────────────
let mainWindow = null
let db = null
let pythonProcess = null
let pythonReady = false
let pythonOwnProcess = false // 标记是否是我们自己 spawn 的,退出时只杀自己的
let pythonLastExit = { code: null, signal: null, stderrTail: '', when: 0 }

// ─── 数据库初始化 ─────────────────────────────────
function initDatabase() {
  const migration = migrateLegacyDbLayout(USER_DATA)
  if (migration.backedUp.length) {
    console.log(`[DB] Legacy db backup: ${migration.backedUp.join(', ')}`)
  }
  if (migration.migrated.length) {
    console.log(`[DB] Restored missing root db: ${migration.migrated.join(', ')}`)
  }
  const dbPath = path.join(USER_DATA, 'qingyu.db')
  db = new Database(dbPath)
  db.pragma('journal_mode = WAL')

  db.exec(`
    CREATE TABLE IF NOT EXISTS voice (
      id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT,
      audio_path TEXT, audio_url TEXT, duration REAL, source TEXT DEFAULT 'local',
      created_at DATETIME DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS digital_human (
      id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT,
      video_path TEXT, thumbnail_path TEXT, status TEXT DEFAULT 'ready',
      created_at DATETIME DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS material (
      id TEXT PRIMARY KEY, name TEXT, category_id TEXT, file_path TEXT,
      thumbnail_path TEXT, file_size INTEGER, file_type TEXT, tags TEXT DEFAULT '[]',
      vector_id TEXT, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS category (
      id TEXT PRIMARY KEY, name TEXT NOT NULL, type TEXT DEFAULT 'material',
      parent_id TEXT, sort_order INTEGER DEFAULT 0, created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS task (
      id TEXT PRIMARY KEY, title TEXT, mode TEXT, status TEXT DEFAULT 'pending',
      current_step TEXT, progress REAL DEFAULT 0, pipeline_data TEXT DEFAULT '{}',
      settings_data TEXT DEFAULT '{}', retry_count INTEGER DEFAULT 0, max_retries INTEGER DEFAULT 3,
      created_at DATETIME DEFAULT CURRENT_TIMESTAMP, updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS config (
      key TEXT PRIMARY KEY, value TEXT, category TEXT DEFAULT 'general'
    );
    CREATE TABLE IF NOT EXISTS account (
      id TEXT PRIMARY KEY, platform TEXT, account_name TEXT, display_name TEXT,
      cookie_data TEXT, status TEXT DEFAULT 'inactive', created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS draft (
      id TEXT PRIMARY KEY, title TEXT, template_id TEXT, content TEXT DEFAULT '{}',
      status TEXT DEFAULT 'draft', created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    );
  `)
  console.log('[DB] Database initialized:', dbPath)
}

// ─── Python 服务管理 (R2-D §6.1-§6.3) ──────────
// 路径都走 RUNTIME_PATHS;不允许从 userData/python-modules 启动。
function getPythonModulesDir() {
  return RUNTIME_PATHS.pythonModulesDir
}

function _isPortBound(port, host = '127.0.0.1', timeoutMs = 800) {
  return new Promise((resolve) => {
    const tester = net.createConnection({ port, host })
    let done = false
    const finish = (v) => { if (!done) { done = true; resolve(v) } }
    tester.setTimeout(timeoutMs)
    tester.on('connect', () => { tester.end(); finish(true) })
    tester.on('error', () => finish(false))
    tester.on('timeout', () => { tester.destroy(); finish(false) })
  })
}

/**
 * GET /health 后端口占用判断(R2-D §6.1):不仅要看端口是否 listen,还要看响应是否青羽签名。
 * 陌生进程占 15888 → 拒绝(不允许复用,不允许杀进程),返回 structured rejection。
 */
async function _probeForeignHealth() {
  return new Promise((resolve) => {
    const req = http.get({ host: '127.0.0.1', port: PYTHON_PORT, path: '/health', timeout: 2000 },
      (res) => {
        let body = ''
        res.on('data', (c) => body += c)
        res.on('end', () => {
          try {
            const parsed = JSON.parse(body)
            const isQingyu = parsed && parsed.service === 'qingyu-python-service' && parsed.api_version === 1
            resolve({ isQingyu, body: parsed })
          } catch (e) {
            resolve({ isQingyu: false, body: { raw: body } })
          }
        })
      })
    req.on('error', (e) => resolve({ isQingyu: false, body: { error: e.message } }))
    req.on('timeout', () => { req.destroy(); resolve({ isQingyu: false, body: { error: 'timeout' } }) })
  })
}

const START_TIMEOUT_MS = 30000

async function startPythonService() {
  if (pythonProcess) return true
  if (pythonReady) return true

  // Step 1: 端口是否被占
  const portBound = await _isPortBound(PYTHON_PORT)
  if (portBound) {
    // 占用 → 必须 GET /health 确认是青羽服务
    const probe = await _probeForeignHealth()
    if (probe.isQingyu) {
      pythonReady = true
      pythonOwnProcess = false
      console.log(`[Python] 端口 ${PYTHON_PORT} 已被外部青羽服务占用,复用之`)
      return true
    }
    const err = new Error(
      `端口 ${PYTHON_PORT} 被陌生进程占用,但 /health 未返回青羽签名: ${JSON.stringify(probe.body)}`
    )
    err.code = 'E_PORT_FOREIGN_SERVICE'
    console.error('[Python] 拒绝复用陌生服务:', err.message)
    throw err
  }

  return _spawnPython()
}

function _spawnPython() {
  return new Promise((resolve, reject) => {
    let cmd, args
    if (isDev) {
      cmd = RUNTIME_PATHS.devPythonExecutable
      if (!fs.existsSync(cmd)) cmd = 'python3'
      args = [RUNTIME_PATHS.pythonServerScript, '--host', '127.0.0.1', '--port', String(PYTHON_PORT)]
    } else {
      cmd = RUNTIME_PATHS.pythonRuntimeExecutable
      if (!cmd || !fs.existsSync(cmd)) {
        return reject(new Error(
          `[Python] 生产 runtime 不可用: ${cmd || 'null'}。请重新打包(build:python-runtime + build:desktop)。`,
        ))
      }
      args = ['--host', '127.0.0.1', '--port', String(PYTHON_PORT)]
    }

    const env = buildRuntimeEnv(RUNTIME_PATHS)
    console.log(`[Python] spawn ${cmd} ${args.join(' ')}`)
    console.log(`[Python] PYTHON_MODULES_DIR=${env.PYTHON_MODULES_DIR}`)

    let proc
    try {
      proc = spawn(cmd, args, { env, stdio: ['ignore', 'pipe', 'pipe'] })
    } catch (e) {
      return reject(new Error(`[Python] spawn 失败: ${e.message}`))
    }
    pythonProcess = proc
    pythonOwnProcess = true
    pythonLastExit = { code: null, signal: null, stderrTail: '', when: 0 }
    let stderrBuf = ''
    let started = false
    let healthPollTimer = null
    let startTimeoutTimer = null

    const settle = (fn, value) => {
      if (started) return
      started = true
      if (healthPollTimer) { clearInterval(healthPollTimer); healthPollTimer = null }
      if (startTimeoutTimer) { clearTimeout(startTimeoutTimer); startTimeoutTimer = null }
      fn(value)
    }

    proc.stdout.on('data', (data) => {
      // R2-fix1 §1.3: 不再解析 stdout 找 'Uvicorn running'(Uvicorn 实际写 stderr)
      process.stdout.write('[Python] ' + data)
    })
    proc.stderr.on('data', (data) => {
      const s = data.toString()
      process.stderr.write('[Python] ' + s)
      stderrBuf = (stderrBuf + s).slice(-2000)
    })
    proc.on('error', (err) => {
      console.error('[Python] Process error:', err.message)
      pythonLastExit = { code: null, signal: null, stderrTail: stderrBuf, when: Date.now() }
      if (pythonProcess === proc) { pythonProcess = null; pythonReady = false }
      settle(reject, err)
    })
    proc.on('close', (code, signal) => {
      const wasOurs = pythonProcess === proc
      if (wasOurs) { pythonProcess = null; pythonReady = false }
      pythonLastExit = { code, signal, stderrTail: stderrBuf, when: Date.now() }
      console.log(`[Python] Process closed: code=${code} signal=${signal}`)
      // 没起来就 settle reject
      settle(reject, new Error(
        `[Python] 进程退出: code=${code} signal=${signal}; stderr 末尾: ${stderrBuf.slice(-300)}`,
      ))
    })

    // R2-fix1 §1.3: spawn 后立刻开始轮询 GET /health,严格三签校验
    //   status === 'ready' && service === 'qingyu-python-service' && api_version === 1
    const healthPollIntervalMs = 500
    const probeOnce = () => {
      const req = http.get({ host: '127.0.0.1', port: PYTHON_PORT, path: '/health', timeout: 1500 },
        (res) => {
          let body = ''
          res.on('data', (c) => body += c)
          res.on('end', () => {
            if (started) return
            if (res.statusCode !== 200) return  // 等下次轮询
            try {
              const parsed = JSON.parse(body)
              if (parsed && parsed.status === 'ready'
                && parsed.service === 'qingyu-python-service'
                && parsed.api_version === 1) {
                console.log(`[Python] /health 签名 OK: ${JSON.stringify(parsed).slice(0, 120)}`)
                pythonReady = true
                settle(resolve, true)
              }
            } catch (e) { /* 等下次轮询 */ }
          })
        })
      req.on('error', () => { /* 等下次轮询 */ })
      req.on('timeout', () => { req.destroy() })
    }
    healthPollTimer = setInterval(probeOnce, healthPollIntervalMs)

    // 30 秒严格超时 - R2-D §6.3: 超时必须 reject 并清理子进程
    startTimeoutTimer = setTimeout(() => {
      if (started) return
      console.error(`[Python] 启动超过 ${START_TIMEOUT_MS / 1000}s /health 未签名,杀子进程,reject`)
      try { proc.kill('SIGKILL') } catch {}
      settle(reject, new Error(
        `[Python] 启动超时 (${START_TIMEOUT_MS / 1000}s),/health 未返回青羽签名; stderr 末尾: ${stderrBuf.slice(-300)}`,
      ))
    }, START_TIMEOUT_MS)
  })
}

function stopPythonService() {
  if (pythonProcess) {
    try { pythonProcess.kill('SIGTERM') } catch {}
    setTimeout(() => {
      if (pythonProcess) { try { pythonProcess.kill('SIGKILL') } catch {} }
    }, 3000)
    pythonProcess = null
    pythonReady = false
    pythonOwnProcess = false
  }
}

async function callPythonModule(moduleName, functionName, params = {}) {
  if (!pythonReady) await startPythonService()

  try {
    const axios = require('axios')
    const res = await axios.post(`http://127.0.0.1:${PYTHON_PORT}/call`, {
      moduleName, functionName, params
    }, {
      timeout: 600000, // 10 分钟超时
      headers: { 'Content-Type': 'application/json' }
    })
    return { success: true, data: res.data }
  } catch (err) {
    // 不只是 axios 的 message，要尝试拿 FastAPI 返回的 detail（500/422 等都会带）
    let detail = err.message
    try {
      const data = err?.response?.data
      if (data) {
        if (typeof data === 'string') detail = data
        else if (data.detail) detail = (typeof data.detail === 'string') ? data.detail : JSON.stringify(data.detail)
        else detail = JSON.stringify(data)
      }
    } catch (_) { /* ignore */ }
    return { success: false, error: detail, status: err?.response?.status }
  }
}

// ─── FFmpeg 工具 (R2-A 契约:dev=null,packaged=resourcesPath/ffmpeg/bin/*) ──
function getFfmpegPath() {
  return RUNTIME_PATHS.ffmpeg || 'ffmpeg' // dev fallback 到 PATH
}
function getFfprobePath() {
  return RUNTIME_PATHS.ffprobe || 'ffprobe' // dev fallback 到 PATH
}

function runFfmpeg(args, onProgress) {
  return new Promise((resolve, reject) => {
    const ffmpeg = spawn(getFfmpegPath(), args)
    let stderr = ''

    ffmpeg.stderr.on('data', (data) => {
      stderr += data.toString()
      // 解析进度 (frame=123 fps=... time=00:00:05...)
      if (onProgress) {
        const timeMatch = data.toString().match(/time=(\d+):(\d+):(\d+)\.(\d+)/)
        if (timeMatch) {
          const secs = parseInt(timeMatch[1]) * 3600 + parseInt(timeMatch[2]) * 60 + parseInt(timeMatch[3]) + parseInt(timeMatch[4]) / 100
          onProgress(secs)
        }
      }
    })

    ffmpeg.on('close', (code) => {
      if (code === 0) resolve()
      else reject(new Error(`FFmpeg exited ${code}: ${stderr.slice(-500)}`))
    })

    ffmpeg.on('error', reject)
  })
}

// ─── 通用 IPC 注册器 ──────────────────────────────
function registerIpc(channel, handler) {
  ipcMain.handle(channel, async (event, ...args) => {
    try { return await handler(...args) }
    catch (err) { console.error(`[IPC] ${channel}:`, err.message); throw err }
  })
}

function registerAllIpc() {
  // ─── 文件操作 ───
  registerIpc('file:select-file', async (options) => {
    const result = await dialog.showOpenDialog(mainWindow, options || { properties: ['openFile'] })
    return result.canceled ? null : result.filePaths[0]
  })
  registerIpc('file:select-files', async (options) => {
    const result = await dialog.showOpenDialog(mainWindow, options || { properties: ['openFile', 'multiSelections'] })
    return result.canceled ? [] : result.filePaths
  })
  registerIpc('file:select-folder', async () => {
    const result = await dialog.showOpenDialog(mainWindow, { properties: ['openDirectory'] })
    return result.canceled ? null : result.filePaths[0]
  })
  registerIpc('file:save-dialog', async (defaultPath) => {
    const result = await dialog.showSaveDialog(mainWindow, { defaultPath })
    return result.canceled ? null : result.filePath
  })
  registerIpc('file:read', async (filePath) => fs.readFileSync(filePath, 'utf-8'))
  registerIpc('file:read-buffer', async (filePath) => fs.readFileSync(filePath))
  registerIpc('file:write', async (filePath, content) => { fs.writeFileSync(filePath, content); return true })
  registerIpc('file:copy', async (src, dest) => { fs.copyFileSync(src, dest); return true })
  registerIpc('file:delete', async (filePath) => { fs.unlinkSync(filePath); return true })
  registerIpc('file:get-info', async (filePath) => {
    const stat = fs.statSync(filePath)
    return { size: stat.size, created: stat.birthtime, modified: stat.mtime, isFile: stat.isFile(), isDirectory: stat.isDirectory() }
  })
  registerIpc('file:read-dir', async (dirPath) => fs.readdirSync(dirPath, { withFileTypes: true }).map(d => ({ name: d.name, isDirectory: d.isDirectory() })))
  registerIpc('file:mkdir', async (dirPath) => { fs.mkdirSync(dirPath, { recursive: true }); return true })
  registerIpc('file:get-app-root', () => APP_ROOT)
  registerIpc('file:get-data-dir', () => USER_DATA)
  registerIpc('file:get-temp-dir', () => path.join(USER_DATA, 'temp'))
  registerIpc('file:open-external', async (url) => shell.openExternal(url))
  registerIpc('file:open-path', async (p) => shell.openPath(p))
  registerIpc('shell:open-external', async (url) => shell.openExternal(url))
  registerIpc('shell:show-item-in-folder', async (p) => shell.showItemInFolder(p))

  registerIpc('resources:list', async (type) => {
    const allowed = new Set([
      'voices',
      'avatars',
      'backgrounds',
      'subtitle-styles',
      'scripts-templates',
      'bgm',
      'templates',
      'cover-templates'
    ])
    if (!allowed.has(type)) throw new Error(`Unsupported resource type: ${type}`)
    // R2-A:resourcesDir 由契约模块给出,dev = appRoot/resources,packaged = resourcesPath/resources
    const dir = path.join(RUNTIME_PATHS.resourcesDir, type)
    const manifestPath = path.join(dir, 'manifest.json')
    if (!fs.existsSync(manifestPath)) return { type, dir, items: [] }
    const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf-8'))
    const keyMap = {
      voices: 'voices',
      avatars: 'avatars',
      backgrounds: 'backgrounds',
      'subtitle-styles': 'styles',
      'scripts-templates': 'templates',
      bgm: 'bgm',
      templates: 'templates',
      'cover-templates': 'templates'
    }
    const key = keyMap[type]
    const items = (manifest[key] || []).map(item => {
      const file = item.file || item.preview_file || item.sample_file || ''
      const file_path = file ? path.join(dir, file) : ''
      const exists = file_path ? fs.existsSync(file_path) : false
      // R3a:availability = local|remote|unavailable;selectable = true(可选用)
      const availability = exists ? 'local'
        : (item.provider && String(item.provider).trim() !== '') ? 'remote'
        : 'unavailable'
      const selectable = (availability === 'local') || (availability === 'remote')
      return {
        ...item,
        file_path,
        exists,
        availability,
        selectable,
      }
    })
    return { type, dir, items, manifest }
  })

  registerIpc('queue:list', async (data) => {
    const r = await callPythonModule('apiQueueModule', 'list_jobs', { user_id: data.userId, limit: data.limit || 50 })
    return r
  })
  registerIpc('queue:status', async (data) => {
    const r = await callPythonModule('apiQueueModule', 'get_job', { task_id: data.taskId })
    return r
  })
  registerIpc('queue:submit', async (data) => {
    const r = await callPythonModule('apiQueueModule', 'submit_job', {
      feature: data.feature,
      params: data.params,
      primary_engine: data.primaryEngine,
      cost_points: data.costPoints,
    })
    return r
  })

  // ─── 数据库 ───
  registerIpc('db:init', async (model) => { return true })
  registerIpc('db:create', async ({ model, data }) => {
    const stmt = db.prepare(`INSERT INTO ${model} (${Object.keys(data).join(',')}) VALUES (${Object.keys(data).map(() => '?').join(',')})`)
    stmt.run(...Object.values(data))
    return data
  })
  registerIpc('db:find', async ({ model, id }) => db.prepare(`SELECT * FROM ${model} WHERE id = ?`).get(id))
  registerIpc('db:findByName', async ({ model, name }) => db.prepare(`SELECT * FROM ${model} WHERE name = ?`).get(name))
  registerIpc('db:list', async ({ model, options }) => {
    const { limit = 100, offset = 0, orderBy = 'created_at', order = 'DESC' } = options || {}
    return db.prepare(`SELECT * FROM ${model} ORDER BY ${orderBy} ${order} LIMIT ? OFFSET ?`).all(limit, offset)
  })
  registerIpc('db:update', async ({ model, id, data }) => {
    const sets = Object.keys(data).map(k => `${k} = ?`).join(', ')
    db.prepare(`UPDATE ${model} SET ${sets}, updated_at = CURRENT_TIMESTAMP WHERE id = ?`).run(...Object.values(data), id)
    return db.prepare(`SELECT * FROM ${model} WHERE id = ?`).get(id)
  })
  registerIpc('db:delete', async ({ model, id, hardDelete }) => {
    if (hardDelete) db.prepare(`DELETE FROM ${model} WHERE id = ?`).run(id)
    else db.prepare(`UPDATE ${model} SET status = 'deleted', updated_at = CURRENT_TIMESTAMP WHERE id = ?`).run(id)
    return true
  })
  registerIpc('db:search', async ({ model, searchText, searchFields, options }) => {
    if (!searchText) return db.prepare(`SELECT * FROM ${model} LIMIT 100`).all()
    const clauses = searchFields.map(f => `${f} LIKE ?`).join(' OR ')
    return db.prepare(`SELECT * FROM ${model} WHERE ${clauses} LIMIT ?`).all(...searchFields.map(() => `%${searchText}%`), options?.limit || 100)
  })
  registerIpc('db:stats', async ({ model }) => db.prepare(`SELECT COUNT(*) as total FROM ${model}`).get())
  registerIpc('db:reorder', async ({ model, orders }) => {
    const stmt = db.prepare(`UPDATE ${model} SET sort_order = ? WHERE id = ?`)
    const tx = db.transaction(() => orders.forEach((id, i) => stmt.run(i, id)))
    tx()
    return true
  })

  // ─── Python/AI ───
  registerIpc('python:call-function', async ({ moduleName, functionName, params }) => callPythonModule(moduleName, functionName, params))
  registerIpc('python:call-function-with-progress', async (opts, event) => {
    // 带进度的长时间调用
    const result = await callPythonModule(opts.moduleName, opts.functionName, opts.params)
    if (mainWindow) mainWindow.webContents.send('python:progress', { moduleName: opts.moduleName, result })
    return result
  })
  registerIpc('python:get-status', () => ({ running: !!pythonProcess, ready: pythonReady }))
  registerIpc('python:check-module-exists', async (moduleName) => {
    const modulePath = path.join(getPythonModulesDir(), `${moduleName}.py`)
    return fs.existsSync(modulePath)
  })
  registerIpc('python:control-api', async ({ moduleName, action }) => {
    if (action === 'restart') { stopPythonService(); await startPythonService() }
    return true
  })

  // ─── 视频处理 ───
  registerIpc('video:get-info', async (filePath) => {
    return new Promise((resolve, reject) => {
      exec(`"${getFfprobePath()}" -v quiet -print_format json -show_format -show_streams "${filePath}"`,
        (err, stdout) => err ? reject(err) : resolve(JSON.parse(stdout))
      )
    })
  })
  registerIpc('video:get-cover', async (filePath, outputPath, time = '00:00:01') => {
    await runFfmpeg(['-ss', time, '-i', filePath, '-vframes', '1', '-q:v', '2', outputPath || path.join(USER_DATA, 'temp', 'cover.jpg')])
    return outputPath
  })
  registerIpc('video:extract-audio', async (filePath) => {
    const outPath = path.join(USER_DATA, 'temp', `audio_${Date.now()}.wav`)
    await runFfmpeg(['-i', filePath, '-vn', '-acodec', 'pcm_s16le', '-ar', '16000', '-ac', '1', outPath])
    return outPath
  })
  registerIpc('audio:trim', async ({ inputPath, outputPath, start, duration }) => {
    await runFfmpeg(['-ss', String(start), '-i', inputPath, '-t', String(duration), '-c', 'copy', outputPath])
    return outputPath
  })
  registerIpc('audio:convert', async ({ inputPath, outputPath }) => {
    await runFfmpeg(['-i', inputPath, '-c:a', 'libmp3lame', '-b:a', '192k', outputPath || inputPath.replace(/\.[^.]+$/, '.mp3')])
    return outputPath
  })

  // ─── 封面生成 ───
  registerIpc('cover:generate', async ({ videoPath, outputPath, time }) => {
    const out = outputPath || path.join(USER_DATA, 'temp', `cover_${Date.now()}.jpg`)
    await runFfmpeg(['-ss', time || '00:00:01', '-i', videoPath, '-vframes', '1', '-q:v', '2', out])
    return out
  })

  // ─── 视频解析 ───
  registerIpc('video-parser:parse', async (url) => {
    // 优先用 Electron net 调 copypilot（绕过CORS）
    try {
      const { net } = require('electron')
      const result = await new Promise((resolve, reject) => {
        const req = net.request({
          method: 'POST', url: 'https://copypilot.cc/api/extract',
          headers: { 'Content-Type': 'application/json' }
        })
        let data = ''
        req.on('response', res => { res.on('data', c => data += c); res.on('end', () => resolve(data)) })
        req.on('error', reject)
        req.write(JSON.stringify({ url, type: 'link' }))
        req.end()
      })
      const d = JSON.parse(result)
      const text = d?.data?.text || d?.text || d?.data?.title || d?.title || ''
      const videoUrl = d?.data?.video_url || d?.video_url || ''
      if (text || videoUrl) {
        return { success: true, data: { video_url: videoUrl, description: text, platform: 'douyin', title: text.slice(0,50) } }
      }
    } catch(e) { console.log('[Parser] copypilot net err:', e.message) }
    // 回退 Python
    return callPythonModule('videoParserModule', 'parse', { share_url: url })
  })
  registerIpc('video-parser:parse-and-extract', async (url) => callPythonModule('videoParserModule', 'parseAndExtract', {"share_url": url}))
  registerIpc('video-parser:validate-url', async (url) => callPythonModule('videoParserModule', 'validateUrl', {"url": url}))

  // ─── 视频合成 ───
  registerIpc('video-composition:compose', async (config) => callPythonModule('videoComposeModule', 'compose', config))
  registerIpc('video-composition:get-bgm-resources', () => {
    const bgmDir = path.join(APP_ROOT, 'resources', 'bgm')
    if (!fs.existsSync(bgmDir)) return []
    const result = {}
    fs.readdirSync(bgmDir, { withFileTypes: true }).filter(d => d.isDirectory()).forEach(cat => {
      result[cat.name] = fs.readdirSync(path.join(bgmDir, cat.name)).filter(f => f.endsWith('.mp3')).map(f => ({
        name: f.replace('.mp3', ''), path: path.join(bgmDir, cat.name, f)
      }))
    })
    return result
  })
  registerIpc('font:get-available', () => {
    const fontsDir = path.join(APP_ROOT, 'resources', 'fonts')
    if (!fs.existsSync(fontsDir)) return []
    return fs.readdirSync(fontsDir).filter(f => f.match(/\.(ttf|otf)$/i)).map(f => ({ name: f.replace(/\.[^.]+$/, ''), path: path.join(fontsDir, f) }))
  })

  // ─── LLM ───
  registerIpc('llm:send-message', async (message, options) => {
    const result = await callPythonModule('llmModule', 'sendMessage', { prompt: message })
    return result.success ? result.data : `[LLM] ${result.error || '未知错误'}`
  })
  registerIpc('llm:send-stream-message', async (message, options) => {
    // 流式调用（当前后端为同步回退，完整响应后分批发送）
    const result = await callPythonModule('llmModule', 'sendMessage', { prompt: message })
    if (result.success && mainWindow) {
      const text = result.data || ''
      // 模拟流式：每 10 个字符发一次 chunk
      const chunkSize = 10
      for (let i = 0; i < text.length; i += chunkSize) {
        mainWindow.webContents.send('llm:stream-chunk', text.slice(i, i + chunkSize))
      }
      mainWindow.webContents.send('llm:stream-complete', '')
    }
    return true
  })
  // ─── 用户/会员 ─────────────────────────────────────
  registerIpc('user:register', async ({ email, password, username }) => {
    const r = await callPythonModule('userModule', 'register', { email, password, username })
    // 注册成功，送新用户积分奖励
    if (r.success && r.data?.success) {
      try {
        const bonus = await callPythonModule('pointsModule', 'add_bonus_points', {
          user_id: r.data.user.id, points: 100, reason: '新用户注册奖励'
        })
        logger.info('[user] New user bonus sent:', bonus)
      } catch (e) {
        logger.error('[user] Bonus failed:', e.message)
      }
    }
    if (r.success && r.data.success) {
      // 保存 token 到 config
      db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)').run('auth_token', r.data.token, 'user')
      db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)').run('user_id', r.data.user.id, 'user')
    }
    return r
  })
  registerIpc('user:login', async ({ email, password }) => {
    const r = await callPythonModule('userModule', 'login', { email, password })
    // 确保积分账户存在
    if (r.success && r.data?.success) {
      try {
        await callPythonModule('pointsModule', 'get_balance', { user_id: r.data.user.id })
      } catch (e) { logger.error('[login] Points init failed:', e.message) }
    }
    if (r.success && r.data.success) {
      db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)').run('auth_token', r.data.token, 'user')
      db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)').run('user_id', r.data.user.id, 'user')
    }
    return r
  })
  registerIpc('user:logout', async () => {
    db.prepare('DELETE FROM config WHERE key IN (?, ?)').run('auth_token', 'user_id')
    return { success: true }
  })
  registerIpc('user:get-profile', async () => {
    const token = db.prepare("SELECT value FROM config WHERE key='auth_token'").get()?.value
    if (!token) return { success: false, error: '未登录' }
    return callPythonModule('userModule', 'get_profile', { token })
  })
  registerIpc('user:update-profile', async ({ username }) => {
    const token = db.prepare("SELECT value FROM config WHERE key='auth_token'").get()?.value
    if (!token) return { success: false, error: '未登录' }
    return callPythonModule('userModule', 'update_profile', { token, username })
  })
  registerIpc('user:update-password', async ({ currentPassword, newPassword }) => {
    const token = db.prepare("SELECT value FROM config WHERE key='auth_token'").get()?.value
    if (!token) return { success: false, error: '未登录' }
    return callPythonModule('userModule', 'update_password', { token, currentPassword, newPassword })
  })
  registerIpc('user:activate', async ({ code }) => {
    const token = db.prepare("SELECT value FROM config WHERE key='auth_token'").get()?.value
    return callPythonModule('userModule', 'activate', { code, token: token || '' })
  })
  registerIpc('user:send-reset-code', async ({ email }) => {
    return callPythonModule('userModule', 'send_reset_code', { email })
  })
  registerIpc('user:reset-password', async ({ email, code, newPassword }) => {
    return callPythonModule('userModule', 'reset_password', { email, code, newPassword })
  })
  registerIpc('user:verify-vip', async () => {
    const token = db.prepare("SELECT value FROM config WHERE key='auth_token'").get()?.value
    if (!token) return { is_vip: false, reason: 'not_logged_in' }
    return callPythonModule('userModule', 'verify_vip', { token })
  })
  registerIpc('user:get-token', async () => {
    const token = db.prepare("SELECT value FROM config WHERE key='auth_token'").get()?.value
    return token || null
  })

  // ─── 积分系统 ───────────────────────────────────────
  registerIpc('points:get-balance', async () => {
    return callPythonModule('pointsModule', 'get_balance', {})
  })
  registerIpc('points:deduct', async ({ feature, description, points }) => {
    return callPythonModule('pointsModule', 'deduct_points', {
      feature: feature || '', description: description || '', points: points || null
    })
  })
  registerIpc('points:recharge', async ({ orderId, packageId, actualPrice }) => {
    return callPythonModule('pointsModule', 'recharge', {
      order_id: orderId, package_id: packageId, actual_price: actualPrice
    })
  })
  registerIpc('points:refund', async ({ orderId }) => {
    return callPythonModule('pointsModule', 'refund_points', { order_id: orderId })
  })
  registerIpc('points:get-history', async ({ limit, offset }) => {
    return callPythonModule('pointsModule', 'get_history', {
      limit: limit || 50, offset: offset || 0
    })
  })
  registerIpc('points:get-packages', async () => {
    return callPythonModule('pointsModule', 'get_packages', {})
  })
  registerIpc('points:get-cost-config', async () => {
    return callPythonModule('pointsModule', 'get_cost_config', {})
  })
  registerIpc('points:check-enough', async ({ feature }) => {
    return callPythonModule('pointsModule', 'check_enough', { feature })
  })

  // ─── LLM ───────────────────────────────────────────
  registerIpc('llm:update-config', async (cfg) => {
    const stmt = db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)')
    stmt.run('llm_base_url', cfg.baseUrl, 'llm')
    stmt.run('llm_api_key', cfg.apiKey, 'llm')
    stmt.run('llm_model', cfg.model, 'llm')
    return true
  })
  registerIpc('llm:test-connection-with-config', async (cfg) => {
    // 优先测试火山引擎
    const huoshanKey = db.prepare("SELECT value FROM config WHERE key='huoshan_api_key'").get()?.value
    if (huoshanKey) return { success: true }
    // OpenAI 兼容
    try {
      const axios = require('axios')
      await axios.post(`${cfg.baseUrl}/chat/completions`, {
        model: cfg.model, messages: [{ role: 'user', content: 'hi' }], max_tokens: 5
      }, { headers: { 'Authorization': `Bearer ${cfg.apiKey}`, 'Content-Type': 'application/json' } })
      return { success: true }
    } catch (err) { return { success: false, error: err.message } }
  })

  // ─── 配置 ───
  registerIpc('config:get', async (key) => {
    const row = db.prepare('SELECT value FROM config WHERE key = ?').get(key)
    return row ? row.value : null
  })
  registerIpc('config:set', async (key, value, category = 'general') => {
    db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)').run(key, String(value), category)
    return true
  })
  registerIpc('config:get-all', () => {
    const rows = db.prepare('SELECT * FROM config').all()
    return rows.reduce((acc, r) => { acc[r.key] = r.value; return acc }, {})
  })
  registerIpc('config:delete', async (key) => { db.prepare('DELETE FROM config WHERE key = ?').run(key); return true })
  registerIpc('config:get-category', async (cat) => db.prepare('SELECT * FROM config WHERE category = ?').all(cat))
  registerIpc('config:update-category', async (cat, pairs) => {
    const stmt = db.prepare('INSERT OR REPLACE INTO config (key, value, category) VALUES (?, ?, ?)')
    const tx = db.transaction(() => Object.entries(pairs).forEach(([k, v]) => stmt.run(k, String(v), cat)))
    tx()
    return true
  })

  // ─── 窗口控制 ───
  registerIpc('window-minimize', () => mainWindow?.minimize())
  registerIpc('window-maximize', () => mainWindow?.isMaximized() ? mainWindow.unmaximize() : mainWindow?.maximize())
  registerIpc('window-close', () => mainWindow?.close())
  registerIpc('window-start-drag', (event) => {
    // drag is handled by CSS -webkit-app-region: drag
  })

  // ─── 路径 ───
  registerIpc('path:join', async (...parts) => path.join(...parts))
  registerIpc('path:get-user-data-path', () => USER_DATA)
  registerIpc('path:get-documents-path', () => app.getPath('documents'))

  // ─── 加密 ───
  registerIpc('crypto:sha256', async (text) => require('crypto').createHash('sha256').update(text).digest('hex'))
}

// ─── 视频合成核心 ─────────────────────────────────
function getLLMConfig() {
  return {
    baseUrl: db.prepare("SELECT value FROM config WHERE key = 'llm_base_url'").get()?.value || 'https://api.openai.com/v1',
    apiKey: db.prepare("SELECT value FROM config WHERE key = 'llm_api_key'").get()?.value || '',
    model: db.prepare("SELECT value FROM config WHERE key = 'llm_model'").get()?.value || 'gpt-4o-mini'
  }
}

async function composeVideo(config) {
  const { template, subtitles = [], audioFile, videoFile, bgmFile, titleH1, titleH2, outputFile } = config
  const fontsDir = path.join(APP_ROOT, 'resources', 'fonts')

  // 获取模板设置
  const tpl = template?.project_settings || { width: 1080, height: 1920, fps: 30 }
  const subtitleCfg = template?.subtitle_config || { position: [540, 1500], fontSize: 65, color: '#FFFFFF', fontFamily: '思源宋体' }

  // 构建 drawtext 字幕过滤器
  const drawtextFilters = subtitles.map((sub, i) => {
    const text = sub.text.replace(/'/g, "'\\\\''").replace(/:/g, '\\:')
    const fontFile = path.join(fontsDir, `${subtitleCfg.fontFamily || '思源宋体'}.ttf`)
    const [x, y] = subtitleCfg.position || [540, 1500]
    return `drawtext=fontfile='${fontFile}':text='${text}':fontsize=${subtitleCfg.fontSize}:fontcolor=${subtitleCfg.color}:x=${x}-tw/2:y=${y}:enable='between(t,${sub.start},${sub.end})':shadowcolor=black:shadowx=2:shadowy=2`
  }).join(',')

  // 构建 filter_complex
  let filterParts = [`[0:v]format=yuv420p,fps=${tpl.fps}[base]`]
  let inputs = ['-i', videoFile]
  let inputCount = 1
  let lastVideo = '[base]'

  // 字幕
  if (drawtextFilters) {
    filterParts.push(`${lastVideo}${drawtextFilters}[v_sub]`)
    lastVideo = '[v_sub]'
  }

  // 标题 H1
  if (titleH1) {
    const safeH1 = titleH1.replace(/'/g, "'\\\\''").replace(/:/g, '\\:')
    const h1Style = template?.global_elements?.h1?.style || {}
    const fontFile = path.join(fontsDir, `${h1Style.fontFamily || '思源宋体'}.ttf`)
    filterParts.push(`${lastVideo}drawtext=fontfile='${fontFile}':text='${safeH1}':fontsize=${h1Style.fontSize || 100}:fontcolor=${h1Style.color || '#FFFFFF'}:x=${(h1Style.position?.[0] || 540)}-tw/2:y=${h1Style.position?.[1] || 120}[v_h1]`)
    lastVideo = '[v_h1]'
  }

  // 标题 H2
  if (titleH2) {
    const safeH2 = titleH2.replace(/'/g, "'\\\\''").replace(/:/g, '\\:')
    const h2Style = template?.global_elements?.h2?.style || {}
    const fontFile = path.join(fontsDir, `${h2Style.fontFamily || '思源宋体'}.ttf`)
    filterParts.push(`${lastVideo}drawtext=fontfile='${fontFile}':text='${safeH2}':fontsize=${h2Style.fontSize || 90}:fontcolor=${h2Style.color || '#FFFFFF'}:x=${(h2Style.position?.[0] || 540)}-tw/2:y=${h2Style.position?.[1] || 260}[v_h2]`)
    lastVideo = '[v_h2]'
  }

  filterParts.push(`${lastVideo}format=yuv420p[out_v]`)
  lastVideo = '[out_v]'

  // 音频
  inputs.push('-i', audioFile)
  const audioIdx = inputCount++
  let audioChain = `[${audioIdx}:a]`

  if (bgmFile) {
    inputs.push('-i', bgmFile)
    const bgmIdx = inputCount++
    audioChain += `[${bgmIdx}:a]aloop=loop=-1:size=2e+09,volume=0.4[bgm];[bgm]`
    audioChain += `[${audioIdx}:a]amix=inputs=2:duration=first[out_a]`
  } else {
    audioChain += `volume=1.0[out_a]`
  }

  filterParts.push(audioChain)

  const args = [
    ...inputs,
    '-filter_complex', filterParts.join(';'),
    '-map', lastVideo,
    '-map', '[out_a]',
    '-c:v', 'libx264', '-preset', 'medium', '-crf', '23',
    '-c:a', 'aac', '-b:a', '192k',
    '-shortest',
    outputFile || path.join(USER_DATA, 'output', `composed_${Date.now()}.mp4`),
    '-y'
  ]

  const outDir = path.dirname(args[args.length - 2])
  if (!fs.existsSync(outDir)) fs.mkdirSync(outDir, { recursive: true })

  await runFfmpeg(args, (progress) => {
    if (mainWindow) mainWindow.webContents.send('video-composition:progress', { progress, outputFile: args[args.length - 2] })
  })

  return { outputFile: args[args.length - 2] }
}

// ─── Smoke 证据钩子 (R2-fix2 §4 + R2-fix2a) ──────────────────────────
// 仅在 process.env.QINGYU_SMOKE_EVIDENCE_DIR 存在时启用,不影响正式运行。
// did-finish-load 后用真实 BrowserWindow.webContents.capturePage() 写 PNG + marker + JSON;
// did-fail-load / render-process-gone 写失败证据;
// console-message error 级 append 到 console.ndjson,白名单阻断由 smoke 端 checkConsoleErrors 做。
// R2-fix2a:
//   - 读 QINGYU_SMOKE_RUN_ID,写 marker/PNG/JSON 时含 run_id
//   - 启用时立即 writeFileSync 创建 0 字节 console.ndjson(钩子检测点)
//   - 监听 console-message,error 级 append 到 console.ndjson
function _installSmokeEvidenceHook(win) {
  const dir = process.env.QINGYU_SMOKE_EVIDENCE_DIR
  const runId = process.env.QINGYU_SMOKE_RUN_ID || null
  if (!dir || !win) return  // 正式运行直接 return,不挂监听
  try { fs.mkdirSync(dir, { recursive: true }) } catch {}

  const markerPath = path.join(dir, 'app-loaded.marker')
  const pngPath = path.join(dir, 'app-home.png')
  const metaPath = path.join(dir, 'renderer.json')
  const consoleNdjsonPath = path.join(dir, 'console.ndjson')

  // R2-fix2a U10:立即创建 0 字节 console.ndjson,smoke 检测文件存在即视为钩子生效
  try {
    fs.writeFileSync(consoleNdjsonPath, '')
  } catch (e) {
    console.error(`[Init] smoke 创建空 console.ndjson 失败: ${e.message}`)
  }

  // R2-fix2a:console-message 监听(error 级 append 到 ndjson)
  let consoleErrorCount = 0
  win.webContents.on('console-message', (_e, level, message, line, source) => {
    // level: 0=verbose 1=info 2=warning 3=error
    if (level !== 3) return  // 只录 error
    consoleErrorCount++
    const entry = {
      run_id: runId, level, message, line, source,
      when: new Date().toISOString(),
    }
    try { fs.appendFileSync(consoleNdjsonPath, JSON.stringify(entry) + '\n') } catch {}
  })

  const writeFailure = (reason) => {
    const payload = {
      status: 'failed', reason, when: new Date().toISOString(),
      run_id: runId,
      url: win.webContents.getURL(), title: win.getTitle(),
      width: win.getBounds().width, height: win.getBounds().height,
      console_error_count: consoleErrorCount,
    }
    try { fs.writeFileSync(metaPath, JSON.stringify(payload, null, 2)) } catch {}
    try { fs.writeFileSync(markerPath, JSON.stringify({ status: 'failed', reason, run_id: runId }, null, 2)) } catch {}
  }

  win.webContents.on('did-fail-load', (_e, code, desc, url) => {
    writeFailure(`did-fail-load code=${code} desc=${desc} url=${url}`)
  })
  win.webContents.on('render-process-gone', (_e, details) => {
    writeFailure(`render-process-gone reason=${details.reason} exit=${details.exitCode}`)
  })

  // 等登录校验完成后的真实界面，避免只截到 App 启动占位层。
  // App.vue 在登录页和已认证主界面就绪后写入 data-qingyu-auth-state。
  async function _waitForRendererReady(maxMs = 15000) {
    const start = Date.now()
    let lastReport = 0
    while (Date.now() - start < maxMs) {
      try {
        const state = await win.webContents.executeJavaScript(
          'document.documentElement.dataset.qingyuAuthState || ""', true)
        if (state === 'login' || state === 'authenticated') return state
        if (Date.now() - lastReport > 1000) {
          console.log(`[Init] smoke 等登录界面就绪,state=${state || 'pending'}`)
          lastReport = Date.now()
        }
      } catch (e) {
        if (Date.now() - lastReport > 1000) {
          console.log(`[Init] smoke executeJavaScript 失败: ${e.message}`)
          lastReport = Date.now()
        }
      }
      await new Promise(r => setTimeout(r, 200))
    }
    return ''
  }

  win.webContents.on('did-finish-load', async () => {
    try {
      const authState = await _waitForRendererReady()
      if (!authState) {
        writeFailure('Renderer 未在 15s 内完成登录状态校验')
        return
      }
      const img = await win.webContents.capturePage()
      const buf = img.toPNG()
      fs.writeFileSync(pngPath, buf)
      const meta = {
        status: 'ok', did_finish_load: true,
        run_id: runId,
        auth_state: authState,
        url: win.webContents.getURL(), title: win.getTitle(),
        width: win.getBounds().width, height: win.getBounds().height,
        png_bytes: buf.length, when: new Date().toISOString(),
        console_error_count: consoleErrorCount,
      }
      fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2))
      fs.writeFileSync(markerPath, JSON.stringify({ status: 'ok', run_id: runId }, null, 2))
      console.log(`[Init] smoke 证据写入 ${dir} (run_id=${runId}, auth_state=${authState}, png=${buf.length}B)`)
    } catch (e) {
      writeFailure(`capturePage 失败: ${e.message}`)
    }
  })
}

// ─── 窗口创建 ─────────────────────────────────────
function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1400, height: 900, minWidth: 1200, minHeight: 750,
    titleBarStyle: 'hiddenInset',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      webSecurity: false,
      // 允许跨域请求
      session: (() => {
        const ses = require('electron').session.defaultSession
        ses.webRequest.onHeadersReceived((details, callback) => {
          callback({
            responseHeaders: {
              ...details.responseHeaders,
              'Access-Control-Allow-Origin': ['*'],
              'Access-Control-Allow-Methods': ['*'],
              'Access-Control-Allow-Headers': ['*']
            }
          })
        })
        return ses
      })()
    }
  })

  if (isDev) {
    mainWindow.loadURL('http://localhost:5173')
    mainWindow.webContents.openDevTools()
  } else {
    mainWindow.loadFile(path.join(__dirname, '..', 'renderer', 'dist', 'index.html'))
  }

  // 右键菜单：支持复制粘贴
  mainWindow.webContents.on('context-menu', (e, params) => {
    const template = []
    if (params.isEditable) {
      template.push(
        { label: '撤销', role: 'undo' },
        { label: '重做', role: 'redo' },
        { type: 'separator' },
        { label: '剪切', role: 'cut' },
        { label: '复制', role: 'copy' },
        { label: '粘贴', role: 'paste' },
        { label: '全选', role: 'selectAll' }
      )
    } else if (params.selectionText) {
      template.push({ label: '复制', role: 'copy' })
    }
    if (template.length) Menu.buildFromTemplate(template).popup()
  })

  mainWindow.on('closed', () => { mainWindow = null })
  // R2-fix2 §4:smoke 环境证据钩子(env 不存在时内部直接 return,不影响正式运行)
  _installSmokeEvidenceHook(mainWindow)
}

// ─── 应用生命周期 (R2-D:不再自动启 transcriber_web.py) ────────
app.whenReady().then(async () => {
  initDatabase()
  registerAllIpc()
  // 不再静默启动 window;先尝试拉起 Python,失败时显示错误对话框
  try {
    await startPythonService()
    createWindow()
  } catch (e) {
    console.error('[Python] 启动失败:', e.message)
    pythonLastExit = pythonLastExit || {}
    const detail = pythonLastExit.stderrTail || e.message || '未知错误'
    // 没有 pythonReady,UI 不能开
    dialog.showErrorBox(
      '后端启动失败',
      `Python 子进程未就绪,应用无法启动。\n\n` +
      `可能原因:\n` +
      `  1. 端口 ${PYTHON_PORT} 被陌生服务占用(/health 签名不匹配)\n` +
      `  2. PyInstaller runtime 缺失或损坏\n` +
      `  3. ffmpeg/ffprobe 不在资源目录\n\n` +
      `详情: ${detail}`,
    )
    app.quit()
    return
  }

  app.on('activate', () => { if (!mainWindow) createWindow() })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('before-quit', () => {
  // R2-D §6.3:退出时终止自己启动的子进程(不杀非自启的)
  if (pythonOwnProcess && pythonProcess) {
    try { pythonProcess.kill('SIGTERM') } catch {}
  }
  try { stopPythonService() } catch {}
  if (db) db.close()
})
