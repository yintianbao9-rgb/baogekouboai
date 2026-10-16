# R2-fix2 验收脚本可靠性 — 设计

> 设计日期:2026-07-12
> 起点 commit:`af83a91 R2 fix1: truthful packaged smoke + ffmpeg path contract + temp userData isolation`
> 任务书:`docs/ClaudeCode整改任务书_R2_fix2_验收脚本可靠性.md`
> 落地思路:**Approach A — 最小合规**(用户在 brainstorming 中选定;不拆 lib、不加 vitest 测试文件,严格 §0 改动面)
> 落地范围:**2 文件改动 + 1 报告新建**

---

## 0. 范围红线(对齐任务书 §0)

### 0.1 改动面

| 文件 | 类型 | 行数估计 |
|---|---|---|
| `scripts/smoke-packaged.mjs` | 重写主流程 | 657 → ~720 行 |
| `electron/main/main.js` | 新增 `_installSmokeEvidenceHook()` + 1 行调用 | +60 行 |
| `docs/R2_fix2_验收脚本可靠性报告.md` | 新建报告 | ~250 行 |
| `docs/R2_fix1_打包启动与真E2E报告.md` | 末尾追加"R2-fix2 补遗"段 | +10 行 |

### 0.2 严格不动

- 用户未提交脏文件:`electron/main/preload.js`、`src/assets/global.css`、`src/router/index.js`、`src/views/{Settings,VideoCompose,VoiceClone}.vue`、`python-service/modules/{asrModule,humanModule,voiceCloneModule}.py`
- 业务文件:`python-service/modules/{videoComposeModule,videoParserModule}.py`(R2-fix1 已含用户改动,本轮不动)
- `af83a91` 历史 commit
- 任何数字人、TTS、合成、抖音解析和业务页面
- `.git`、`af83a91`、`af83a91` 之外的 git 操作命令
- `python-service/requirements*.txt`、`runtimePaths.js`、`package.json` scripts 段

### 0.3 不引入

- ❌ 不拆 lib(避免引入 `scripts/smoke-packaged-lib.mjs` 新文件)
- ❌ 不加 vitest 测试文件(任务书 §3 测试对应已用 smoke 整体覆盖;新增测试文件 → 超出 A 范围)
- ❌ 不动 `runtimePaths.js` 或现有 IPC
- ❌ 不动 `package.json` 的 scripts / dependencies / devDependencies / build 字段
- ❌ 不调用 `git reset` / `git checkout --` / `git clean` / `git add .`
- ❌ 不调用全局 `pkill`
- ❌ 不调用真实 API / 下载模型 / 写正式数据库

---

## 1. P0-1 — Python PID 精确识别(lsof + 三签)

### 1.1 替换位置

`scripts/smoke-packaged.mjs` 中的 `assertPythonInApp()` 函数体(原文件第 200-233 行;本轮重写后行号会变,定位以函数名为准)。

### 1.2 核心算法

```
1. execSync(`lsof -nP -iTCP:15888 -sTCP:LISTEN -F p`) → 解析出 LISTEN PID 集合
2. 对每个 PID 调 ps -p <pid> -o pid=,ppid=,comm=,args= 拿 PPID + command
3. 校验三签(全部必须满足才 ok):
   a. PID ∈ LISTEN 集合(端口 15888 真实 owner)
   b. PPID === proc.pid(Electron 主进程直属子进程)
   c. command 包含 <appPath>/Contents/Resources/python-runtime/qingyu-python-service
```

### 1.3 错误分支

| 情况 | 错误码 | error 字段 |
|---|---|---|
| 无 LISTEN PID | FATAL | `'端口 15888 无 LISTEN 进程'` |
| LISTEN 但 PPID 不匹配 App | PYTHON_NOT_IN_APP | `'LISTEN PID=<n> PPID=<m> 不是 App 子进程,命令=<前 80 字>'` |
| PPID 匹配但 command 不含 appPath | PYTHON_NOT_IN_APP | `'PID=<n> 命令不含 <appPath>/Contents/Resources/python-runtime'` |

### 1.4 反误判回归(任务书 §2 P0-1 末尾)

```bash
zsh -lc 'echo qingyu-python-service >/dev/null; npm run smoke:packaged'
```

