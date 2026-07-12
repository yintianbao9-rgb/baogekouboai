# R2-fix2a Spec: packaged smoke 自给自足 + 强清场 + 必选测试覆盖

> 前置:R2-fix2(`ec5515d`)已通过基础 8 项验收,但提交后独立复验发现仍剩 8 项硬问题
> 整改依据:`docs/ClaudeCode整改任务书_R2_fix2_验收脚本可靠性.md` 顶部"提交后独立复验"段(line 13-20)
> 用户增补修订(2026-07-12 第一轮 6 项):evidence 默认保留、cleanup-stale 三重验证、6 类必选测试、console.ndjson、报告全文据实纠正、冷构建前置
> 用户增补修订(2026-07-12 第二轮 5 项):userData/evidence 分离清理、assertNoLeftovers 只杀 ownedPids、marker 严格验证 + process.kill API、preflight 独立错误类型 + 空 console.ndjson、修正旧 evidence 测试与 --skip-build 退出码
> 下一次提交 commit message 锁定为 `R2 fix2a: make packaged smoke self-contained and enforce cleanup`

## 0. TL;DR — 8 项剩余问题 + 6 项用户增补

### 任务书 line 13-20 列出(整改对象)

| # | 等级 | 问题 | 关键修复 |
|---|------|------|---------|
| 1 | P0 | 默认命令仍失败(`EXIT=5`) | smoke 自建 `output/playwright/r2-fix2/<run_id>/`,无需 `QINGYU_SMOKE_EVIDENCE_DIR` env |
| 2 | P0 | 包装命令仍失败 + 报告误述 | 同 1;R2-fix2 报告 line 142-143 全文据实纠正 |
| 3 | P0 | 清场断言假通过 | `assertNoLeftovers` 失败 throw + exitCode=`CLEANUP_FAIL=14` |
| 4 | P0 | 证据可复用旧文件 | `run_id` 写入 App env + marker + JSON,smoke 只接受本轮 ID |
| 5 | P1 | 输出目录写 r2-fix1 | 改 `output/playwright/r2-fix2/<run_id>/` |
| 6 | P1 | 没有新测试 | 任务书 §3 全 7 类必选 + 用户增补 |
| 7 | P1 | console error 未记录 | main 钩子监听 `console-message`,error 进 `console.ndjson`,白名单阻断 |
| 8 | P1 | SQLite 仍依赖 CLI | better-sqlite3 `readonly + fileMustExist` + 参数化 API,禁拼 shell |

### 用户 2026-07-12 增补 11 项修订

#### 第一轮 6 项(原 spec 已纳入)

| # | 修订 | 含义 |
|---|------|------|
| U1 | evidence 默认保留,显式 flag 才删除 | `--keep-evidence` 改为默认行为(隐含);新 flag `--clean-evidence` 才删 |
| U2 | cleanup-stale 三重验证 | ownership marker(`.smoke-owner.json`) + 最小年龄(默认 1 小时) + owner PID 已退出;任一失败 → 不删;若应删未删 → `CLEANUP_FAIL` |
| U3 | 6 类必选测试 | PID / run_id / Renderer / jobs / 故障注入 / 临时目录 — 全部为 P0,缺一不可 |
| U4 | console 统一 `console.ndjson` | 文件名 + 解析器(ndjson 流式读),不再用 `console.json` 数组 |
| U5 | 报告全文据实纠正 | 不保留 R2-fix2 报告错误结论,全文以本轮实测为准重写 |
| U6 | 冷构建验收放最前 | `npm run smoke:cold` 先跑(dist-electron 删除 → build → smoke),失败则任何 packaged smoke 都不准 |

#### 第二轮 5 项(本修订)

| # | 修订 | 含义 |
|---|------|------|
| U7 | **userData 与 evidence 分离清理** | userData(normal/foreign/second 三类)默认删,`--keep` 才保留;evidence 默认留,`--clean-evidence` 才删。**两条 flag 互不影响** |
| U8 | **assertNoLeftovers 只杀 ownedPids** | 15888 LISTEN 上的 PIDs **禁止 SIGKILL**(可能是用户自己的服务);只报告 → `CLEANUP_FAIL`。只能 SIGKILL 本轮 ownedPids(ctx.proc / proc2 / proc3 / Python 子进程等) |
| U9 | **marker 严格验证 + process.kill API** | `.smoke-owner.json` 必须同时含 `run_id` / `pid` / `created_at` 三字段且类型正确;PID 存活检测统一用 `process.kill(pid, 0)`,**禁止拼 shell**(`kill -0` / `ps -p` / `lsof` 拼命令) |
| U10 | **preflight 独立错误类型 + 空 console.ndjson** | preflight lib 抛 `PreflightError`(含 code/reason/details),由 smoke 主脚本统一转换为 `SmokeStageError`;main.js 钩子启用时立即 `writeFileSync` 创建空 `console.ndjson`(0 字节),便于 smoke 检测钩子是否生效 |
| U11 | **修正旧 evidence 测试与 --skip-build 退出码** | 旧 evidence 测试用新 run_id 启动时显式读 marker 验证 run_id 不匹配;`--skip-build` + `.app` 缺失 → `APP_NOT_FOUND=1`(不再误用 `PORT_BUSY=2`) |

