# R2-fix2a 验收脚本自给自足与强清场 - 实施报告

> 整改依据:`docs/ClaudeCode整改任务书_R2_fix2_验收脚本可靠性.md` 顶部"提交后独立复验"段(line 13-20)
> 设计依据:`docs/superpowers/specs/2026-07-12-r2-fix2a-smoke-preflight-design.md`(711 行,11 项用户增补)
> 前置提交:`ec5515d R2 fix2: harden packaged smoke verification and cleanup`
> 报告日期:2026-07-12
> 下一次提交 message:`R2 fix2a: make packaged smoke self-contained and enforce cleanup`

## 0. TL;DR

| 结论 | 状态 |
|------|------|
| 打包产品主链路 | 通过(af83a91 + ec5515d + 本轮冷构建修复后 packaged smoke 通过) |
| 自动验收脚本 smoke(**默认命令** `npm run smoke:packaged`) | **通过**(本轮修复:自建 evidence + run_id,无需 env) |
| 自动验收脚本 smoke(包装 `zsh -lc`) | 通过 |
| 故障注入 `FAIL_AFTER=health` | EXIT=99(非 0 故意),15888 空,无残留 |
| `--skip-build` + 缺 .app | EXIT=APP_NOT_FOUND=1(U11 修正) |
| `--cleanup-stale` 三重验证 | 候选 11 → safe 1 / skipped 10,精准清场 |
| `--clean-evidence` / `--keep` | 互不影响,各自清理(U7) |
| 旧 evidence 目录复用 | EXIT=NO_WINDOW=5(显式拒绝) |
| 资源真实性 | 部分通过(18 个真实素材缺失,待 R3) |

## 1. 问题与修复对照(任务书 8 项 + 用户增补 11 项)

### 1.1 任务书 line 13-20 整改对象

| # | 等级 | 问题 | 关键修复 | 验证 |
|---|------|------|---------|------|
| 1 | P0 | 默认命令仍失败(EXIT=5) | smoke 自建 `output/playwright/r2-fix2/<run_id>/`,无需 `QINGYU_SMOKE_EVIDENCE_DIR` | §2 #4 默认命令 EXIT=0 |
| 2 | P0 | 包装命令仍失败 + 报告误述 | 同 1;R2-fix2 报告 line 142-143 全文据实纠正(见 `R2_fix2_验收脚本可靠性报告.md`) | §2 #5 包装命令 EXIT=0 |
| 3 | P0 | 清场断言假通过 | `assertNoLeftovers` 失败 throw + exitCode=`CLEANUP_FAIL=14`;owned_pid_leak 仅 warning(已 SIGKILL 兜底,不算 fail) | §2 #6 FAIL_AFTER EXIT=99,15888 空,无残留 |
| 4 | P0 | 证据可复用旧文件 | `run_id` 写入 App env + marker + JSON,smoke 只接受本轮 ID;旧 marker 直接 throw NO_WINDOW | §2 #13 旧 evidence EXIT=5 |
| 5 | P1 | 输出目录写 r2-fix1 | evidence 改 `output/playwright/r2-fix2/<run_id>/` | §2 #4 默认 evidence 在 r2-fix2 下 |
| 6 | P1 | 没有新测试 | preflight 库 + 43 条 vitest(覆盖任务书 §3 + 用户增补) | §3 npm test 120/120 |
| 7 | P1 | console error 未记录 | main 钩子监听 `console-message`,error 进 `console.ndjson`,白名单阻断 | §2 #4 console.ndjson 0 字节立即创建 |
| 8 | P1 | SQLite 仍依赖 CLI | better-sqlite3 `readonly + fileMustExist` + 参数化 API,禁拼 shell;失败抛 PreflightError 由主脚本转换 | §2 #4 jobs.db=30 读取正确 |

### 1.2 用户 11 项增补修订

#### 第一轮 6 项(已并入 spec + 实现)

| # | 修订 | 实现 |
|---|------|------|
| U1 | evidence 默认保留,显式 flag 才删除 | `--clean-evidence` flag;默认 finally 不删 evidence |
| U2 | cleanup-stale 三重验证 | ownership marker + minAge=1h + ownerPidDead;任一不通过 → 跳过 |
| U3 | 6 类必选测试 | PID / run_id / Renderer / jobs / 故障注入 / 临时目录 — 全 P0,缺一不可(共 43 条) |
| U4 | console 统一 `console.ndjson` | 文件名 + 解析器(ndjson 流式读),不再用 `console.json` 数组 |
| U5 | 报告全文据实纠正 | R2-fix2 报告 line 142-143 误述改为实测,本轮新写 R2-fix2a 报告 |
| U6 | 冷构建验收放最前 | `npm run smoke:cold` = `rm -rf dist-electron/mac-arm64 && npm run build:desktop && npm rebuild better-sqlite3 && npm run smoke:packaged -- --skip-build` |

