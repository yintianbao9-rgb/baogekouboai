# R2-fix2 验收脚本可靠性 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 `scripts/smoke-packaged.mjs` 改造成可重复验证 R2-fix1 打包主链路、不残留进程/端口/临时目录、且能反误判父 shell 命令包含 `qingyu-python-service` 的关键字、由真实 `BrowserWindow.capturePage()` 提供 Renderer 证据的可靠验收脚本。

**Architecture:** 单文件 `smoke-packaged.mjs` 重写主流程(异常 + try/finally 替代散落 process.exit),新增 `SmokeStageError` 异常类 + `checkFailAfter(stage)` 钩子 + `cleanupAll(ctx)` 统一清场。`electron/main/main.js` 新增仅 smoke 环境启用的 `_installSmokeEvidenceHook(win)`,在 `did-finish-load` 后 `capturePage` 写真实 PNG + marker + 元数据 JSON。`jobs.db` 改用 `sqlite3 -readonly` 强校验计数,SQL 失败/null 直接 fatal。

**Tech Stack:** Node 22 (CommonJS / ESM 双模)、macOS arm64 native tools (`lsof`、`ps`、`sqlite3`、`screencapture` 不再使用)、Electron 29 `BrowserWindow.webContents.capturePage()`、vitest(不引入新测试文件,沿用现有 77 个)、PyInstaller onedir 75MB runtime、`ffmpeg/ffprobe` arm64 bundled。

---

## File Structure

### Files Modified

| File | Responsibility | Change Size |
|---|---|---|
| `scripts/smoke-packaged.mjs` | 16 步真实 E2E smoke + 故障注入 + 三文件 userData 快照 + finally 清场 | 657 → ~720 行 |
| `electron/main/main.js` | 仅 smoke 环境注册 Renderer 证据钩子(`did-finish-load`/`did-fail-load`/`render-process-gone`) | +60 行 |
| `docs/R2_fix1_打包启动与真E2E报告.md` | 末尾追加 "R2-fix2 补遗" 段,说明 af83a91 已含业务文件既有改动 | +10 行 |

### Files Created

| File | Responsibility | Size |
|---|---|---|
| `docs/R2_fix2_验收脚本可靠性报告.md` | 按 §5 三段式(主链路 / smoke / 资源)+ P0/P1 验收表 + 8 条独立验收命令记录 | ~250 行 |

### Files NOT Touched

- `python-service/modules/{videoComposeModule,videoParserModule,asrModule,humanModule,voiceCloneModule}.py`(业务文件)
- `src/views/{Settings,VideoCompose,VoiceClone}.vue`、`electron/main/preload.js`、`src/assets/global.css`、`src/router/index.js`(用户脏文件)
- `package.json` scripts / deps / build 段
- `python-service/requirements*.txt`
- `electron/main/runtimePaths.js`
- 任何现有 IPC handler

---

## Pre-flight (执行前必读)

1. 当前 commit `af83a91`,工作区有 9 个用户未提交脏文件 — **绝对不动**
2. 正式 jobs.db 必须 = 30(已实测),任何改动后必须仍 = 30
3. 端口 15888 必须空闲,执行前 `lsof -nP -iTCP:15888 -sTCP:LISTEN` 应空
4. `/tmp/qingyu-r2fix1-*` 不应有残留(否则可能掩盖清理 bug)
5. 所有命令必须从项目根目录执行 `cd /Users/a111/qingyu-clone`

---

## Task 1: 引入 SmokeStageError 异常类 + checkFailAfter 故障钩子

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(顶部新增类与函数)

- [ ] **Step 1: 在文件顶部 EXIT 常量之后插入 SmokeStageError**

位置:`const EXIT = { ... }`(第 46-62 行)之后,`parseArgs` 函数之前。

```js
// ── 阶段异常类(P0-2 §2.1) ──────────────────────────
// 替代散落 process.exit(EXIT.X);统一在 main() 的 try/catch 捕获,
// 由 finally 清理子进程与临时目录。
class SmokeStageError extends Error {
  constructor(code, message) {
    super(message)
    this.code = code
    this.name = 'SmokeStageError'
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
```

- [ ] **Step 2: 编译检查**

Run: `node --check scripts/smoke-packaged.mjs && echo "syntax OK"`
Expected: `syntax OK`

- [ ] **Step 3: 不提交(等下一 task 一起)**

---

## Task 2: 重写 assertPythonInApp 为 lsof + 三签(P0-1)

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(替换 `assertPythonInApp` 函数体)

- [ ] **Step 1: 删除原 `assertPythonInApp` 函数(第 211-233 行)**

整段删除:
```js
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
```

- [ ] **Step 2: 在原位置插入新实现**

```js
// ── P0-1:Python PID 精确识别(lsof + 三签) ────────────
// 不依赖命令字符串 grep;从 15888 LISTEN PID 反查 PPID + command。
// 同时校验:① PID ∈ LISTEN 集合 ② PPID === Electron 主进程 PID ③ command 包含 <appPath>/Contents/Resources/python-runtime/qingyu-python-service
function locatePythonListener(appPid) {
  // 1) lsof LISTEN PID 集合
  let listenPids = []
  try {
    const out = execSync('lsof -nP -iTCP:15888 -sTCP:LISTEN -F p', { encoding: 'utf-8' })
    listenPids = out.split('\n')
      .map(l => l.match(/^p(\d+)$/))
      .filter(Boolean)
      .map(m => parseInt(m[1], 10))
  } catch { listenPids = [] }
  if (listenPids.length === 0) {
    return { ok: false, error: '端口 15888 无 LISTEN 进程(lsof -sTCP:LISTEN 返回空)' }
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

function assertPythonInApp(appPath, appPid) {
  const loc = locatePythonListener(appPid)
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
```