## 1. 设计原则

| 决策 | 理由 |
|------|------|
| userData 默认删 / evidence 默认留 | 临时 App 数据无价值;evidence 有复验价值;两者 flag 独立,避免一刀切 |
| ownership marker 强约束 | tmpdir 在 `os.tmpdir()` 下,可能与别的项目同名目录重名,必须靠 marker 验归属 |
| 最小年龄 | 防止误删正在跑的 smoke 留下的 in-progress 目录 |
| owner PID 已退出 | 防删活进程占用的 tmpdir(虽然 smoke 不会让进程活到那时,但兜底) |
| assertNoLeftovers 只杀 ownedPids | 15888 上的 PID 可能是用户自己的服务;杀错代价大;只报告并 fail 让用户决定 |
| 冷构建前置 | 没有 .app,任何 packaged smoke 都是演戏;先证 build 真能跑通 |
| run_id 全链路 | 防止复用旧 evidence 目录作弊 |
| better-sqlite3 替代 CLI | 消除 sqlite3 CLI 3.51 的 `unable to open database file` 漂移 |
| process.kill API 替代 shell | Node 原生 API,跨平台一致;禁拼 shell 防止注入 |
| PreflightError 解耦 | preflight 库不依赖 smoke 主脚本的 EXIT/SmokeStageError,主脚本做转换 |
| 空 console.ndjson | 钩子启用即创建 0 字节文件;smoke 检测文件存在即视为钩子生效 |
| vitest 必选 6 类 | 任务书 §3 全部命中,缺一不可 |

## 2. 文件结构

### 新增

| 文件 | 职责 |
|------|------|
| `scripts/smoke-packaged-preflight.mjs` | preflight + run_id + ownership marker + better-sqlite3 + console.ndjson 解析,纯函数库 |
| `scripts/smoke-packaged-preflight.test.mjs` | vitest 单测,覆盖 6 类必选 + preflight 各路径 |
| `docs/R2_fix2a_验收脚本自给自足与强清场报告.md` | 本轮报告(全文据实纠正) |

### 修改

| 文件 | 改动 |
|------|------|
| `scripts/smoke-packaged.mjs` | (1) 自建 `output/playwright/r2-fix2/<run_id>/` 证据目录 + 写 `.smoke-owner.json`;(2) `run_id` 写入 App 环境;(3) `snapshotFormalUserData` 改用 better-sqlite3;(4) `assertNoLeftovers` 失败 throw + 改 exit code;(5) `cleanupAll` 返回 `{leaks, failed}`;(6) main() finally 据此把 exitCode 升级为 `CLEANUP_FAIL=14`;(7) CLI flag:`--skip-build` / `--cleanup-stale` / `--clean-evidence`;(8) 命令拆分为 `smoke:cold`(冷构建验收,前置)+ `smoke:packaged`(常规) |
| `electron/main/main.js` | (1) 钩子读 `QINGYU_SMOKE_RUN_ID`,写 marker/PNG/JSON 时含 run_id;(2) 新增 `console-message` 监听,error 级 append 到 `console.ndjson`(每行一个 JSON 对象);(3) `renderer.json.console_error_count` 统计 |
| `package.json` | 新增 `smoke:cold` script:`rm -rf dist-electron/mac-arm64 && npm run smoke:packaged` |
| `docs/R2_fix2_验收脚本可靠性报告.md` | 全文据实纠正(原 line 142-143 误述"两次 EXIT=0"实际是"默认 EXIT=5 + 显式证据目录 EXIT=0");末尾追加"R2-fix2a 补遗" |

### 不动

- `af83a91` / `ec5515d` 历史
- 数字人 / TTS / 合成 / HeyGen / 抖音解析业务
- 任何用户未提交的 9 个改动文件

## 3. 详细设计

### 3.1 run_id 与 evidence 目录(U1、问题 4、5)

**run_id 生成**(`scripts/smoke-packaged-preflight.mjs`):
```js
import { randomBytes } from 'node:crypto'
export function generateRunId() {
  const ts = Math.floor(Date.now() / 1000).toString(36)
  const rand = randomBytes(6).toString('hex')
  return `${ts}-${rand}`  // 例: lx9z4k7e-3f8a1c9b2d4e
}
```

**evidence 目录布局**:
```
<projectRoot>/output/playwright/r2-fix2/<run_id>/
├── .smoke-owner.json      { run_id, pid, created_at, command, argv }
├── app-loaded.marker      { status: 'ok'|'failed', run_id, when }
├── app-home.png           1400×900 capturePage PNG
├── renderer.json          { status, run_id, did_finish_load, url, title, width, height, png_bytes, dom_children, console_error_count }
└── console.ndjson         每行一个 { run_id, level, message, line, source, when }
```

**默认保留行为(U1)**:smoke 跑完默认 **不删** evidence 目录;显式 `--clean-evidence` 才删(整目录 rm)。

**owner marker**:
```js
import { writeFileSync } from 'node:fs'
export function writeOwnerMarker(dir, { runId, pid, command, argv }) {
  const marker = {
    run_id: runId,
    pid,                  // 创建时 smoke 的 process.pid
    created_at: new Date().toISOString(),
    command,              // 'npm run smoke:packaged'
    argv,                 // process.argv 摘要(不含 env / 全路径)
  }
  writeFileSync(path.join(dir, '.smoke-owner.json'),
    JSON.stringify(marker, null, 2))
  return marker
}
```