此时 `ps -ef` 全表出现包含 `qingyu-python-service` 的 zsh 行,但 `lsof -sTCP:LISTEN` 只输出 LISTEN PID,zsh 进程不在 LISTEN 集合 → 自动排除,**不需要靠 grep 字符串反匹配**。

### 1.5 main.js 不动

P0-1 修的是 smoke 自己怎么定位 Python,不涉及 main.js 进程结构。

---

## 2. P0-2 — try/finally 统一清场 + FAIL_AFTER 故障注入

### 2.1 改造 1:阶段函数返回结果/抛异常

主流程每个阶段都改成 async 函数:
- 成功 → `return { stage: '<name>', ...result }`
- 失败 → `throw new SmokeStageError(EXIT.X, '<msg>')`

`SmokeStageError` 自定义类:
```js
class SmokeStageError extends Error {
  constructor(code, message) { super(message); this.code = code; this.name = 'SmokeStageError' }
}
```

### 2.2 改造 2:顶层 try/finally

```js
async function main() {
  const ctx = {
    proc: null, proc2: null, proc3: null,
    foreignServer: null,
    userData: null, userData2: null, userData3: null,
  }
  let exitCode = EXIT.OK
  try {
    // ... 原主流程,所有 process.exit(EXIT.X) → throw new SmokeStageError(EXIT.X, ...)
    // ... 所有 spawn 完保存到 ctx.proc / ctx.proc2 / ctx.proc3
    // ... foreignServer.listen 完保存到 ctx.foreignServer
    // ... userData 各 mkdtemp 完保存到 ctx.userData*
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
```

### 2.3 改造 3:cleanupAll(ctx, args) 顺序

1. `proc3` → SIGTERM,等 3s,SIGKILL 兜底
2. `proc2` → 同上
3. `proc` → 同上
4. `foreignServer` → `await new Promise(r => ctx.foreignServer.close(r))`
5. 临时目录清理(见 §5 P1-1)
6. **finally 后断言**:
   - `lsof -nP -iTCP:15888 -sTCP:LISTEN` 必须为空
   - `kill -0 <ctx.proc.pid> / ctx.proc2.pid / ctx.proc3.pid` 必须失败(进程已退出)

### 2.4 改造 4:QINGYU_SMOKE_FAIL_AFTER 故障注入

```js
function checkFailAfter(stage) {
  const target = process.env.QINGYU_SMOKE_FAIL_AFTER
  if (target && target === stage) {
    throw new SmokeStageError(EXIT.FATAL, `QINGYU_SMOKE_FAIL_AFTER=${target} 在阶段 ${stage} 触发`)
  }
}
```

主流程里按位置调用:
- `checkFailAfter('health')` — /health 等待前
- `checkFailAfter('python')` — PID 断言前
- `checkFailAfter('screenshot')` — Renderer marker 等待前
- `checkFailAfter('rewrite')` — rewrite_text 前
- `checkFailAfter('tts')` — synthesize_audio 前
- `checkFailAfter('avatar')` — generate_digital_human_job 前
- `checkFailAfter('compose')` — compose 前
- `checkFailAfter('ffprobe')` — ffprobe 前
- `checkFailAfter('foreign')` — 陌生端口测试前
- `checkFailAfter('userdata')` — 正式 userData 校验前

### 2.5 独立验收

```bash
QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged
test $? -ne 0  # 必须非 0
lsof -nP -iTCP:15888 -sTCP:LISTEN  # 必须为空
```

---

## 3. P0-3 — jobs.db / qingyu.db / python-service.log 三文件快照

### 3.1 替换位置

`scripts/smoke-packaged.mjs` 中的 `snapshotFormalUserData()` 和 `diffFormalUserData()` 两个函数(原文件第 244-287 行;本轮重写后行号会变,以函数名为准)。

### 3.2 snapshotFormalUserData 新形态

```js
{
  jobsDb:   { exists, mtime, size, count },  // count 必须存在(若 jobsDb.exists)
  qingyuDb: { exists, mtime, size },
  log:      { exists, mtime },
}
```

### 3.3 jobs.db SQL 强校验