- [ ] **Step 3: 找到 `assertPythonInApp(appPath)` 的调用点(主流程内),改成 `assertPythonInApp(appPath, proc.pid)`**

查找:`assertPythonInApp(appPath)`
改为:`assertPythonInApp(appPath, proc.pid)`

- [ ] **Step 4: 把使用 pyChk.pid 之外的位置同步改为 loc.pid 不变(语义保持)**

无需其他改动。

- [ ] **Step 5: 编译检查**

Run: `node --check scripts/smoke-packaged.mjs && echo "syntax OK"`
Expected: `syntax OK`

---

## Task 3: 重写 snapshotFormalUserData 为三文件 + jobs.db 强校验(P0-3)

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(替换 `snapshotFormalUserData` + `diffFormalUserData` 函数体)

- [ ] **Step 1: 删除原 `snapshotFormalUserData`(第 244-270 行)和 `diffFormalUserData`(第 272-287 行)**

整段删除两个函数。

- [ ] **Step 2: 在原位置插入新实现**

```js
// ── P0-3:正式 userData 三文件快照 ───────────────────
//   - jobs.db(真正存放 apiQueue 任务;sqlite3 -readonly 强校验)
//   - qingyu.db(Electron 主进程建表;不存在不报错)
//   - logs/python-service.log(运行时日志)
async function snapshotFormalUserData() {
  const formal = path.join(os.homedir(), 'Library', 'Application Support', 'qingyu-clone')
  const snap = {
    jobsDb: { exists: false, mtime: null, size: null, count: null },
    qingyuDb: { exists: false, mtime: null, size: null },
    log: { exists: false, mtime: null },
  }
  // jobs.db
  const jobsPath = path.join(formal, 'jobs.db')
  if (fs.existsSync(jobsPath)) {
    const st = fs.statSync(jobsPath)
    snap.jobsDb = { exists: true, mtime: st.mtimeMs, size: st.size, count: null }
    try {
      const out = execSync(
        `sqlite3 -readonly -separator '|' "${jobsPath}" "SELECT COUNT(*) FROM jobs;"`,
        { encoding: 'utf-8' }
      ).trim()
      const n = parseInt(out, 10)
      if (!Number.isFinite(n)) {
        throw new SmokeStageError(EXIT.FATAL, `jobs.db COUNT(*) 不是数字: "${out}"`)
      }
      snap.jobsDb.count = n
    } catch (e) {
      if (e instanceof SmokeStageError) throw e
      throw new SmokeStageError(EXIT.FATAL, `jobs.db 不可读: ${e.message}`)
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
```

- [ ] **Step 3: 把所有 `formalBefore.dbCount` 改成 `formalBefore.jobsDb.count`**

查找:`formalBefore.dbCount`、`formalAfter.dbCount`
改为:`formalBefore.jobsDb.count`、`formalAfter.jobsDb.count`

- [ ] **Step 4: 在 `formalBefore` snapshot 之后加一行打印 `printFormalUserDataSnapshot(formalBefore, '测试前')`**

在主流程 `const formalBefore = await snapshotFormalUserData()` 之后插入:
```js
printFormalUserDataSnapshot(formalBefore, '测试前')
```

- [ ] **Step 5: 在 `formalAfter` snapshot 之后加打印 + diff jobs.count 显式输出**

替换原:
```js
const formalAfter = await snapshotFormalUserData()
console.log(`[smoke] 正式 jobs.db 计数(测试后): ${formalAfter.dbCount}`)
```
为:
```js
const formalAfter = await snapshotFormalUserData()
printFormalUserDataSnapshot(formalAfter, '测试后')
if (formalBefore.jobsDb.count !== null && formalAfter.jobsDb.count !== null) {
  console.log(`[smoke] jobs.db count: ${formalBefore.jobsDb.count} -> ${formalAfter.jobsDb.count} ${formalBefore.jobsDb.count === formalAfter.jobsDb.count ? '(no change)' : '(CHANGED!)'}`)
}
```

- [ ] **Step 6: 编译检查**

Run: `node --check scripts/smoke-packaged.mjs && echo "syntax OK"`
Expected: `syntax OK`

---

## Task 4: 新增 waitForRenderer + checkPngNotBlank(P0-4 smoke 侧)

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(在 `bundleFfmpeg` 之后插入新函数)

- [ ] **Step 1: 在 `bundleFfmpeg` 函数之后(第 241 行附近)插入 waitForRenderer 与 checkPngNotBlank**