### 3.2 better-sqlite3 读取 jobs.db(问题 8)

```js
import Database from 'better-sqlite3'
import fs from 'node:fs'

export function readJobsCount(jobsDbPath) {
  if (!fs.existsSync(jobsDbPath)) {
    return { exists: false, count: null }
  }
  let db
  try {
    db = new Database(jobsDbPath, { readonly: true, fileMustExist: true })
  } catch (e) {
    throw new SmokeStageError(EXIT.USERDATA_LEAK,
      `better-sqlite3 打开 ${jobsDbPath} 失败: ${e.message}`)
  }
  try {
    const row = db.prepare('SELECT COUNT(*) AS c FROM jobs').get()
    if (!row || typeof row.c !== 'number') {
      throw new SmokeStageError(EXIT.USERDATA_LEAK,
        `${jobsDbPath} 的 jobs 表 COUNT(*) 返回 ${JSON.stringify(row)}`)
    }
    return { exists: true, count: row.c }
  } finally {
    try { db.close() } catch {}
  }
}

export function snapshotJobsDb(jobsDbPath) {
  if (!fs.existsSync(jobsDbPath)) {
    return { exists: false, count: null, mtime: null, size: null }
  }
  const stat = fs.statSync(jobsDbPath)
  return { ...readJobsCount(jobsDbPath), mtime: stat.mtimeMs, size: stat.size }
}
```

smoke 端所有 `execSync('sqlite3 ...')` shell 调用删除。

### 3.3 console.ndjson 解析(问题 7、U4)

**main.js 写入**:
```js
const consoleNdjsonPath = path.join(dir, 'console.ndjson')
win.webContents.on('console-message', (e, level, message, line, source) => {
  // level: 0=verbose 1=info 2=warning 3=error
  const entry = {
    run_id: runId,
    level,          // 0/1/2/3
    message,
    line,
    source,
    when: new Date().toISOString(),
  }
  try { fs.appendFileSync(consoleNdjsonPath, JSON.stringify(entry) + '\n') } catch {}
})
```

**smoke 端解析**(`scripts/smoke-packaged-preflight.mjs`):
```js
import { createReadStream } from 'node:fs'
import { createInterface } from 'node:readline'

export async function parseConsoleNdjson(filePath) {
  const entries = []
  const stream = createReadStream(filePath, { encoding: 'utf-8' })
  const rl = createInterface({ input: stream, crlfDelay: Infinity })
  let lineNum = 0
  for await (const line of rl) {
    lineNum++
    const trimmed = line.trim()
    if (!trimmed) continue
    try {
      entries.push(JSON.parse(trimmed))
    } catch (e) {
      throw new SmokeStageError(EXIT.FATAL,
        `console.ndjson line ${lineNum} 解析失败: ${e.message}\n  raw: ${trimmed.slice(0, 200)}`)
    }
  }
  return entries
}

const CONSOLE_ERROR_ALLOWLIST = [
  /^Download the React DevTools/i,
  /^Vue Devtools/i,
  /^\[HMR\]/,                  // Vite HMR 提示(正式 build 不应出现,smoke 也不应)
  /^Failed to load resource.*favicon/i,
]

export function checkConsoleErrors(entries, allowlist = CONSOLE_ERROR_ALLOWLIST) {
  const errors = entries.filter(e => e.level === 3)
  const blocking = errors.filter(e => !allowlist.some(rx => rx.test(e.message)))
  return { total: errors.length, blocking }
}
```

**smoke 验证**:
```js
const consoleEntries = await parseConsoleNdjson(path.join(evidenceDir, 'console.ndjson'))
const { total, blocking } = checkConsoleErrors(consoleEntries)
if (blocking.length > 0) {
  throw new SmokeStageError(EXIT.NO_WINDOW,
    `console.ndjson 有 ${blocking.length} 条非白名单 error:\n` +
    blocking.map(e => `  - ${e.message.slice(0, 100)}`).join('\n'))
}
```

### 3.4 ownership marker + cleanup-stale 三重验证(U2、U9)