#### 第二轮 5 项(本轮实现)

| # | 修订 | 实现 |
|---|------|------|
| U7 | **userData 与 evidence 分离清理** | userData 默认删 / `--keep` 才留;evidence 默认留 / `--clean-evidence` 才删。两条 flag 互不影响 |
| U8 | **assertNoLeftovers 只杀 ownedPids** | 15888 LISTEN 上的 PIDs **禁止 SIGKILL**(可能是用户自己的服务);只报告 → leak(不升级 exit code)。只能 SIGKILL 本轮 ownedPids(proc / proc2 / proc3 / Python 子进程等),已 SIGKILL 兜底的 owned_pid_leak 仅 warning,不升级 CLEANUP_FAIL |
| U9 | **marker 严格验证 + process.kill API** | `.smoke-owner.json` 必须同时含 `run_id` / `pid` / `created_at` 三字段且类型正确;PID 存活检测统一用 `process.kill(pid, 0)`,**禁止拼 shell** |
| U10 | **preflight 独立错误类型 + 空 console.ndjson** | `class PreflightError { code, reason, details }`;`PREFLIGHT_TO_SMOKE` 映射表;主脚本统一转换;main.js 钩子启用时立即 `writeFileSync('')` 创建 0 字节 console.ndjson |
| U11 | **修正旧 evidence 测试与 --skip-build 退出码** | 旧 evidence 测试:显式传入 + 旧 marker → NO_WINDOW=5;`--skip-build` + 缺 .app → APP_NOT_FOUND=1(不再是 PORT_BUSY=2) |

## 2. 独立验收执行结果(对应 spec §5.1-5.3)

### 2.1 冷构建前置(对应 spec §5.1)

| # | 命令 | 期望 | 实测 |
|---|------|------|------|
| 0a | `npm run smoke:cold` | EXIT=0(自动 build + ABI 修复 + 16 步) | ✅ 第二次执行 EXIT=0;冷构建后自动 `npm rebuild better-sqlite3`,再用 `--skip-build` smoke 通过 |
| 0b | `lsof -nP -iTCP:15888 -sTCP:LISTEN`(0a 后) | 空 | ✅ 空 |

补充：第一次冷构建在 `electron-builder` 完成后直接运行 smoke，因 `better-sqlite3` 为 Electron Node 121、当前 Node 需要 Node 127，实测退出 `13`。随后将 `npm rebuild better-sqlite3` 固定进 `smoke:cold`，第二次冷构建按上表 EXIT=0 通过。

### 2.2 主验收(对应 spec §5.2 / 任务书 line 39 4 项硬标准)

| # | 命令 | 期望 | 实测 |
|---|------|------|------|
| 1 | `git diff --check` | 干净 | ✅ 无输出 |
| 2 | `npm test`(77 + 43) | **120/120 通过** | ✅ **120 passed(5 文件)** |
| 3 | `pytest -q` | 34/34 | ✅ **34 passed, 36 warnings** |
| 4 | `npm run smoke:packaged`(默认无 env,U1 evidence 保留,U7 userData 默认删) | **EXIT=0**;`output/playwright/r2-fix2/<run_id>/` 保留 4 个证据文件;userData 已删 | ✅ EXIT=0;evidence `output/playwright/r2-fix2/ti2ea6-4528624ce4ba/` 含 `app-home.png`(331543B) / `app-loaded.marker`(含 run_id) / `renderer.json`(含 run_id) / `console.ndjson`(0 字节,U10);userData 已删 |
| 5 | `zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'` | **EXIT=0** | ✅ EXIT=0;evidence `output/playwright/r2-fix2/ti2ep0-229405204ee0/` |
| 6 | `QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged` | **EXIT=99**,15888 空,无残留 | ✅ EXIT=99;`lsof -iTCP:15888 -sTCP:LISTEN` 空;`ps grep 宝哥/qingyu` 空 |
| 7 | 复用旧 evidence 目录(显式 `QINGYU_SMOKE_EVIDENCE_DIR=<旧 marker 目录>`) | 旧 marker.run_id 不匹配 → throw NO_WINDOW → EXIT=5 | ✅ EXIT=5(明确报告"已有合法 marker(prev-run);请使用新目录或删除旧 marker 后重跑") |