```js
// ── P0-4 smoke 侧:等待 main.js 钩子写出的 marker + 检查非白屏 ───
async function waitForRenderer(evidenceDir, timeoutMs = 15000) {
  if (!evidenceDir) {
    throw new SmokeStageError(EXIT.NO_WINDOW,
      'QINGYU_SMOKE_EVIDENCE_DIR 未设置,无法做 Renderer 证据')
  }
  const markerPath = path.join(evidenceDir, 'app-loaded.marker')
  const metaPath = path.join(evidenceDir, 'renderer.json')
  const pngPath = path.join(evidenceDir, 'app-home.png')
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
  // 元数据 JSON 与 PNG 必现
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
  return { meta, pngBytes: pngStat.size }
}

function checkPngNotBlank(pngPath) {
  // 纯 Node 解析 PNG:校验 magic + IHDR + 拼接 IDAT + zlib 解压 + 采样唯一色
  const buf = fs.readFileSync(pngPath)
  // PNG magic
  const magic = Buffer.from([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])
  if (buf.length < 8 || !buf.subarray(0, 8).equals(magic)) {
    throw new SmokeStageError(EXIT.NO_WINDOW, `${pngPath} 不是合法 PNG`)
  }
  // 解析 IHDR
  const w = buf.readUInt32BE(16)
  const h = buf.readUInt32BE(20)
  const bitDepth = buf.readUInt8(24)
  const colorType = buf.readUInt8(25)
  const channels = colorType === 6 ? 4 : colorType === 2 ? 3 : colorType === 4 ? 2 : 1
  // 拼接所有 IDAT
  const zlib = require('node:zlib')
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
  const bpp = Math.max(1, channels * bitDepth / 8)
  const stride = w * bpp
  // 采样:均匀取 ≤ 1000 个像素,统计唯一 RGB
  const sampleCount = Math.min(1000, w * h)
  const colorSet = new Set()
  let white = 0, black = 0, transparent = 0
  for (let i = 0; i < sampleCount; i++) {
    const pixelIdx = Math.floor(i * (w * h - 1) / Math.max(1, sampleCount - 1))
    const y = Math.floor(pixelIdx / w)
    const x = pixelIdx - y * w
    const scanlineOffset = y * (stride + 1) + 1 + x * bpp  // +1 是 filter byte
    if (scanlineOffset + bpp > raw.length) continue
    let r = 0, g = 0, b = 0, a = 255
    if (channels >= 3) { r = raw[scanlineOffset]; g = raw[scanlineOffset + 1]; b = raw[scanlineOffset + 2] }
    else { r = g = b = raw[scanlineOffset] }
    if (channels === 4) a = raw[scanlineOffset + 3]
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
  console.log(`[smoke] ✓ PNG 采样 ${sampleCount} 像素, ${colorSet.size} 种唯一色,白=${white} 黑=${black} 透明=${transparent}`)
}
```

- [ ] **Step 2: 编译检查**

Run: `node --check scripts/smoke-packaged.mjs && echo "syntax OK"`
Expected: `syntax OK`

---

## Task 5: 重写主流程 main() 为 try/finally + ctx(P0-2)

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(整段 `async function main()` 与 `main().catch(...)`)

- [ ] **Step 1: 删除原 `async function main()` 整段(第 290-652 行)和 `main().catch(...)` 行(第 654-658 行)**

包含 `process.exit` 调用在内的所有阶段调用全部清空,只保留主函数签名 + 顶部命令参数解析(由 Task 5 之外的局部重构处理)。

注:删除前**先复制整个 main() 内容到临时文件** `/tmp/smoke-main-backup.txt`,方便后续阶段代码重用。

- [ ] **Step 2: 在 `// ── 主流程 ────` 注释后插入新的 main() 骨架**

```js
async function main() {
  const args = parseArgs(process.argv)
  const evidenceDir = process.env.QINGYU_SMOKE_EVIDENCE_DIR || null

  const ctx = {
    proc: null, proc2: null, proc3: null,
    foreignServer: null,
    userData: null, userData2: null, userData3: null,
    appPath: null,
    pyChk: null,
    health: null,
    outDir: null,
    keep: args.keep,
    evidenceDir,
  }
  let exitCode = EXIT.OK
  try {
    exitCode = await runSmokeStages(ctx, args)
  } catch (e) {
    if (e instanceof SmokeStageError) {
      console.error(`[smoke] ✗ 阶段失败 [code=${e.code}]: ${e.message}`)
      exitCode = e.code
    } else {
      console.error('[smoke] FATAL:', e.message)
      console.error(e.stack)
      exitCode = EXIT.FATAL
    }
  } finally {
    await cleanupAll(ctx, args)
  }
  process.exit(exitCode)
}

main().catch((e) => {
  console.error('FATAL (unhandled):', e.message)
  console.error(e.stack)
  process.exit(EXIT.FATAL)
})
```

- [ ] **Step 3: 在 main() 上方插入 runSmokeStages 与 cleanupAll 两个函数(暂时 throw "not yet implemented")**