**三重验证逻辑**(`scripts/smoke-packaged-preflight.mjs`):
```js
import { existsSync, readFileSync, rmSync } from 'node:fs'

export const MIN_STALE_AGE_MS = 60 * 60 * 1000  // 1 小时

/**
 * U9 严格 marker 验证:必须同时含 run_id / pid / created_at 三字段
 * 且类型正确(string/number/ISO string)。任一缺失或类型错 → invalid。
 */
export function readOwnerMarker(dir) {
  const p = path.join(dir, '.smoke-owner.json')
  if (!existsSync(p)) return { valid: false, reason: 'no_marker' }
  let marker
  try {
    marker = JSON.parse(readFileSync(p, 'utf-8'))
  } catch (e) {
    return { valid: false, reason: `parse_fail: ${e.message}` }
  }
  // U9:严格三字段验证
  if (typeof marker.run_id !== 'string' || !marker.run_id) {
    return { valid: false, reason: 'missing_or_invalid_run_id' }
  }
  if (typeof marker.pid !== 'number' || !Number.isInteger(marker.pid) || marker.pid <= 0) {
    return { valid: false, reason: 'missing_or_invalid_pid' }
  }
  if (typeof marker.created_at !== 'string' || !marker.created_at) {
    return { valid: false, reason: 'missing_or_invalid_created_at' }
  }
  if (Number.isNaN(new Date(marker.created_at).getTime())) {
    return { valid: false, reason: 'invalid_created_at_format' }
  }
  return { valid: true, marker }
}

/**
 * U9:PID 存活检测统一用 Node process.kill(pid, 0)
 * 禁止 execSync('kill -0 ...') 或 ps -p 等 shell 拼命令
 * 返回: alive=true / alive=false / unknown(error)
 */
export function isOwnerPidAlive(pid) {
  try {
    process.kill(pid, 0)  // signal 0 = probe existence
    return { alive: true }
  } catch (e) {
    if (e.code === 'ESRCH') return { alive: false }
    if (e.code === 'EPERM') return { alive: true }  // 进程存在但无权限,认为活着
    return { alive: false, error: e.message, code: e.code }
  }
}

/**
 * 给定一组候选 dir,返回 { safe: [], skipped: [], failures: [] }
 *  - safe: 通过 ownership + age + owner-pid-dead 三重验证
 *  - skipped: 不通过验证(报告但不删)
 *  - failures: 想删但删失败
 */
export function classifyStaleDirs(dirs, { minAgeMs = MIN_STALE_AGE_MS, now = Date.now() } = {}) {
  const safe = []
  const skipped = []
  for (const dir of dirs) {
    const markerRes = readOwnerMarker(dir)
    if (!markerRes.valid) {
      skipped.push({ dir, reason: markerRes.reason })
      continue
    }
    const age = now - new Date(markerRes.marker.created_at).getTime()
    if (age < minAgeMs) {
      skipped.push({ dir, reason: `too_young (${Math.round(age / 60000)}min < ${Math.round(minAgeMs / 60000)}min)` })
      continue
    }
    const aliveRes = isOwnerPidAlive(markerRes.marker.pid)
    if (aliveRes.alive) {
      skipped.push({ dir, reason: `owner_pid_alive (pid=${markerRes.marker.pid}${aliveRes.error ? `, err=${aliveRes.error}` : ''})` })
      continue
    }
    safe.push(dir)
  }
  return { safe, skipped }
}

export function removeSafeStaleDirs(safe) {
  const removed = []
  const failures = []
  for (const dir of safe) {
    try { rmSync(dir, { recursive: true, force: true }); removed.push(dir) }
    catch (e) { failures.push({ dir, error: e.message }) }
  }
  return { removed, failures }
}
```

**smoke 集成 `--cleanup-stale`**:
```js
if (args.cleanupStale) {
  const candidates = await detectStaleTmpdirs({ pattern: 'qingyu-r2fix1-' })
  const { safe, skipped } = classifyStaleDirs(candidates.found)
  console.warn(`[cleanup-stale] 候选 ${candidates.found.length} → safe ${safe.length} / skipped ${skipped.length}`)
  for (const s of skipped) console.warn(`  跳过 ${s.dir}: ${s.reason}`)
  const { removed, failures } = removeSafeStaleDirs(safe)
  console.log(`[cleanup-stale] 已删 ${removed.length}`)
  if (failures.length > 0) {
    // 任务书 line 39 标准:失败返回非 0
    console.error(`[cleanup-stale] ✗ ${failures.length} 个删除失败:`)
    for (const f of failures) console.error(`  ${f.dir}: ${f.error}`)
    process.exit(EXIT.CLEANUP_FAIL)
  }
}
```

**禁止**:默认不根据历史 PID 杀进程;`--cleanup-stale` 只清验证过的 tmpdir(进程依旧不动)。

### 3.5 cleanupAll 分 userData / evidence + assertNoLeftovers 只杀 ownedPids(问题 3、U7、U8)