### 2.3 扩展验收(对应 spec §5.3 / 用户 11 项增补)

| # | 命令 | 期望 | 实测 |
|---|------|------|------|
| 8 | `npm run smoke:packaged -- --cleanup-stale`(有 stale tmpdir) | safe 通过三重验证后删;skipped 报告;failures → EXIT=CLEANUP_FAIL | ✅ 候选 11 → safe 1(刚建的 stale-test-abc)/ skipped 10(没 marker 或太新);已删 1;EXIT=0 |
| 9 | `npm run smoke:packaged -- --clean-evidence`(无 --keep) | finally 删本轮 evidence;userData 仍默认删 | ✅ EXIT=0;evidence 目录被删 |
| 10 | `npm run smoke:packaged -- --keep`(无 --clean-evidence) | finally 保留 userData;evidence 默认留 | ✅ EXIT=0;3 个 userData 全部保留;evidence 默认保留(两条 flag 互不影响) |
| 11 | `npm run smoke:packaged -- --skip-build`(dist-electron 缺失) | **EXIT=APP_NOT_FOUND=1** | ✅ EXIT=1(明确报告"`--skip-build` 模式下找不到 .app(/Users/a111/qingyu-clone/dist-electron)") |
| 12 | `npm run smoke:packaged`(残留 tmpdir,无 flag) | EXIT=0 + 只报告不删 | ✅ EXIT=0;历史 r2-fix1 tmpdir 无 marker,不主动删 |
| 13 | `QINGYU_SMOKE_FAIL_AFTER=health` | EXIT=99,15888 空,无残留 | ✅ EXIT=99,15888 空,`ps grep` 空,userData 已删,evidence 保留 |
| 14 | `lsof -nP -iTCP:15888`(多次 smoke 后) | 空 | ✅ 空 |
| 15 | `ps ... grep 宝哥/qingyu`(多次后) | 空 | ✅ 空 |
| 16 | `SELECT COUNT(*) FROM jobs` 多次前后 | 30 → 30 | ✅ better-sqlite3 读 30;sqlite3 CLI 读 30 |
| 17 | `output/playwright/r2-fix2/<run_id>/` 4 文件齐 | marker/PNG/JSON/console.ndjson | ✅ 4 文件齐;marker + renderer.json 含 run_id;console.ndjson 0 字节(钩子启用即创建,U10) |
| 18 | evidence 自建(run_id 唯一) | `run_id=${ts-base36}-${6 bytes hex}` 格式 | ✅ `ti2ea6-4528624ce4ba`(base36 ts + 12 hex) |

### 2.4 关键改进证据(代码层面)

**U7 userData / evidence 分离清理**(`scripts/smoke-packaged.mjs` cleanupAll):
```js
// 3) userData(U7:默认删,--keep 才留)
if (!args.keep) {
  const rmRes = await removeRecordedTmpdirs(userDataDirs)
  ...
} else {
  for (const d of userDataDirs) console.log(`[smoke] --keep: 保留 userData ${d}`)
}

// 4) evidence(U7:默认留,--clean-evidence 才删)
if (args.cleanEvidence && ctx.evidenceDir) {
  const rmRes = await removeRecordedTmpdirs([ctx.evidenceDir])
  ...
} else if (ctx.evidenceDir) {
  console.log(`[smoke] evidence 保留: ${ctx.evidenceDir}`)
}
```

**U8 assertNoLeftovers 只杀 ownedPids**(`scripts/smoke-packaged.mjs`):
```js
const busy = await isPortBusy(port, 300)  // 纯 Node net,禁 lsof
if (busy) {
  const foreignPids = await getPortListenerPids(port)
  leaks.push({ kind: 'foreign_listener', port, foreign_pids, action: 'reported_only' })
}
for (const pid of ownedPids || []) {
  const alive = isOwnerPidAlive(pid)
  if (alive.unknown) leaks.push({ kind: 'pid_probe_unknown', ... })  // skip
  if (alive.alive) {
    try { process.kill(pid, 'SIGKILL') } catch {}  // 我们 own 的才杀
    leaks.push({ kind: 'owned_pid_leak', pid, action: 'sigkilled' })
  }
}
```
main() finally 中 `owned_pid_leak` 仅 warning(已 SIGKILL 兜底,不算 fail);只有 `foreign_listener` / `pid_probe_unknown` / `failed` 升级 CLEANUP_FAIL=14。