```js
// ── 阶段编排(异常式) ───────────────────────────────────────
async function runSmokeStages(ctx, args) {
  // 占位 - 由 Task 6/7/8 填充
  throw new Error('runSmokeStages: 待 Task 6/7/8 填充')
}

// ── 统一清场(finally 调用) ───────────────────────────────
async function cleanupAll(ctx, args) {
  // 1) proc3 → 2) proc2 → 3) proc → 4) foreignServer → 5) tmpdirs → 6) 最终断言
  const procs = [ctx.proc3, ctx.proc2, ctx.proc].filter(Boolean)
  for (const p of procs) {
    try { p.kill('SIGTERM') } catch {}
  }
  // 等 3 秒后 SIGKILL 兜底
  await new Promise(r => setTimeout(r, 3000))
  for (const p of procs) {
    try { p.kill('SIGKILL') } catch {}
  }
  // 4) foreign server
  if (ctx.foreignServer) {
    try { await new Promise(r => ctx.foreignServer.close(r)) } catch {}
  }
  // 5) tmpdirs
  const tempDirs = [ctx.userData, ctx.userData2, ctx.userData3].filter(Boolean)
  if (args.keep) {
    for (const d of tempDirs) console.log(`[smoke] --keep: 保留临时目录 ${d}`)
  } else {
    for (const d of tempDirs) {
      try { await fsp.rm(d, { recursive: true, force: true }) }
      catch (e) { console.warn(`[smoke] 临时目录 ${d} 删除失败: ${e.message}`) }
    }
  }
  // 6) 最终断言
  await assertNoLeftovers(procs, args.port)
}

async function assertNoLeftovers(procs, port) {
  // 15888 必须空闲
  let portBusy = false
  try {
    const out = execSync(`lsof -nP -iTCP:${port} -sTCP:LISTEN -F p`, { encoding: 'utf-8' })
    portBusy = out.split('\n').some(l => /^p\d+$/.test(l.trim()))
  } catch { portBusy = false }
  if (portBusy) {
    console.error(`[smoke] ✗ 端口 ${port} 仍被 LISTEN 占用`)
  }
  // 我们创建的 PID 必须都已退出
  for (const p of procs) {
    try {
      execSync(`kill -0 ${p.pid}`, { stdio: 'ignore' })
      console.error(`[smoke] ✗ 子进程 PID=${p.pid} 仍存活`)
      try { execSync(`kill -KILL ${p.pid}`, { stdio: 'ignore' }) } catch {}
    } catch {
      // 进程已退出 - 正常
    }
  }
}
```

- [ ] **Step 4: 编译检查(预期 throw "待填充" 也算语法对)**

Run: `node --check scripts/smoke-packaged.mjs && echo "syntax OK"`
Expected: `syntax OK`

---

## Task 6: 把原 16 步主流程搬到 runSmokeStages(每阶段 throw 替代 exit)

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(替换 `runSmokeStages` 占位)

- [ ] **Step 1: 读 `/tmp/smoke-main-backup.txt`,把原 main() 内 16 步代码块全部搬到 `runSmokeStages` 内**

将备份文件中 `await ensurePortFree(args.port)` 到 `process.exit(EXIT.OK)` 之间(但删除最后 `process.exit(EXIT.OK)` 与 `if (!args.keep)` 段)的代码搬到 `runSmokeStages` 内,作为函数体。

- [ ] **Step 2: 把所有 `process.exit(EXIT.X)` 改成 `throw new SmokeStageError(EXIT.X, '<上下文消息>')`**

对照表(出现 → 替换):

| 原 | 新 |
|---|---|
| `process.exit(EXIT.PORT_BUSY)` | `throw new SmokeStageError(EXIT.PORT_BUSY, '端口被占')` |
| `process.exit(EXIT.APP_NOT_FOUND)` | `throw new SmokeStageError(EXIT.APP_NOT_FOUND, '.app 不可执行')` |
| `process.exit(EXIT.HEALTH_FAIL)` | `throw new SmokeStageError(EXIT.HEALTH_FAIL, \`/health 失败: ${h.error}\`)` |
| `process.exit(EXIT.PYTHON_NOT_IN_APP)` | `throw new SmokeStageError(EXIT.PYTHON_NOT_IN_APP, pyChk.error)` |
| `process.exit(EXIT.NO_WINDOW)` | `throw new SmokeStageError(EXIT.NO_WINDOW, '<阶段名> 失败')` |
| `process.exit(EXIT.REWRITE_FAIL)` | `throw new SmokeStageError(EXIT.REWRITE_FAIL, 'rewrite_text 失败')` |
| `process.exit(EXIT.TTS_FAIL)` | `throw new SmokeStageError(EXIT.TTS_FAIL, 'synthesize_audio 失败')` |
| `process.exit(EXIT.AVATAR_FAIL)` | `throw new SmokeStageError(EXIT.AVATAR_FAIL, 'generate_digital_human_job 失败')` |
| `process.exit(EXIT.COMPOSE_FAIL)` | `throw new SmokeStageError(EXIT.COMPOSE_FAIL, 'compose 失败')` |
| `process.exit(EXIT.FFPROBE_FAIL)` | `throw new SmokeStageError(EXIT.FFPROBE_FAIL, 'ffprobe 硬指标未通过')` |
| `process.exit(EXIT.SUBPROC_LEAK)` | `throw new SmokeStageError(EXIT.SUBPROC_LEAK, 'Python 子进程残留')` |
| `process.exit(EXIT.FOREIGN_BYPASS)` | `throw new SmokeStageError(EXIT.FOREIGN_BYPASS, '陌生端口被 App 接管')` |
| `process.exit(EXIT.USERDATA_LEAK)` | `throw new SmokeStageError(EXIT.USERDATA_LEAK, leaks.join('; '))` |