```js
async function cleanupAll(ctx, args, runId) {
  const result = { leaks: [], failed: [], cleanedTmpdirs: [], cleanedEvidence: [] }

  // 1) proc3 → proc2 → proc 顺序 SIGTERM,3s 后 SIGKILL
  const procs = [ctx.proc3, ctx.proc2, ctx.proc].filter(Boolean)
  for (const p of procs) { try { p.kill('SIGTERM') } catch {} }
  await new Promise(r => setTimeout(r, 3000))
  for (const p of procs) { try { p.kill('SIGKILL') } catch {} }

  // 2) foreignServer close(本轮 ctx 拥有)
  if (ctx.foreignServer) {
    try { await new Promise(r => ctx.foreignServer.close(() => r())) } catch {}
    ctx.foreignServer = null
  }

  // 3) U7 userData 清理:本轮 ctx 记录的 normal/foreign/second 三类 tmpdir
  //    默认删(临时数据);仅当 --keep 才保留
  if (!args.keep) {
    const userDataDirs = [ctx.userData, ctx.userData2, ctx.userData3].filter(Boolean)
    const rmRes = await removeRecordedTmpdirs(userDataDirs)
    result.cleanedTmpdirs = rmRes.removed
    for (const f of rmRes.failed) result.failed.push({ kind: 'userdata_tmpdir', ...f })
  } else {
    for (const d of [ctx.userData, ctx.userData2, ctx.userData3].filter(Boolean)) {
      console.log(`[smoke] --keep: 保留 userData ${d}`)
    }
  }

  // 4) U7 evidence 清理:与 userData 完全独立
  //    默认留;仅当 --clean-evidence 才删
  if (args.cleanEvidence) {
    if (ctx.evidenceDir) {
      const rmRes = await removeRecordedTmpdirs([ctx.evidenceDir])
      result.cleanedEvidence = rmRes.removed
      for (const f of rmRes.failed) result.failed.push({ kind: 'evidence_dir', ...f })
    }
  } else if (ctx.evidenceDir) {
    console.log(`[smoke] evidence 保留: ${ctx.evidenceDir}`)
  }

  // 5) U8 assertNoLeftovers:15888 LISTEN 只报告,ownedPids 才 SIGKILL
  const leftovers = await assertNoLeftovers(ctx.ownedPids, args.port, runId)
  result.leaks = leftovers.leaks

  return result
}

/**
 * U8 assertNoLeftovers 重写:
 * - 15888 LISTEN 上的 PID:只报告(可能是用户自己的服务),**禁止 SIGKILL**
 * - ownedPids(本轮 ctx 记录的 PID:proc / proc2 / proc3 / pythonRuntime / foreignServer):
 *   还活着的 SIGKILL(我们 own 的,放心杀)
 * - 返回 { leaks: [{kind, ...}] },port 残留也是 leak,但不 SIGKILL
 */
async function assertNoLeftovers(ownedPids, port, runId) {
  const leaks = []

  // 15888 LISTEN 探测:只用 Node net,禁 execSync('lsof ...')
  // 因为 lsof 拼命令风险;Node net.createConnection + timeout 即可
  const busy = await isPortBusy(port, 300)
  if (busy) {
    // U8 关键:不杀,只报告
    const foreignPids = await getPortListenerPids(port)  // 仅用于报告
    leaks.push({ kind: 'foreign_listener', port, foreign_pids: foreignPids, action: 'reported_only' })
  }

  // ownedPids 检测 + SIGKILL(我们 own 的)
  for (const pid of ownedPids) {
    const alive = isOwnerPidAlive(pid)
    if (alive.alive) {
      try { process.kill(pid, 'SIGKILL') } catch {}
      leaks.push({ kind: 'owned_pid_leak', pid, runId, action: 'sigkilled' })
    }
  }
  return { leaks }
}

// U9:Node net 探测端口,完全不用 shell
async function isPortBusy(port, timeoutMs = 300) {
  return new Promise((resolve) => {
    const socket = net.createConnection({ port, host: '127.0.0.1' })
    let done = false
    const finish = (v) => { if (!done) { done = true; try { socket.destroy() } catch {} resolve(v) } }
    socket.setTimeout(timeoutMs)
    socket.once('connect', () => finish(true))
    socket.once('error', () => finish(false))
    socket.once('timeout', () => finish(false))
  })
}

// 报告用:尝试从 /proc 或用 lsof 拿 LISTEN PID(仅报告,不杀)
// Node 没有原生的"port → PID"API;若必须拿 PID 仍可用 execSync 但仅 lsof
async function getPortListenerPids(port) {
  // 失败静默返回 [];这只用于错误报告,不需要精确
  try {
    const out = execSync(`lsof -nP -iTCP:${port} -sTCP:LISTEN -F p 2>/dev/null`, { encoding: 'utf-8' })
    return out.split('\n').filter(l => /^p\d+$/.test(l.trim())).map(l => parseInt(l.slice(1), 10))
  } catch { return [] }
}
```

**main() finally**:
```js
async function main() {
  let exitCode = EXIT.OK
  try {
    exitCode = await runSmokeStages(ctx, args)
  } catch (e) {
    if (e instanceof SmokeStageError) exitCode = e.code
    else exitCode = EXIT.FATAL
    console.error(`[smoke] ${e.message}`)
  } finally {
    const cleanupRes = await cleanupAll(ctx, args, runId)
    if (cleanupRes.leaks.length > 0) {
      console.error(`[smoke] ✗ 清场断言未通过(残留):`)
      for (const l of cleanupRes.leaks) console.error(`        ${JSON.stringify(l)}`)
      // U8:port 残留 / owned PID 残留 → 都是 CLEANUP_FAIL
      if (exitCode === EXIT.OK) exitCode = EXIT.CLEANUP_FAIL
    }
    if (cleanupRes.failed.length > 0) {
      console.error(`[smoke] ✗ finally 清理失败:`)
      for (const f of cleanupRes.failed) console.error(`        ${f.kind}: ${JSON.stringify(f)}`)
      if (exitCode === EXIT.OK) exitCode = EXIT.CLEANUP_FAIL
    }
  }
  process.exit(exitCode)
}
```

### 3.6 PreflightError 独立错误类型(U10)

**preflight lib 不依赖 smoke 主脚本**;抛自己的错误类,由主脚本统一转换。