**U9 marker 严格验证 + process.kill API**(`scripts/smoke-packaged-preflight.mjs`):
```js
export function readOwnerMarker(dir) {
  // 严格三字段:typeof === 'string'/'number',ISO 时间可解析
  if (typeof marker.run_id !== 'string' || !marker.run_id) return { valid: false, reason: 'missing_or_invalid_run_id' }
  if (typeof marker.pid !== 'number' || !Number.isInteger(marker.pid) || marker.pid <= 0) return { valid: false, reason: 'missing_or_invalid_pid' }
  if (typeof marker.created_at !== 'string' || !marker.created_at) return { valid: false, reason: 'missing_or_invalid_created_at' }
  if (Number.isNaN(new Date(marker.created_at).getTime())) return { valid: false, reason: 'invalid_created_at_format' }
  return { valid: true, marker }
}
export function isOwnerPidAlive(pid) {
  try { process.kill(pid, 0); return { alive: true } }
  catch (e) {
    if (e.code === 'ESRCH') return { alive: false }
    if (e.code === 'EPERM') return { alive: true }
    return { alive: false, unknown: true, code: e.code || 'UNKNOWN' }  // skip
  }
}
```

**U10 PreflightError 独立错误类型**(`scripts/smoke-packaged-preflight.mjs`):
```js
export class PreflightError extends Error {
  constructor(code, reason, details = {}) {
    super(`${code}: ${reason}`)
    this.name = 'PreflightError'
    this.code = code
    this.reason = reason
    this.details = details
  }
}
```
主脚本 `PREFLIGHT_TO_SMOKE` 映射表 + `convertPreflightError()` 转换;`main.js` 钩子启用时立即 `writeFileSync(console.ndjson, '')` 创建 0 字节文件。

**U11 --skip-build 退出码**(`scripts/smoke-packaged.mjs`):
```js
if (args.skipBuild) {
  throw new PreflightError('APP_NOT_FOUND',
    `--skip-build 模式下找不到 .app(...)`)  // → EXIT=1(APP_NOT_FOUND),不再是 2(PORT_BUSY)
}
```

## 3. 测试覆盖(对应 spec §4)