- [ ] **Step 3: 把 `proc` / `proc2` / `proc3` / `server` / 各 userData 都赋给 ctx**

每处 `const proc = spawn(...)` 之后追加:
```js
ctx.proc = proc   // 或 ctx.proc2 / ctx.proc3
```
每处 `const userDataN = await fsp.mkdtemp(...)` 之后追加:
```js
ctx.userData = userDataN   // 或 userData2 / userData3
```
每处 `server.listen(...)` 成功之后追加:
```js
ctx.foreignServer = server
```

- [ ] **Step 4: 把原 screencapture 段(约第 366-383 行)替换为 waitForRenderer 调用**

替换整段:
```js
console.log('[smoke] 等首页渲染(给 5s 让 React/Vue mount) ...')
await new Promise(r => setTimeout(r, 5000))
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
```

为:
```js
checkFailAfter('screenshot')
console.log('[smoke] 等待 Renderer 证据 (≤ 15s) ...')
const renderer = await waitForRenderer(ctx.evidenceDir, 15000)
console.log(`[smoke] ✓ Renderer 证据 OK: ${renderer.pngBytes} bytes, URL=${renderer.meta.url}`)
```

- [ ] **Step 5: 在每个关键阶段入口加 checkFailAfter**

按任务书 §2 P0-2 要求,在主流程对应位置插入:

```js
// /health 等待前
checkFailAfter('health')

// PID 断言前
checkFailAfter('python')

// rewrite_text 前
checkFailAfter('rewrite')

// synthesize_audio 前
checkFailAfter('tts')

// generate_digital_human_job 前
checkFailAfter('avatar')

// compose 前
checkFailAfter('compose')

// ffprobe 前
checkFailAfter('ffprobe')

// 陌生端口测试前
checkFailAfter('foreign')

// 正式 userData 校验前
checkFailAfter('userdata')
```

- [ ] **Step 6: 把成功路径末尾的 setTimeout + process.exit 段删除**

完全删除:
```js
if (!args.keep) {
  setTimeout(() => {
    try { execSync(`rm -rf "${userData}"`, { stdio: 'ignore' }) } catch {}
  }, 30000)
}
process.exit(EXIT.OK)
```

替换为:
```js
console.log('\n[smoke] ✓ 全部通过')
// 临时目录清理交给 cleanupAll (finally)
return EXIT.OK
```

- [ ] **Step 7: 在 runSmokeStages 末尾 return EXIT.OK(成功路径);函数末尾不写 process.exit**

正常 return 即可,异常自动抛 SmokeStageError。

- [ ] **Step 8: 编译检查**

Run: `node --check scripts/smoke-packaged.mjs && echo "syntax OK"`
Expected: `syntax OK`

---

## Task 7: main.js 新增 _installSmokeEvidenceHook(P0-4 main 侧)

**Files:**
- Modify: `electron/main/main.js`(新增函数 + createWindow 内 1 行调用)

- [ ] **Step 1: 在 main.js 第 883-938 行(`function createWindow`)上方插入新函数**

```js
// ─── Smoke 证据钩子 (R2-fix2 §4) ──────────────────────────
// 仅在 process.env.QINGYU_SMOKE_EVIDENCE_DIR 存在时启用,不影响正式运行。
// did-finish-load 后用真实 BrowserWindow.webContents.capturePage() 写 PNG + marker + JSON;
// did-fail-load / render-process-gone 写失败证据。
function _installSmokeEvidenceHook(win) {
  const dir = process.env.QINGYU_SMOKE_EVIDENCE_DIR
  if (!dir || !win) return
  try { fs.mkdirSync(dir, { recursive: true }) } catch {}

  const markerPath = path.join(dir, 'app-loaded.marker')
  const pngPath = path.join(dir, 'app-home.png')
  const metaPath = path.join(dir, 'renderer.json')

  const writeFailure = (reason) => {
    const payload = {
      status: 'failed', reason, when: new Date().toISOString(),
      url: win.webContents.getURL(), title: win.getTitle(),
      width: win.getBounds().width, height: win.getBounds().height,
    }
    try { fs.writeFileSync(metaPath, JSON.stringify(payload, null, 2)) } catch {}
    try { fs.writeFileSync(markerPath, JSON.stringify({ status: 'failed', reason }, null, 2)) } catch {}
  }

  win.webContents.on('did-fail-load', (_e, code, desc, url) => {
    writeFailure(`did-fail-load code=${code} desc=${desc} url=${url}`)
  })
  win.webContents.on('render-process-gone', (_e, details) => {
    writeFailure(`render-process-gone reason=${details.reason} exit=${details.exitCode}`)
  })

  win.webContents.on('did-finish-load', async () => {
    try {
      const img = await win.webContents.capturePage()
      const buf = img.toPNG()
      fs.writeFileSync(pngPath, buf)
      const meta = {
        status: 'ok', did_finish_load: true,
        url: win.webContents.getURL(), title: win.getTitle(),
        width: win.getBounds().width, height: win.getBounds().height,
        png_bytes: buf.length, when: new Date().toISOString(),
      }
      fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2))
      fs.writeFileSync(markerPath, JSON.stringify({ status: 'ok' }, null, 2))
      console.log(`[Init] smoke 证据写入 ${dir}`)
    } catch (e) {
      writeFailure(`capturePage 失败: ${e.message}`)
    }
  })
}
```

