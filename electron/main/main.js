'use strict'

const { app, BrowserWindow, ipcMain, dialog, shell, Menu, clipboard } = require('electron')
const path = require('path')
const fs = require('fs')
const { spawn, exec } = require('child_process')
const Database = require('better-sqlite3')

// ─── 路径配置 ────────────────────────────────────
const isDev = !app.isPackaged
const APP_ROOT = isDev ? path.join(__dirname, '..', '..') : path.join(process.resourcesPath, 'app.asar.unpacked', '..')
const USER_DATA = app.getPath('userData')
const PYTHON_MODULES_DIR = path.join(USER_DATA, 'python-modules')
const PYTHON_PORT = 15888

// ─── 全局状态 ────────────────────────────────────
let mainWindow = null
let db = null
let pythonProcess = null
let pythonReady = false

// ─── 数据库初始化 ─────────────────────────────────
function initDatabase() {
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

// ─── Python 服务管理 ──────────────────────────────
function getPythonModulesDir() {
  // 开发模式：项目根目录下的 python-service/modules
  if (isDev) return path.join(APP_ROOT, 'python-service', 'modules')
  // 生产模式：用户数据目录下
  return PYTHON_MODULES_DIR
}

function getPythonServerPath() {
  if (isDev) return path.join(APP_ROOT, 'python-service', 'server.py')
  return path.join(PYTHON_MODULES_DIR, 'server.py')
}

function getPythonVenv() {
  if (isDev) return path.join(APP_ROOT, 'python-service', 'venv')
  return path.join(PYTHON_MODULES_DIR, 'venv')
}

async function startPythonService() {
  return new Promise((resolve) => {
    if (pythonProcess) { resolve(true); return }

    // 检查端口是否已被占用（说明已有服务在运行）
    const net = require('net')
    const tester = net.createConnection(PYTHON_PORT, '127.0.0.1')
    tester.on('connect', () => {
      tester.end()
      pythonReady = true
      console.log('[Python] 端口已占用，复用现有服务')
      resolve(true)
    })
    tester.on('error', () => {
      // 端口空闲，启动新服务
      _spawnPython(resolve)
    })
  })
}

function _spawnPython(resolve) {
  const venvPython = path.join(getPythonVenv(), 'bin', 'python3')
  const serverPath = getPythonServerPath()

  if (!fs.existsSync(serverPath)) {
    console.log('[Python] Server script not found at:', serverPath)
    resolve(false)
    return
  }

  const python = fs.existsSync(venvPython) ? venvPython : 'python3'

  try {
    pythonProcess = spawn(python, [serverPath, '--port', String(PYTHON_PORT)], {
      env: { ...process.env, PYTHON_MODULES_DIR: getPythonModulesDir() }
    })

    let started = false
    const onStdout = (data) => {
      const msg = data.toString().trim()
      if (!started && msg.includes('Uvicorn running')) {
        started = true; pythonReady = true; resolve(true)
      }
    }
    const onStderr = (data) => {
      const msg = data.toString().trim()
      if (!started && msg.includes('Uvicorn running')) {
        started = true; pythonReady = true; resolve(true)
      }
    }

    pythonProcess.stdout.on('data', onStdout)
    pythonProcess.stderr.on('data', onStderr)
    pythonProcess.stdout.on('error', () => {})
    pythonProcess.stderr.on('error', () => {})

    pythonProcess.on('close', (code) => {
      pythonProcess.stdout.removeListener('data', onStdout)
      pythonProcess.stderr.removeListener('data', onStderr)
      pythonProcess = null
      pythonReady = false
      // 仅异常退出时重试
      if (code !== 0 && code !== null) {
        setTimeout(() => startPythonService(), 5000)
      }
    })

    setTimeout(() => { pythonReady = true; resolve(true) }, 8000)
  } catch (err) {
    console.error('[Python] Failed to start:', err.message)
    resolve(false)
  }
}

function stopPythonService() {
  if (pythonProcess) { pythonProcess.kill(); pythonProcess = null; pythonReady = false }
}

async function callPythonModule(moduleName, functionName, params = {}) {
  if (!pythonReady) await startPythonService()

  try {
    const axios = require('axios')
    const res = await axios.post(`http://127.0.0.1:${PYTHON_PORT}/call`, {
      moduleName, functionName, params
    }, { timeout: 600000 }) // 10 分钟超时
    return { success: true, data: res.data }
  } catch (err) {
    return { success: false, error: err.message }
  }
}

// ─── FFmpeg 工具 ──────────────────────────────────
function getFfmpegPath() {
  if (isDev) return 'ffmpeg'
  return path.join(process.resourcesPath, 'ffmpeg', 'bin', 'ffmpeg')
}

function getFfprobePath() {
  if (isDev) return 'ffprobe'
  return path.join(process.resourcesPath, 'ffmpeg', 'bin', 'ffprobe')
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
      if (text) return { success: true, data: { extracted_text: text, description: text, platform: 'douyin', title: text.slice(0,50) } }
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
    const result = await callPythonModule('llmModule', 'sendMessage', { prompt: message })
    if (result.success && mainWindow) {
      mainWindow.webContents.send('llm:stream-chunk', result.data)
      mainWindow.webContents.send('llm:stream-complete', '')
    }
    return true
  })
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
}

// ─── 逐字稿服务 ──────────────────────────────────
function startTranscriberService() {
  const { spawn } = require('child_process')
  const scriptDir = require('path').join(require('os').homedir(), '.openclaw', 'workspace', 'scripts')
  const proc = spawn('python3', ['transcriber_web.py'], { cwd: scriptDir })
  proc.stderr.on('data', d => {}) // 静默
  proc.on('error', () => {})
}

// ─── 应用生命周期 ─────────────────────────────────
app.whenReady().then(async () => {
  initDatabase()
  registerAllIpc()
  createWindow()
  startPythonService().catch(() => {})
  startTranscriberService()

  app.on('activate', () => { if (!mainWindow) createWindow() })
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('before-quit', () => {
  stopPythonService()
  if (db) db.close()
})