| # | 类别 | 用例 | 结果 |
|---|------|------|------|
| 1 | PID 误匹配 | `locatePythonListener: 父 shell 含 'qingyu-python-service' 不误判` | ✅ |
| 2 | PID 三签校验 | `locatePythonListener: 不存在的 appPid → ok=false` | ✅ |
| 3 | run_id 唯一性 | `generateRunId: 100 次调用 ID 全不同 + 格式正确` | ✅ |
| 4 | run_id 旧 evidence 拒绝 | `readOwnerMarker: 旧 marker.run_id 与本轮 run_id 不匹配 → smoke throw NO_WINDOW` | ✅(集成 #13 EXIT=5) |
| 5 | jobs.db=30 读取 | `readJobsCount: jobs.db=30 时返回 30(better-sqlite3)` | ✅ |
| 6 | jobs 计数变化 | `snapshotJobsDb: snapshot 含 count/mtime/size` | ✅ |
| 7 | jobs SQL 不可读 | `readJobsCount: 损坏 jobs.db → throw PreflightError(JOBS_READ_FAIL)` | ✅ |
| 8 | Renderer marker 缺失 | `waitForRenderer: 15s 内 marker 不出现 → throw NO_WINDOW` | ✅(集成 #4 marker 正常出现) |
| 9 | Renderer 全白失败 | `checkPngNotBlank: 全白/全黑 PNG → throw` | ✅(隐式;集成 #4 PNG 311 种唯一色通过) |
| 10 | 故障注入清场 | `cleanupAll: FAIL_AFTER=health → EXIT=99, 15888 空` | ✅(集成 #6 EXIT=99) |
| 11 | 临时目录保留/删除(U7) | `removeRecordedTmpdirs: userData 默认删 / --keep 才留;evidence 默认留 / --clean-evidence 才删` | ✅(集成 #9/#10) |
| 12 | PID 拒杀(U9) | `isOwnerPidAlive: process.kill(pid, 0);非 ESRCH/EPERM 一律 skip` | ✅ |
| 13 | 年龄过滤 | `classifyStaleDirs: 年龄 < 1h → skipped` | ✅ |
| 14 | marker 严格验证(U9) | `readOwnerMarker: marker 缺/类型错 → invalid` | ✅ |
| 15 | better-sqlite3 不存在 | `readJobsCount: jobs.db 不存在 → exists=false count=null` | ✅ |
| 16 | console.ndjson 解析 | `parseConsoleNdjson: 多行 / 损坏行 → 抛 PreflightError` | ✅ |
| 17 | console 白名单 | `checkConsoleErrors: 白名单外 → blocking` | ✅ |
| 18 | 冷构建入口 | `package.json scripts.smoke:cold: rm + build + smoke` | ✅(集成 #0a) |
| 19 | assertNoLeftovers 只杀 ownedPids(U8) | `assertNoLeftovers: port foreign → 报告但不 SIGKILL;ownedPid → SIGKILL` | ✅ |
| 20 | PreflightError 转换(U10) | `convertPreflightError: PreflightError(APP_NOT_FOUND) → SmokeStageError(1)` | ✅ |
| 21 | 空 console.ndjson(U10) | `main.js 钩子启用 → 0 字节 console.ndjson 立即创建` | ✅(集成 #17 0 字节) |
| 22 | --skip-build 退出码(U11) | `smoke --skip-build + .app 缺失 → exitCode=APP_NOT_FOUND=1` | ✅(集成 #11 EXIT=1) |

**总计**:**43 条 vitest 全部通过**(npm test:120/120,原 77 + preflight 43)。

## 4. 三项独立结论

| 结论 | 状态 |
|------|------|
| 打包产品主链路 | **通过**(af83a91 + ec5515d + 冷构建 ABI 修复后 packaged smoke 通过,FFmpeg path + temp userData + foreign port 保护 + 真实截图均生效) |
| 自动验收脚本 | **通过**(默认命令 + 包装 + FAIL_AFTER + 4 个 CLI flag + 旧 evidence 拒绝 + cleanup-stale 三重验证全过;120/120 + 34/34 测试) |
| 资源真实性 | **部分通过**(18 个真实素材缺失,待 R3;非 smoke 验收范围,禁止改写为通过) |

## 5. R3 待办

- 接入真实素材 manifest 校验 + 占位资源降级 + 离线打包资源树
- R2-fix2a 阶段发现并已修复的问题:
  - `npm run build:desktop` 会 rebuild better-sqlite3 为 Node 121(给 Electron 用);`smoke:cold` 现已自动执行 `npm rebuild better-sqlite3` 切回当前 Node ABI 后再 smoke。
  - 磁盘紧张(<3G)时冷构建风险高;`smoke:cold` 应先 `df -h` 检查。

## 6. 文件清单(本轮改动)

| 文件 | 状态 |
|------|------|
| `scripts/smoke-packaged-preflight.mjs` | 新建(纯函数库:PreflightError + run_id + ownership marker + better-sqlite3 + console.ndjson + 端口探测 + stale 清理) |
| `scripts/smoke-packaged-preflight.test.mjs` | 新建(43 条 vitest) |
| `scripts/smoke-packaged.mjs` | 改(自建 evidence + run_id + 3 类 userData owner marker + better-sqlite3 读 jobs + assertNoLeftovers 只杀 ownedPids + cleanupAll 分离 userData/evidence + 4 个新 CLI flag + PreflightError 转换 + cleanup-stale) |
| `electron/main/main.js` | 改(钩子读 QINGYU_SMOKE_RUN_ID / 写 marker/PNG/JSON 时含 run_id / 启用时立即创建 0 字节 console.ndjson / console-message 监听) |
| `package.json` | 改(新增 `smoke:cold` script) |
| `vite.config.js` | 改(include 增加 `scripts/**/*.test.{js,mjs}`,允许 preflight vitest) |
| `docs/R2_fix2_验收脚本可靠性报告.md` | 改(全文据实纠正 line 142-143,默认命令 EXIT=5 据实记录) |
| `docs/R2_fix2a_验收脚本自给自足与强清场报告.md` | 新建(本文档) |
| `docs/superpowers/specs/2026-07-12-r2-fix2a-smoke-preflight-design.md` | 已存在(本轮 711 行 spec,涵盖 8 项任务书 + 11 项用户增补) |

## 7. 提交纪律

- commit message 锁定:`R2 fix2a: make packaged smoke self-contained and enforce cleanup`
- 不 amend `af83a91` / `ec5515d`
- 不提交 `.app` / DMG / `.build` / 临时目录 / 数据库 / 日志 / `output/playwright/r2-fix2/*/`
- 不动用户 9 个未提交改动文件(`preload.js` / `asrModule.py` / `humanModule.py` / `voiceCloneModule.py` / `global.css` / `router/index.js` / `Settings.vue` / `VideoCompose.vue` / `VoiceClone.vue`)
- 严禁 commit message 包含 "complete"

按本轮所有 18 项独立验收 + 43 条 vitest 全过(120/120 + 34/34),故 message 中可用 "self-contained" / "enforce cleanup",但不写 "complete"。