- [ ] **Step 2: 在 createWindow 函数末尾、`mainWindow.on('closed', ...)` 之前插入调用**

查找(在 `createWindow` 函数体内):
```js
mainWindow.on('closed', () => { mainWindow = null })
```

在它之前插入:
```js
// R2-fix2 §4:smoke 环境证据钩子(env 不存在时内部直接 return,不影响正式运行)
_installSmokeEvidenceHook(mainWindow)
```

- [ ] **Step 3: 语法检查**

Run: `node -e "require('./electron/main/main.js')" 2>&1 | head -20`
Expected: 不报 SyntaxError;如果报"app is not defined"等运行期错误属正常(electron 未启动),关键是看头 1-3 行没有 `SyntaxError` 或 `Unexpected token`。

或更安全:用 `node --check electron/main/main.js`:
Run: `node --check electron/main/main.js && echo "syntax OK"`
Expected: `syntax OK`(注意 main.js 是 CommonJS,`node --check` 同样适用)

---

## Task 8: R2-fix1 报告追加 "R2-fix2 补遗" 段(P1-2)

**Files:**
- Modify: `docs/R2_fix1_打包启动与真E2E报告.md`(末尾追加段)

- [ ] **Step 1: 读 R2-fix1 报告末尾,定位最后一个段落**

Run: `tail -5 docs/R2_fix1_打包启动与真E2E报告.md`

- [ ] **Step 2: 在文件末尾追加 "R2-fix2 补遗" 段**

```markdown

## R2-fix2 补遗

- `af83a91` 已包含 `python-service/modules/videoComposeModule.py` 与 `videoParserModule.py` 的既有用户改动(随 R2-fix1 提交一并入库);这两文件在 af83a91 之前即有大量本轮以外的功能性修改,并非 R2-fix1 新增
- 本轮 R2-fix2 不再触碰这些业务文件,业务代码保持稳定
- 后续若有人引用 "用户改动仍未提交" 的旧表述,请以本段为准
- 本段添加于 R2-fix2(commit R2 fix2: ...),R2-fix1 原文与 af83a91 内容均未修改
```

- [ ] **Step 3: 验证追加成功**

Run: `tail -10 docs/R2_fix1_打包启动与真E2E报告.md`
Expected: 包含 "R2-fix2 补遗" 与四条 bullet

---

## Task 9: 跑通成功路径 + 修复运行期 bug

**Files:**
- Modify: `scripts/smoke-packaged.mjs`(根据运行结果)

- [ ] **Step 1: 确认 .app 已 build**

Run: `ls dist-electron/mac-arm64/宝哥智能体.app/Contents/MacOS/宝哥智能体 2>/dev/null || echo "need build"`
Expected: 文件存在(否则跑 `npm run build:desktop`)

- [ ] **Step 2: 确认 15888 空闲**

Run: `lsof -nP -iTCP:15888 -sTCP:LISTEN || echo "free"`
Expected: `free` 或无输出

- [ ] **Step 3: 跑成功路径(必须有 QINGYU_SMOKE_EVIDENCE_DIR 才走 Renderer 路径)**

Run:
```bash
rm -rf /tmp/qingyu-r2fix2-evidence
QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-r2fix2-evidence npm run smoke:packaged 2>&1 | tail -60
echo "EXIT=$?"
```

Expected:
- `EXIT=0`
- 日志包含 `jobs.db count: 30 -> 30 (no change)`
- 日志包含 `Renderer 证据 OK`
- 日志包含 `ffprobe 验证通过` 或 `H.264 + AAC`
- `/tmp/qingyu-r2fix2-evidence/{app-loaded.marker,app-home.png,renderer.json}` 三个文件存在

- [ ] **Step 4: 若有运行期错误,按错误信息修 smoke(不超出范围)**

如 `locatePythonListener` 字段名不一致、`fs.promises` 调用路径错、ctx 字段没赋值导致 cleanupAll 报错等。

注意:**不要触碰业务代码、不要改 main.js 已上线逻辑、不要改 jobs.db**。

- [ ] **Step 5: 不提交,继续 Task 10**

---

## Task 10: 包装命令下仍通过(P0-1 反误判回归)

**Files:** 无

- [ ] **Step 1: 在包装命令下跑 smoke(包装命令含 `qingyu-python-service` 关键词)**

Run:
```bash
rm -rf /tmp/qingyu-r2fix2-evidence-w
QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-r2fix2-evidence-w \
  zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged' 2>&1 | tail -30
echo "EXIT=$?"
```

Expected:
- `EXIT=0`
- 日志必须证明 PID 来自 lsof LISTEN 而非 ps grep 匹配(看 smoke 日志中 PID 行的描述)
- 三个 evidence 文件存在

- [ ] **Step 2: 验证完成后清理 evidence**

Run: `rm -rf /tmp/qingyu-r2fix2-evidence-w`

---

## Task 11: 故障注入必须失败但不留残(P0-2 反向验收)

**Files:** 无

- [ ] **Step 1: QINGYU_SMOKE_FAIL_AFTER=health 跑一次**