```js
if (jobs.exists) {
  try {
    const out = execSync(
      `sqlite3 -readonly -separator '|' "${dbPath}" "SELECT COUNT(*) FROM jobs;"`,
      { encoding: 'utf-8' }
    )
    jobs.count = parseInt(out.trim(), 10)
    if (!Number.isFinite(jobs.count)) {
      throw new SmokeStageError(EXIT.FATAL, `jobs.db COUNT(*) 不是数字: "${out.trim()}"`)
    }
  } catch (e) {
    if (e instanceof SmokeStageError) throw e
    throw new SmokeStageError(EXIT.FATAL, `jobs.db 不可读: ${e.message}`)
  }
}
```

### 3.4 diffSnapshots(before, after) issues 列表

- `jobs.db.mtime` 改变 → `'jobs.db mtime: <before> → <after>'`
- `jobs.db.size` 改变 → `'jobs.db size: <before> → <after>'`
- `jobs.db.count` 改变 → `'jobs.db count: <before> → <after>'`(这是禁止的硬指标)
- `qingyu.db.mtime/size` 改变 → 对应条目
- `log.mtime` 改变 → 对应条目

### 3.5 最终打印格式

```
[smoke] 正式 jobs.db: { count: 30, mtime: ..., size: ... }
[smoke] 正式 qingyu.db: { mtime: ..., size: ... }
[smoke] 正式 logs/python-service.log: { mtime: ... }
[smoke] diff: jobs.db count: 30 -> 30 (no change)
```

必须明确显示 `30 -> 30`,禁止再以"无 jobs 表"代替。

### 3.6 独立验收

```bash
sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' 'SELECT COUNT(*) FROM jobs;'  # 必须 30
npm run smoke:packaged  # 必须打印 "jobs.db count: 30 -> 30"
```

---

## 4. P0-4 — Renderer 证据钩子(main.js + smoke)

### 4.1 main.js 新增函数

```js
function _installSmokeEvidenceHook(win) {
  const dir = process.env.QINGYU_SMOKE_EVIDENCE_DIR
  if (!dir || !win) return  // 正式运行直接 return,不挂监听
  try { fs.mkdirSync(dir, { recursive: true }) } catch {}

  const markerPath = path.join(dir, 'app-loaded.marker')
  const pngPath = path.join(dir, 'app-home.png')
  const metaPath = path.join(dir, 'renderer.json')

  const writeFailure = (reason) => {
    const payload = { status: 'failed', reason, when: new Date().toISOString(),
      url: win.webContents.getURL(), title: win.getTitle(),
      width: win.getBounds().width, height: win.getBounds().height }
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
      const meta = { status: 'ok', did_finish_load: true,
        url: win.webContents.getURL(), title: win.getTitle(),
        width: win.getBounds().width, height: win.getBounds().height,
        png_bytes: buf.length, when: new Date().toISOString() }
      fs.writeFileSync(metaPath, JSON.stringify(meta, null, 2))
      fs.writeFileSync(markerPath, JSON.stringify({ status: 'ok' }, null, 2))
      console.log(`[Init] smoke 证据写入 ${dir}`)
    } catch (e) {
      writeFailure(`capturePage 失败: ${e.message}`)
    }
  })
}
```

### 4.2 main.js 调用点

在 `createWindow()` 末尾、`mainWindow.on('closed', ...)` 之前加一行:
```js
_installSmokeEvidenceHook(mainWindow)
```

### 4.3 smoke 替换原 screencapture

#### 4.3.1 阶段名改为 waitForRenderer

```js
const evidenceDir = process.env.QINGYU_SMOKE_EVIDENCE_DIR
if (!evidenceDir) {
  throw new SmokeStageError(EXIT.NO_WINDOW, 'QINGYU_SMOKE_EVIDENCE_DIR 未设置,无法做 Renderer 证据')
}
// 轮询 marker 文件,500ms × 30 = 15s 超时
const deadline = Date.now() + 15000
let marker = null
while (Date.now() < deadline) {
  const mp = path.join(evidenceDir, 'app-loaded.marker')
  if (fs.existsSync(mp)) {
    marker = JSON.parse(fs.readFileSync(mp, 'utf-8'))
    break
  }
  await new Promise(r => setTimeout(r, 500))
}
if (!marker) throw new SmokeStageError(EXIT.NO_WINDOW, '15s 内未出现 app-loaded.marker')
if (marker.status !== 'ok') throw new SmokeStageError(EXIT.NO_WINDOW, `marker.status=${marker.status} reason=${marker.reason || 'n/a'}`)
```