```js
// scripts/smoke-packaged-preflight.mjs

/**
 * U10:preflight 独立错误类
 *  - code: 'APP_NOT_FOUND' | 'BUILD_FAILED' | 'PORT_BUSY' |
 *         'STALE_CLEANUP_FAIL' | 'MARKER_INVALID' | 'JOBS_READ_FAIL'
 *  - reason: 人类可读短描述
 *  - details: 附加上下文(对象)
 */
export class PreflightError extends Error {
  constructor(code, reason, details = {}) {
    super(`${code}: ${reason}`)
    this.name = 'PreflightError'
    this.code = code
    this.reason = reason
    this.details = details
  }
}

/**
 * 各 preflight 函数抛 PreflightError(不抛 SmokeStageError)
 * preflightBuildIfNeeded / detectForeignListener / classifyStaleDirs / readJobsCount
 * 任一抛 → 主脚本 main() catch 后映射到对应 SmokeStageError
 */

// 映射表(主脚本):
const PREFLIGHT_TO_SMOKE = {
  APP_NOT_FOUND: EXIT.APP_NOT_FOUND,
  BUILD_FAILED: 1,                  // build 失败用 FATAL(99)? → 1 更直接
  PORT_BUSY: EXIT.PORT_BUSY,
  STALE_CLEANUP_FAIL: EXIT.CLEANUP_FAIL,
  MARKER_INVALID: EXIT.CLEANUP_FAIL,
  JOBS_READ_FAIL: EXIT.USERDATA_LEAK,
}

function convertPreflightError(e) {
  if (!(e instanceof PreflightError)) throw e
  const code = PREFLIGHT_TO_SMOKE[e.code] ?? EXIT.FATAL
  return new SmokeStageError(code, `[preflight] ${e.reason}`, e.details)
}
```

**main.js 钩子启动时创建空 console.ndjson**(U10):
```js
function _installSmokeEvidenceHook(win) {
  const dir = process.env.QINGYU_SMOKE_EVIDENCE_DIR
  const runId = process.env.QINGYU_SMOKE_RUN_ID
  if (!dir || !win) return
  if (!runId) {
    console.error('[Init] smoke 钩子启用但 QINGYU_SMOKE_RUN_ID 缺失,挂监听但不写 marker')
    return
  }
  try { fs.mkdirSync(dir, { recursive: true }) } catch {}
  // U10:立即创建 0 字节 console.ndjson,smoke 检测文件存在即视为钩子生效
  try {
    fs.writeFileSync(path.join(dir, 'console.ndjson'), '')
  } catch (e) {
    console.error(`[Init] 创建空 console.ndjson 失败: ${e.message}`)
  }
  // ... 后续监听与之前相同
}
```

### 3.7 退出码

| 常量 | 值 | 语义 |
|------|----|------|
| `OK` | 0 | 16 步全过 + finally 干净 + evidence 默认保留 |
| `APP_NOT_FOUND` | 1 | `--skip-build` + .app 缺失(U11 修正) |
| `PORT_BUSY` | 2 | 启动时 15888 已被占(只报告不杀) |
| `HEALTH_FAIL` | 3 | /health 签名不符 |
| `NO_WINDOW` | 5 | Renderer 标记缺失 / console 阻断 / capturePage 失败 |
| `SUBPROC_LEAK` | 11 | §2.12 等 Python 子进程未退 |
| `FOREIGN_BYPASS` | 12 | 陌生端口被 App 接管 |
| `USERDATA_LEAK` | 13 | 正式 userData 被污染 / better-sqlite3 读 jobs 失败 |
| `CLEANUP_FAIL` | 14 | finally 残留 / cleanup-stale 删失败 / evidence 删失败 / port 残留(只报告) |
| `FATAL` | 99 | 未捕获异常 / preflight 不可映射错误 |

### 3.8 CLI flag 总览(U7、U11)

| flag | 默认 | 影响 userData | 影响 evidence | 行为 |
|------|------|---------------|---------------|------|
| `--skip-build` | false | - | - | 不自动 build:desktop;若 .app 缺失 → `APP_NOT_FOUND=1`(U11) |
| `--cleanup-stale` | false | - | - | 启动时清理 stale tmpdir(三重验证后) |
| `--clean-evidence` | false | - | **删** | finally 删本轮 evidence;不传则默认留(U7) |
| `--keep` | false | **删** → 改为保留 | - | finally **不删** userData;不传则默认删(U7) |

**重要**:`--clean-evidence` 与 `--keep` 互不影响,各管各的资源。

## 4. vitest 必选覆盖(U3、问题 6)

测试文件:
- `scripts/smoke-packaged-preflight.test.mjs`(新,目标 18+ 条)
- 现有 4 个 vitest 文件不动

### 任务书 §3 + 用户增补 6 类必选(全部 P0,缺一不可)