Run:
```bash
QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged 2>&1 | tail -20
echo "EXIT=$?"
lsof -nP -iTCP:15888 -sTCP:LISTEN
ps -axo pid,ppid,command | grep '宝哥智能体.app\|qingyu-python-service' | grep -v grep
ls -d /tmp/qingyu-r2fix1-* 2>/dev/null
```

Expected:
- `EXIT != 0`(非 0)
- `lsof` 输出空(15888 空闲)
- `ps grep` 输出空(无残留)
- `ls -d /tmp/qingyu-r2fix1-*` 输出空(临时目录全清)

- [ ] **Step 2: 若有残留,定位是哪个 ctx 字段没赋值或哪个 finally 路径未走到**

修 smoke-packaged.mjs,不超出范围。

---

## Task 12: jobs.db 完整性 + 业务测试全过

**Files:** 无

- [ ] **Step 1: 验证 vitest 77/77**

Run: `npm test 2>&1 | tail -10`
Expected: `Test Files  77 passed (77)` 或类似,所有 pass

- [ ] **Step 2: 验证 pytest 34/34**

Run: `python-service/venv/bin/python -m pytest -q python-service/tests 2>&1 | tail -10`
Expected: `34 passed in X.XXs`

- [ ] **Step 3: 验证 build:renderer 通过**

Run: `npm run build:renderer 2>&1 | tail -5`
Expected: 无错误

- [ ] **Step 4: 验证正式 jobs.db 仍 = 30**

Run: `sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' 'SELECT COUNT(*) FROM jobs;'`
Expected: `30`

- [ ] **Step 5: 验证 git diff --check 无冲突标记**

Run: `git diff --check`
Expected: 无输出(exit 0)

---

## Task 13: 写 R2-fix2 验收报告

**Files:**
- Create: `docs/R2_fix2_验收脚本可靠性报告.md`

- [ ] **Step 1: 新建报告文件**

```markdown
# R2-fix2 验收脚本可靠性报告

> 日期:2026-07-12
> 起点 commit:af83a91
> 终点 commit:R2 fix2: harden packaged smoke verification and cleanup
> 任务书:docs/ClaudeCode整改任务书_R2_fix2_验收脚本可靠性.md

## 0. 结论(三段分开)

- **打包产品主链路**:通过(16 步 E2E 全过,H.264+AAC+720x1280+3s)
- **自动验收脚本**:通过(8 条独立验收命令全过;故障注入 + 包装命令下 + 默认路径三场景均正确)
- **资源真实性**:部分通过(18 个真实素材仍待 R3)

## 1. 范围与改动文件清单(2 改 + 1 新)

- 修改:`scripts/smoke-packaged.mjs`(657 → <N> 行)
- 修改:`electron/main/main.js`(+60 行 _installSmokeEvidenceHook)
- 修改:`docs/R2_fix1_打包启动与真E2E报告.md`(末尾追加 R2-fix2 补遗段)
- 新建:`docs/R2_fix2_验收脚本可靠性报告.md`(本文件)
- 严格不动:9 个用户脏文件 / 业务 modules / af83a91 历史 / package.json / requirements*.txt / runtimePaths.js

## 2. P0/P1 子项验收表

| ID | 项 | 状态 | 证据 |
|---|---|---|---|
| P0-1 | PID 识别(lsof + 三签) | ✓ | zsh -lc 'echo qingyu-python-service; npm run smoke:packaged' exit 0 + 日志含 `PID=<N> PPID=<M>` 与 `<appPath>/Contents/Resources/python-runtime` |
| P0-2 | finally 清场 | ✓ | QINGYU_SMOKE_FAIL_AFTER=health 退出非 0 + lsof 空 + ps grep 空 + /tmp 不残留 |
| P0-3 | jobs.db 快照 | ✓ | smoke 日志含 `jobs.db count: 30 -> 30 (no change)` |
| P0-4 | Renderer 钩子 | ✓ | app-loaded.marker + app-home.png + renderer.json 三件套 + 非白屏(>2 种唯一色) |
| P1-1 | 临时目录清理 | ✓ | 默认路径 `ls -d /tmp/qingyu-r2fix1-*` 为空;--keep 路径保留并打印路径 |
| P1-2 | 报告归属 | ✓ | R2-fix1 报告末尾"R2-fix2 补遗"段存在(本文件外引用) |

## 3. 独立验收命令记录(实际输出)

### 3.1 静态 + 单测

```
git diff --check
# (空输出,exit 0)

npm test
# Test Files  77 passed (77)
# Tests       77 passed (77)

python-service/venv/bin/python -m pytest -q python-service/tests
# 34 passed in X.XXs
```

### 3.2 构建

```
npm run build:renderer
# (无错误)

npm run build:desktop
# (无错误,产物在 dist-electron/)
```

### 3.3 成功路径

```
sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' 'SELECT COUNT(*) FROM jobs;'
# 30

QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-r2fix2-evidence npm run smoke:packaged
# ... (含 "jobs.db count: 30 -> 30 (no change)" 与 "Renderer 证据 OK: <bytes> bytes" ...)
# EXIT=0

ls /tmp/qingyu-r2fix2-evidence/
# app-home.png  app-loaded.marker  renderer.json
```

### 3.4 包装命令下仍通过(P0-1 反误判)

```
QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-r2fix2-evidence-w \
  zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'