#### 4.3.2 checkPngNotBlank(pngPath)

读取 PNG 字节流(不依赖外部依赖),手工解析 IHDR + 拼接 IDAT + zlib.inflate:
1. 校验 PNG magic `89 50 4E 47 0D 0A 1A 0A`
2. 解析 IHDR 拿 width/height/bit_depth/color_type
3. 遍历 chunks,拼接所有 IDAT 数据
4. `zlib.inflateSync` 解压,得到 raw scanline(每行首字节是 filter type,实际实现可忽略 filter,直接看 RGB)
5. 均匀采样 1000 个像素(不足 1000 时全部采样)
6. 唯一颜色 ≤ 2 → blank,throw `NO_WINDOW`
7. 纯白 / 全透明 / 全黑 任一占采样 95% 以上 → blank,throw `NO_WINDOW`

#### 4.3.3 完全删除 desktop 截屏分支

原 `screencapture -x -o -t png` 命令整段删除,替换为 `capturePage` + `checkPngNotBlank`。

### 4.4 独立验收

```bash
QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-smoke-evidence npm run smoke:packaged
# 必须产出:
ls /tmp/qingyu-smoke-evidence/app-loaded.marker  # 存在
ls /tmp/qingyu-smoke-evidence/app-home.png       # 存在,>10KB
cat /tmp/qingyu-smoke-evidence/renderer.json     # status=ok, png_bytes > 10000
```

---

## 5. P1-1 — finally 内 fsp.rm 替代 setTimeout

### 5.1 替换位置

`scripts/smoke-packaged.mjs` 主流程成功路径末尾的 `setTimeout(..., 30000)` + `process.exit(EXIT.OK)` 段(原文件第 645-651 行;本轮重写后行号会变,以"成功路径末尾"语义定位)。

### 5.2 删除内容

完全删除:
```js
if (!args.keep) {
  setTimeout(() => {
    try { execSync(`rm -rf "${userData}"`, { stdio: 'ignore' }) } catch {}
  }, 30000)
}
process.exit(EXIT.OK)
```

### 5.3 cleanupAll 中新增

```js
const tempDirs = [ctx.userData, ctx.userData2, ctx.userData3].filter(Boolean)
if (args.keep) {
  for (const d of tempDirs) console.log(`[smoke] --keep: 保留临时目录 ${d}`)
} else {
  for (const d of tempDirs) {
    try { await fsp.rm(d, { recursive: true, force: true }) }
    catch (e) { console.warn(`[smoke] 临时目录 ${d} 删除失败: ${e.message}`) }
  }
}
```

### 5.4 规则

- 禁止 shell `rm -rf`,纯 Node `fsp.rm(path, { recursive: true, force: true })`
- `force: true` 容忍目录不存在
- `--keep` 时三个 userData 全部保留并打印绝对路径

### 5.5 独立验收

```bash
# 默认:不残留
ls -d /tmp/qingyu-r2fix1-* 2>/dev/null | wc -l   # 0(配合 -d 避免目录内文件污染行数)

# --keep:保留
node scripts/smoke-packaged.mjs --keep
ls -d /tmp/qingyu-r2fix1-* 2>/dev/null      # 3 个目录
rm -rf /tmp/qingyu-r2fix1-*
```

---

## 6. P1-2 — 报告归属

### 6.1 R2-fix1 报告末尾追加段

在 `docs/R2_fix1_打包启动与真E2E报告.md` 末尾追加:

> ## R2-fix2 补遗
>
> - `af83a91` 已包含 `python-service/modules/videoComposeModule.py` 与 `videoParserModule.py` 既有用户改动(随 R2-fix1 提交一并入库)
> - 本轮 R2-fix2 不再触碰这些业务文件,业务代码保持稳定
> - 后续若再有人引用"用户改动仍未提交"的旧表述,以本段为准

**注**:不修改原 R2-fix1 报告结论、不修改 commit 历史、不动 af83a91 内容。

### 6.2 新建 `docs/R2_fix2_验收脚本可靠性报告.md`

按任务书 §5 模板分三段:

```
## 0. 结论(三段分开,禁止混在一起)
  - 打包产品主链路:通过 / 未通过
  - 自动验收脚本:通过 / 未通过
  - 资源真实性:部分通过(18 个真实素材待 R3)

## 1. 范围与改动文件清单(2 改 + 1 新)

## 2. P0/P1 子项验收表(逐条 ✓ / ✗ + 证据)
  - P0-1 PID 识别 → zsh 包装命令下 smoke exit 0 + PID/PPID/command 日志
  - P0-2 finally 清场 → QINGYU_SMOKE_FAIL_AFTER=health 退出非 0 + lsof 空 + ps grep 空
  - P0-3 jobs.db 快照 → smoke 打印 "jobs.db count: 30 -> 30"
  - P0-4 Renderer 钩子 → app-loaded.marker + app-home.png + renderer.json 三文件 + 非白屏
  - P1-1 临时目录清理 → 默认路径 /tmp 不残留 + --keep 路径保留
  - P1-2 报告归属 → R2-fix1 报告补遗段存在

## 3. 独立验收命令记录(每条命令实际输出)
  - git diff --check
  - npm test(77/77)
  - pytest(34/34)
  - npm run build:renderer
  - npm run build:desktop
  - npm run smoke:packaged(成功)
  - zsh -lc 'echo qingyu-python-service >/dev/null; npm run smoke:packaged'(包装命令)
  - QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged(故障注入,exit 非 0)
  - lsof 15888 三次后空闲
  - jobs.db 30 -> 30
  - sqlite3 验证正式库完整 30

## 4. 未通过项 / 留待 R3
  - 18 个真实素材仍缺失
  - Apple Developer ID 代码签名
  - macOS x64 build
  - 正式 userData jobs 表 sync(本轮已确认 jobs.db 才是正式库)

## 5. 文件统计 + commit 摘要
  - 2 文件改动 + 1 报告新建
  - commit: "R2 fix2: harden packaged smoke verification and cleanup"
  - 不带 "complete"(因 18 素材未到位)
```

### 6.3 commit 信息

任务书 §5 允许:
```
R2 fix2: harden packaged smoke verification and cleanup
```

---

## 7. 独立验收(任务书 §4 命令序列)

```bash
cd /Users/a111/qingyu-clone

# ── 1. 静态 + 单测 ──
git diff --check
npm test                              # 77 vitest
python-service/venv/bin/python -m pytest -q python-service/tests   # 34 pytest

# ── 2. 构建 ──
npm run build:renderer
npm run build:desktop

# ── 3. 成功路径(任务书 §4 主验证) ──
sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' \
  'SELECT COUNT(*) FROM jobs;'        # 必须 30
QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-r2fix2-evidence npm run smoke:packaged
# 必须 exit 0 + 含 "jobs.db count: 30 -> 30"
ls /tmp/qingyu-r2fix2-evidence/{app-loaded.marker,app-home.png,renderer.json}  # 三件套
rm -rf /tmp/qingyu-r2fix2-evidence

# ── 4. 包装命令下仍通过 ──
QINGYU_SMOKE_EVIDENCE_DIR=/tmp/qingyu-r2fix2-evidence-w \
  zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'
# 必须 exit 0
rm -rf /tmp/qingyu-r2fix2-evidence-w

# ── 5. 故障注入必须失败但不留残 ──
QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged
test $? -ne 0
lsof -nP -iTCP:15888 -sTCP:LISTEN     # 必须为空
ps -axo pid,ppid,command | grep '宝哥智能体.app\|qingyu-python-service' | grep -v grep
# 必须为空

# ── 6. 正式 jobs 完整性 ──
sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' \
  'SELECT COUNT(*) FROM jobs;'        # 仍必须 30

# ── 7. --keep 路径 ──
node scripts/smoke-packaged.mjs --keep
ls -d /tmp/qingyu-r2fix1-* 2>/dev/null | wc -l   # 必须 = 3
rm -rf /tmp/qingyu-r2fix1-*
```

**失败规则**:任一条不通过,smoke 视为未通过,报告"自动验收脚本"标 **未通过**;禁止绕过。

---

## 8. 风险与回退