| # | 类别 | 用例 | 必选 |
|---|------|------|------|
| 1 | **PID 误匹配** | `locatePythonListener: 父 shell 含 'qingyu-python-service' 不误判` | ✅ |
| 2 | **PID 三签校验** | `locatePythonListener: 接受真实 LISTEN + 正确 PPID + App 路径;拒绝其它` | ✅ |
| 3 | **run_id 唯一性** | `generateRunId: 100 次调用 ID 全不同 + 格式正确` | ✅ |
| 4 | **run_id 旧 evidence 拒绝**(U11) | `waitForRenderer: 复用旧 evidence 目录(里面有 prev-run marker),smoke 自动用新 run_id 启动 → 读到旧 marker.run_id 不匹配 → throw NO_WINDOW` | ✅ |
| 5 | **jobs.db=30 读取** | `readJobsCount: jobs.db=30 时返回 30(better-sqlite3)` | ✅ |
| 6 | **jobs 计数变化失败** | `readJobsCount: jobs.db 写入第二条后 snapshot diff 抛错` | ✅ |
| 7 | **jobs SQL 不可读失败** | `readJobsCount: 损坏 jobs.db → throw USERDATA_LEAK` | ✅ |
| 8 | **Renderer marker 缺失** | `waitForRenderer: 15s 内 marker 不出现 → throw NO_WINDOW` | ✅ |
| 9 | **Renderer 全白失败** | `checkPngNotBlank: 1000 像素全白 PNG → throw` | ✅ |
| 10 | **故障注入清场** | `cleanupAll: FAIL_AFTER=health 模拟 → procs + port + tmpdir 干净` | ✅ |
| 11 | **临时目录保留/删除**(U7) | `removeRecordedTmpdirs: userData 默认删(--keep 才留);evidence 默认留(--clean-evidence 才删)` | ✅ |
| 12 | **PID 拒杀**(U9) | `isOwnerPidAlive: 用 process.kill(pid, 0);不使用 execSync('kill -0')` | ✅ |
| 13 | **年龄过滤** | `classifyStaleDirs: 年龄 < 1h → skipped` | ✅ |
| 14 | **marker 严格验证**(U9) | `readOwnerMarker: marker 缺 run_id / pid / created_at 任一字段 → invalid;类型错也 invalid` | ✅ |
| 15 | **better-sqlite3 不存在** | `readJobsCount: jobs.db 不存在 → exists=false count=null` | ✅ |
| 16 | **console.ndjson 解析** | `parseConsoleNdjson: 多行 / 损坏行 → 抛错行号` | ✅ |
| 17 | **console 白名单** | `checkConsoleErrors: 白名单外 → blocking` | ✅ |
| 18 | **冷构建入口** | `package.json scripts.smoke:cold: rm + build + smoke` | ✅(集成) |
| 19 | **assertNoLeftovers 只杀 ownedPids**(U8) | `assertNoLeftovers: port 有 foreign listener → leak 报告但 SIGKILL=0;ownedPid 还活 → SIGKILL=1` | ✅ |
| 20 | **PreflightError 转换**(U10) | `convertPreflightError: PreflightError(APP_NOT_FOUND) → SmokeStageError(APP_NOT_FOUND=1)` | ✅ |
| 21 | **空 console.ndjson**(U10) | `main.js 钩子启用 → 0 字节 console.ndjson 立即创建;smoke 检测文件存在即视为钩子生效` | ✅ |
| 22 | **--skip-build 退出码**(U11) | `smoke --skip-build + .app 缺失 → exitCode=APP_NOT_FOUND=1(不是 PORT_BUSY=2)` | ✅ |

**集成测试**(可选,放 `scripts/smoke-packaged.integration.test.mjs`):
- `npm run smoke:cold` 完整跑通(冷构建 + 16 步)
- `FAIL_AFTER=health` 模拟 → exitCode=99 且残留 0

## 5. 验收(对应任务书 line 39 4 项硬标准 + 6 项用户增补,U6 冷构建前置)

### 5.1 冷构建前置(U6):任何 packaged smoke 之前必跑

| # | 命令 | 期望 | 对应 |
|---|------|------|------|
| 0a | `rm -rf dist-electron/mac-arm64 && npm run smoke:cold` | **EXIT=0**(自动 build + 16 步) | U6 |
| 0b | `lsof -nP -iTCP:15888 -sTCP:LISTEN`(0a 后) | 空 | - |

### 5.2 主验收(任务书 line 39 4 项硬标准)

| # | 命令 | 期望 | 对应 |
|---|------|------|------|
| 1 | `git diff --check` | 干净 | - |
| 2 | `npm test`(77 + 22) | **99/99 通过** | 问题 6 + U3 |
| 3 | `pytest -q` | 34/34 | - |
| 4 | `npm run smoke:packaged`(默认无 env,U1 保留 evidence,U7 userData 默认删) | **EXIT=0**;`output/playwright/r2-fix2/<run_id>/` 保留 4 个证据文件;userData 已删 | 问题 1、4、5、U7 |
| 5 | `zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'` | **EXIT=0** | 问题 2 |
| 6 | `QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged` | **EXIT=99**,15888 空,无残留(本轮 evidence 默认保留,userData 已删) | 问题 3、U7 |
| 7 | 复用旧 evidence 目录(U11:具体场景) | 旧 marker.run_id 不匹配 → throw NO_WINDOW → EXIT=5 | 问题 4、U11 |

### 5.3 扩展验收(U2、U1、U6、U7、U8、U10、U11、问题 7、8)