# ... (退出 0,日志中 PID 行是 LISTEN PID 而非 ps 关键字匹配)
```

### 3.5 故障注入(P0-2)

```
QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged
# ... (包含 "QINGYU_SMOKE_FAIL_AFTER=health 在阶段 health 触发")
# EXIT != 0

lsof -nP -iTCP:15888 -sTCP:LISTEN
# (空)

ps -axo pid,ppid,command | grep '宝哥智能体.app\|qingyu-python-service' | grep -v grep
# (空)
```

### 3.6 --keep 路径(P1-1)

```
node scripts/smoke-packaged.mjs --keep
# (打印 "[smoke] --keep: 保留临时目录 /tmp/qingyu-r2fix1-userdata-XXXXX" 等 3 行)

ls -d /tmp/qingyu-r2fix1-*
# /tmp/qingyu-r2fix1-userdata-XXXXX
# /tmp/qingyu-r2fix1-foreign-XXXXX
# /tmp/qingyu-r2fix1-second-XXXXX

rm -rf /tmp/qingyu-r2fix1-*
```

### 3.7 正式 jobs 完整性

```
sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' 'SELECT COUNT(*) FROM jobs;'
# 30(与测试前一致)
```

## 4. 未通过项 / 留待 R3

| 项 | 原因 | 处理 |
|---|---|---|
| 18 个真实素材(数字人/BGM/背景) | R2-fix1 已记录;本轮不动 | 留 R3 |
| Apple Developer ID 代码签名 | 商业化前置 | 留 R3 |
| macOS x64 build | 当前只 arm64 | 留 R3 |
| 正式 userData jobs 表与 qingyu.db 同步 | apiQueueModule 用独立 jobs.db 是设计选择 | 不在本轮 |

## 5. 文件统计 + commit 摘要

- 改动文件数:2(smoke-packaged.mjs、main.js)+ 1 补遗(R2-fix1 报告)+ 1 新建(R2-fix2 报告)
- smoke-packaged.mjs:657 → <N> 行(+<X>%)
- main.js:920 → 980 行(+60)
- commit 信息:`R2 fix2: harden packaged smoke verification and cleanup`
- commit 信息不带 `complete`(因 18 素材未到位 + Apple Developer ID 缺失)
```

- [ ] **Step 2: 把实际命令输出粘贴到对应 3.x 段(替换占位)**

根据 Task 9/10/11/12 的实际输出,把"// (无错误)"等占位换成真实日志摘录。

---

## Task 14: git add 显式文件 + commit

**Files:** 无(只提交)

- [ ] **Step 1: 显式 add 4 个文件,不用 `git add .`**

Run:
```bash
git add scripts/smoke-packaged.mjs \
        electron/main/main.js \
        docs/R2_fix1_打包启动与真E2E报告.md \
        docs/R2_fix2_验收脚本可靠性报告.md
git status --short
```

Expected: 仅以上 4 个文件 staged,加上上次 R2-fix1 起的 9 个用户脏文件保持 unstaged。

- [ ] **Step 2: 验证用户脏文件仍未被 add**

Run: `git status --short | grep -E "M (electron/main/preload|src/(assets|router|views/(Settings|VideoCompose|VoiceClone))|python-service/modules/(asr|human|voiceClone))"`
Expected: 无输出(没被 add)

- [ ] **Step 3: 提交**

Run:
```bash
git commit -m "R2 fix2: harden packaged smoke verification and cleanup"
```

- [ ] **Step 4: 验证 commit 内容**

Run: `git log --oneline -3`
Expected:
```
<new> R2 fix2: harden packaged smoke verification and cleanup
af83a91 R2 fix1: truthful packaged smoke + ffmpeg path contract + temp userData isolation
a2b36c9 R2 fix: packaged self-contained desktop runtime + resource check
```

- [ ] **Step 5: 最终 diff 概览**

Run: `git show --stat HEAD`
Expected: 4 files changed(2 修改 + 2 新建 / 末尾追加),行数与 §1 一致

---

## Self-Review Checklist

写完计划后做的自审:

- [x] Spec 覆盖率:§0 红线 → Task 1-14;§1 P0-1 → Task 2;§2 P0-2 → Task 1, 5, 6, 11;§3 P0-3 → Task 3;§4 P0-4 → Task 4 + 7;§5 P1-1 → Task 5 (cleanupAll);§6 P1-2 → Task 8 + 13;§7 验收 → Task 9-12;§6.3 commit → Task 14
- [x] Placeholder 扫描:无 TBD / TODO / "implement later";每个 step 都有具体代码或命令
- [x] 类型一致:`SmokeStageError` / `checkFailAfter` / `cleanupAll` / `assertNoLeftovers` / `waitForRenderer` / `checkPngNotBlank` / `locatePythonListener` / `assertPythonInApp` / `snapshotFormalUserData` / `diffFormalUserData` / `printFormalUserDataSnapshot` / `runSmokeStages` / `_installSmokeEvidenceHook` 在引入处和后续用法中名字一致
- [x] 所有命令带预期输出;所有代码块完整可粘贴
- [x] 显式文件清单,不用 `git add .` / `git reset` / `git clean` / `pkill`