| 风险 | 概率 | 缓解 |
|---|---|---|
| `lsof` 在 macOS 上版本差异导致 -F p 输出格式不同 | 低 | macOS 自带 lsof 与 Linux 同源;解析加容错,字段缺失时抛清晰错误 |
| `capturePage` 在 macOS Retina 缩放下返回非预期尺寸 | 中 | renderer.json 同时记录 width/height 与 png_bytes,任何尺寸 < 200 直接 throw |
| IDAT 解压算法边界条件(filter=0/1/2/3/4 五种) | 中 | 只做存在性 + 取样检测,不解析所有 filter,简单实现就够 |
| `QINGYU_SMOKE_FAIL_AFTER` 与现有 SUCCESS 状态串台 | 极低 | 全局只读 env,主流程只在阶段函数入口调用一次 |
| 用户脏文件被覆盖 | 极低 | 改动面严格 2 文件 + 1 报告;pre-commit 自检 |

**回退方案**:
- git revert R2-fix2 commit(若存在)
- 重写 smoke-packaged.mjs 回 af83a91 版本:`git show af83a91:scripts/smoke-packaged.mjs > scripts/smoke-packaged.mjs`(不破坏业务代码)
- main.js 新增函数纯粹追加,可单独 revert 这 60 行

---

## 9. 不在范围(明确)

- ❌ 18 个真实素材补齐(数字人 mp4 / BGM mp3 / 背景 jpg) — 留 R3
- ❌ Apple Developer ID 代码签名 — 留 R3
- ❌ macOS x64 build — 留 R3
- ❌ 抽 lib + vitest 测试文件 — Approach A 范围内不做
- ❌ 加 JSON 输出 schema / CI 集成 — Approach A 范围内不做
- ❌ 数字人 / TTS / 合成 / 抖音解析业务改动 — §0 红线
- ❌ HeyGen API Key / Cookie / 真实模型 — §0 红线
- ❌ 修 `runtimePaths.js` / `package.json` scripts / IPC 接口 — §0 红线

---

## 10. 端到端时间估算

| 步骤 | 估计耗时 |
|---|---|
| smoke 重写主流程 | 30 min |
| main.js 新增钩子 | 10 min |
| R2-fix1 报告补遗 + R2-fix2 报告新建 | 10 min |
| 8 条独立验收命令跑通 | 20 min(包含 build:desktop + smoke 启动时间) |
| commit + push | 2 min |
| **合计** | **~70 min** |

---

## 11. spec 自审

### 11.1 placeholder 扫描

无 TBD / TODO。9 节"不在范围"明确列出 6 项,无遗漏。

### 11.2 内部一致性

- §0 红线与 §9 不在范围完全对齐
- §1 P0-1 lsof 路径与 §7 验收 §3 / §4 一致
- §2 P0-2 try/finally 与 §4 P0-4 的 cleanupAll 顺序一致(proc3 → proc2 → proc → server → tmpdir)
- §3 P0-3 jobs.db 与 §7 §3 / §6 一致(`30 -> 30` 是硬指标)
- §4 P0-4 main.js 钩子与 §7 §3 一致(QINGYU_SMOKE_EVIDENCE_DIR 必传)
- §5 P1-1 与 §2 cleanupAll 一致(fsp.rm 统一在 finally 内)
- §6 P1-2 报告结构与 §0 改动面一致

### 11.3 scope

聚焦"smoke 脚本可靠性",不动业务实现,符合 §0。

### 11.4 ambiguity

- "三个 userData 目录"在 §5 与 §6.3 都提到,统一为 userData / userData2 / userData3
- "清理顺序"在 §2.3 与 §8 §5 一致:proc3 → proc2 → proc → server → tmpdir
- "故障注入位置"在 §2.4 列了 10 个 stage,smoke 主流程按这个顺序调用

### 11.5 自审期修复记录

写作时发现的 4 处小问题,已 inline 修掉:

1. §1.1 / §3.1 / §5.1 中"第 X-X 行"换成"函数名/语义定位"——因为本轮重写 smoke 主流程,行号会全变
2. §5.5 / §7 §7 中 `ls /tmp/qingyu-r2fix1-* | wc -l` 加 `-d` 标志,避免目录内文件污染计数
3. §4.3.2 中 `checkPngNotBlank` 补全实现细节(magic 校验、IHDR、IDAT 拼接、zlib.inflate、采样阈值)
4. §5.5 `--keep` 测试中 `wc -l` 改为 `ls -d` 列目录数,语义更清晰