| # | 命令 | 期望 | 对应 |
|---|------|------|------|
| 8 | `npm run smoke:packaged -- --cleanup-stale`(有 stale tmpdir) | safe 通过三重验证后删;skipped 报告;failures → EXIT=CLEANUP_FAIL | U2 |
| 9 | `npm run smoke:packaged -- --clean-evidence`(无 --keep) | finally 删本轮 evidence;userData 仍默认删 | U7 |
| 10 | `npm run smoke:packaged -- --keep`(无 --clean-evidence) | finally 保留 userData;evidence 默认留(两条 flag 互不影响) | U7 |
| 11 | `npm run smoke:packaged -- --skip-build`(dist-electron 缺失) | **EXIT=APP_NOT_FOUND=1**(U11,不是 PORT_BUSY=2),明确报告 .app 缺失 | 自给自足、U11 |
| 12 | `npm run smoke:packaged`(残留 tmpdir,无 flag) | EXIT=0 + 只报告不删 | 安全预检 |
| 13 | 故意破坏 finally(proc 不退) | EXIT=CLEANUP_FAIL(14) | 问题 3 |
| 14 | 15888 已被陌生服务占时跑 smoke | 只报告(不 SIGKILL),EXIT=CLEANUP_FAIL(14) | U8 |
| 15 | 验证 `console.ndjson` 存在 + 含 error 条目时阻断 | smoke 失败 | 问题 7、U4 |
| 16 | 验证 console.ndjson 为 0 字节(钩子启用立即创建) | 文件存在且 size=0 | U10 |
| 17 | `lsof -nP -iTCP:15888`(三次 smoke 后) | 空 | 任务书 line 4 |
| 18 | `ps ... grep 宝哥/qingyu`(三次后) | 空 | 任务书 line 4 |
| 19 | `SELECT COUNT(*) FROM jobs` 三次前后 | 30 → 30 | 任务书 line 4 |
| 20 | `output/playwright/r2-fix2/<run_id>/` 4 文件齐 | marker/PNG/JSON/console.ndjson | 问题 5 |

## 6. 报告要求(U5、任务书 line 14、39)

**R2-fix2 报告全文据实纠正**:
- 不保留原 line 142-143 误述"两次 EXIT=0"
- 原报告默认命令实际是 `EXIT=5`(因 `QINGYU_SMOKE_EVIDENCE_DIR 未设置`)
- 真实历史:R2-fix2 实际只跑通过"显式设置 evidence 目录"那一次;默认命令从未通过
- 报告以本轮 R2-fix2a 实测为准重写,不保留 R2-fix2 报告任何错误结论

**R2-fix2a 报告**(新文件):
- §1 写 R2-fix2a 实际做了什么(对应 8 项 + 6 项修订)
- §2 列 5.1 + 5.2 + 5.3 全部 17 项验收的实测结果
- §3 写本轮全部 18 条 vitest 用例名 + 通过情况
- §4 写 3 项独立结论:打包产品主链路 / 自动验收脚本 / 资源真实性
- §5 写 R3 待办(资源真实性 + 其它)

## 7. 提交纪律

- commit message 锁定:`R2 fix2a: make packaged smoke self-contained and enforce cleanup`
- 不 amend `af83a91` / `ec5515d`
- 不提交 `.app` / DMG / `.build` / 临时目录 / 数据库 / 日志
- 不动用户 9 个未提交改动文件
- 文件列表:
  1. `scripts/smoke-packaged.mjs`
  2. `scripts/smoke-packaged-preflight.mjs`(新)
  3. `scripts/smoke-packaged-preflight.test.mjs`(新)
  4. `electron/main/main.js`(只动钩子 + console-message + run_id)
  5. `package.json`(加 `smoke:cold` script)
  6. `docs/R2_fix2_验收脚本可靠性报告.md`(全文据实纠正)
  7. `docs/R2_fix2a_验收脚本自给自足与强清场报告.md`(新)
  8. `docs/superpowers/specs/2026-07-12-r2-fix2a-smoke-preflight-design.md`(本 spec,已 commit)
  9. `docs/superpowers/plans/2026-07-12-r2-fix2a-smoke-preflight.md`(后续写)
- 严禁 commit message 包含 "complete"

## 8. 风险与缓解

| 风险 | 缓解 |
|------|------|
| 冷构建耗时长 + 磁盘紧 | 默认 `smoke:packaged` 不重 build;`smoke:cold` 是显式 opt-in(用于 CI/复验) |
| cleanup-stale 误删用户 tmpdir | 三重验证(ownership marker + age + owner-PID-dead)任一不通过 → 跳过 |
| evidence 目录累积占盘 | 默认保留,但 `--clean-evidence` 显式 opt-in;提供 `npm run smoke:clean-stale` |
| better-sqlite3 native binding | 项目已装;若失败 throw 清晰错误 |
| run_id 冲突 | 48 位熵,实际不会冲突;测试覆盖 |
| console.ndjson 行损坏 | 解析失败 throw FATAL,行号定位 |
| finally 残留 | CLEANUP_FAIL=14 让 CI 红,不静默 |
| vitest mock 假通过 | 注入依赖而非 mock;preflight 用真实 tmpdir / 真实 Node http server |

## 9. 不在范围(YAGNI)

- 不写 `--report`(JSON 报告)
- 不写 `--retry-on-fail`
- 不改 PID 校验策略(R2-fix2 lsof + 三签校验已正确)
- 不改 PNG 5-filter 解码(R2-fix2 已正确)
- 不动 jobs.db 真路径(R2-fix2 已正确)
- 不动 fail-fast 链路(R2-fix2 已正确)
- 不接 webhook / Slack 通知
- 不写 spec 之外的额外文档(plan 由后续步骤写)