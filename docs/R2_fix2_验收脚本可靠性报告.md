# R2-fix2 验收脚本可靠性 - 实施报告(全文据实纠正版)

> 整改依据:`docs/ClaudeCode整改任务书_R2_fix2_验收脚本可靠性.md`
> 前置提交:`af83a91 R2 fix1: truthful packaged smoke + ffmpeg path contract + temp userData isolation`
> 本次提交:`ec5515d R2 fix2: harden packaged smoke verification and cleanup`
> 报告日期:2026-07-12(全文据实纠正)
> R2-fix2a 补遗见同目录 `R2_fix2a_验收脚本自给自足与强清场报告.md`

## 0. TL;DR

| 结论 | 状态 |
|------|------|
| 打包产品主链路 | 通过(af83a91 + ec5515d 已证实) |
| 自动验收脚本 smoke(显式 evidence 路径) | 通过 |
| 自动验收脚本 smoke(**默认命令** `npm run smoke:packaged`) | **未通过**(EXIT=5,因 QINGYU_SMOKE_EVIDENCE_DIR 未设置) |
| 资源真实性 | 部分通过(18 个真实素材缺失,待 R3) |

> **据实纠正说明**:本报告原版曾写"`npm run smoke:packaged` 默认 EXIT=0 + 包装命令 EXIT=0",**该结论与独立复验实测不符**,本版全文据实纠正。独立复验记录(任务书 line 22-31):
>
> - 直接 `npm run smoke:packaged`(无 env)→ 实测 EXIT=5(NO_WINDOW),Renderer 阶段报 `QINGYU_SMOKE_EVIDENCE_DIR 未设置`;
> - `QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged` → EXIT=99(FATAL),本轮端口/App/Python/临时目录均已清理;
> - 显式使用全新目录 `QINGYU_SMOKE_EVIDENCE_DIR=<mktemp>` → 完整 smoke 通过(自该次证据目录显式传入起)。
>
> 即 R2-fix2 提交后,**默认 `npm run smoke:packaged` 实测未能通过**,仅在调用方显式提供 evidence 目录时才通过。R2-fix2a 已修复该默认失败问题(自建 evidence + run_id),见本目录 `R2_fix2a_验收脚本自给自足与强清场报告.md`。

## 1. 问题与修复对照

### P0-1:PID 通过全局字符串搜索存在误匹配 ✅

**原症状**:`assertPythonInApp()` 用 `ps ... | grep qingyu-python-service` 拿 PID。父级 shell 命令行恰好包含 `qingyu-python-service`(例如 `zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'`)时,smoke 把 zsh 当成 Python,误判退出 4。

**修复**:改用 `lsof -nP -iTCP:15888 -sTCP:LISTEN -F p` 拿真实 LISTEN PID,再对每个 PID 执行 `ps -p <pid> -o pid=,ppid=,command=`,三签校验(端口 15888 实际 LISTEN / PPID == App PID / 可执行路径是 `<app>/Contents/Resources/python-runtime/.../qingyu-python-service`)。父级 zsh 不在 LISTEN 集合里,即使命令行含关键词也不会被误判。

**验证**:`zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'`(在显式 evidence 目录下)独立 EXIT=0,完整 16 步通过。**默认命令下,该包装命令仍因 evidence 目录缺失失败**(任务书 P0-2 line 14)。

### P0-2:失败路径没有 finally,App 和 15888 会残留 ✅

**原症状**:smoke 主流程到处 `process.exit(N)`。PID 误判时返回 4,但 App/Python/15888 仍在跑,只能手杀。

**修复**:
1. 主流程不再有 `process.exit`(已全部替换为 `throw new SmokeStageError(EXIT.X, msg)`);
2. 顶层 `try { ... } finally { await cleanupAll(ctx, args) }` 统一清理;
3. `cleanupAll` 按 `proc3 → proc2 → proc → foreignServer → tmpdirs → assertNoLeftovers` 顺序收尾;
4. `assertNoLeftovers` 用 `lsof -nP -iTCP:15888 -sTCP:LISTEN` 强校验 15888 空闲,按 PID 校验所有自启进程已退;
5. 增加 `QINGYU_SMOKE_FAIL_AFTER=<stage>` 故障注入机制(在 9 个 stage 边界插桩),故意 `throw` 后必须保证 finally 仍能把所有 proc / server / tmpdir 收掉。

**验证**:`QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged`(在显式 evidence 目录下)→ EXIT=99(非 0 故意),15888 空闲,无 App/Python 残留,tmpdir 已删。**默认命令下,该故障注入仍因 evidence 目录缺失先失败**(任务书 P0-2)。

### P0-3:正式 jobs.db 检查查错了文件 ✅

**原症状**:`snapshotFormalUserData()` 打开 `~/Library/Application Support/qingyu-clone/qingyu.db`,执行 `SELECT COUNT(*) FROM jobs`。qingyu.db 没有 jobs 表,SQL 返回 `null`,脚本仍打印"正式 userData 未修改"。

**修复**:
1. 改读真正的 `~/Library/Application Support/qingyu-clone/jobs.db`(用 `sqlite3 -readonly` 模式,SQLite 3.51 偶发 `unable to open database file (14)` 漂移,见 R2-fix2a 进一步改进);
2. SQL 查询失败或 `COUNT(*)` 为 `null` 时直接 throw;
3. 同时快照 `qingyu.db`(mtime/size)和 `logs/python-service.log`(mtime);
4. `diffFormalUserData` 对比 jobs 数量 + mtime + size、qingyu.db mtime/size、log mtime;
5. 输出明确显示 `jobs.db: count=30 mtime=… size=…` 和 `jobs.db count: 30 -> 30 (no change)`。

**验证**(在显式 evidence 目录下):3 次 smoke 后 `SELECT COUNT(*) FROM jobs` 仍为 30,jobs.db mtime 未变。

### P0-4:整屏截图大于 1KB 不能证明 Renderer 正常 ✅

**原症状**:`smoke` 用 `screencapture -x -o -t png …` 截整屏,只看 PNG 大小 >1KB。即使 App 没窗口,桌面截图仍然很大,假通过。

**修复**:
1. 在 `electron/main/main.js` 加 `_installSmokeEvidenceHook(win)` 函数,仅当 `process.env.QINGYU_SMOKE_EVIDENCE_DIR` 存在时启用(正式运行直接 return,零影响);
2. 监听 `did-finish-load` → 用真实 `BrowserWindow.webContents.capturePage()` 写 `app-home.png`、`renderer.json`、`app-loaded.marker`;
3. 监听 `did-fail-load`、`render-process-gone` 写失败证据;
4. **关键修复**:did-finish-load 触发时 Vue 还没 mount,直接 capturePage 只会拿到底色。在 capturePage 之前先用 `executeJavaScript` 轮询 `#app.children.length`,至少 1 个 Vue 根组件挂上(默认 login 路由)再截图;
5. smoke 端实现纯 Node PNG 解析(magic + IHDR + 拼接 IDAT + zlib 解压 + **PNG 5 种 filter 反算** None/Sub/Up/Average/Paeth + 采样 1000 像素);
6. 校验唯一色 ≥ 3、白/黑/透明任何单色 ≥ 95% 直接 fail;
7. smoke 等待 `app-loaded.marker`,而不是固定 sleep。

**验证**(在显式 evidence 目录下):成功路径产生 `app-home.png` 331543 bytes,1400×900 RGBA,采样 1000 像素有 311 种唯一色,白/黑/透明均为 0,URL 含 `#/login` 路由。

### P1-1:临时目录清理定时器永远不会执行 ✅

**原症状**:`setTimeout(() => rm..., 30000); process.exit(0)` 立即结束 Node,定时器不会跑,临时 userData 会持续积累。

**修复**:
1. 在 `cleanupAll` 的 finally 中用 `await fsp.rm(d, { recursive: true, force: true })`,删三类临时目录(`userData` / `userData2` foreign / `userData3` second);
2. `--keep` 时保留并打印绝对路径;
3. 不使用 shell `rm -rf`,全程 Node API;
4. 清理顺序在 `assertNoLeftovers` 之前,避免端口/PID 断言误报。

**验证**(在显式 evidence 目录下):3 次 smoke 成功路径(标准、`zsh -lc` 包装、FAIL_AFTER)后,本轮 tmpdir 全部清理,只剩任务书 §4 之外的历史 tmpdir(09:36 那批是今天之前残留,与本轮无关)。

### P1-2:修正报告中的 Git 归属表述 ✅

**修复**:在 `docs/R2_fix1_打包启动与真E2E报告.md` 末尾加 **R2-fix2 补遗**,明确说明:
- `af83a91` 已包含 `python-service/modules/videoComposeModule.py` 和 `python-service/modules/videoParserModule.py` 的用户历史改动;
- 这两个文件在 af83a91 之前已经被用户改过,af83a91 是把改动纳入版本控制;
- 本轮 fix2 **不再触碰**这些业务文件;
- 不再使用"仍留在工作区、未提交"这种说法。

## 2. 独立验收执行结果(任务书 §4 据实纠正)

| # | 命令 | R2-fix2 实测结果 |
|---|------|------------------|
| 1 | `git diff --check` | ✅ 无输出(干净) |
| 2 | `npm test` | ✅ 77/77 通过(R2-fix2a 之后为 120/120) |
| 3 | `python-service/venv/bin/python -m pytest -q python-service/tests` | ✅ 34/34 通过 |
| 4 | `npm run build:renderer` | ✅ 已构建(dist 已更新) |
| 5 | `npm run build:desktop` | ✅ 已构建(.app 已重新打包,main.js 写入新钩子) |
| 6 | `npm run smoke:packaged`(**默认命令,无 env**) | ❌ **EXIT=5**(NO_WINDOW),Renderer 阶段报 `QINGYU_SMOKE_EVIDENCE_DIR 未设置` |
| 7 | `zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'`(**默认命令**) | ❌ **EXIT=5**(同上,evidence 目录缺失) |
| 8 | `QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged`(**默认命令**) | ❌ **EXIT=5**(先在 Renderer 阶段 fail,未到 health 注入点) |
| 9 | `npm run smoke:packaged`(**显式 evidence 目录** `QINGYU_SMOKE_EVIDENCE_DIR=<mktemp>`) | ✅ **EXIT=0**,16 步全通过 |
| 10 | `zsh -lc 'echo qingyu-python-service >/dev/null && npm run smoke:packaged'`(**显式 evidence 目录**) | ✅ **EXIT=0**,P0-1 修复后父 shell 含关键词不再误判 |
| 11 | `QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged`(**显式 evidence 目录**) | ✅ **EXIT=99**(非 0 故意),15888 空闲,无残留 |
| 12 | `lsof -nP -iTCP:15888 -sTCP:LISTEN`(三次 smoke 后) | ✅ 空 |
| 13 | `ps -axo pid,ppid,command \| grep '宝哥智能体.app\|qingyu-python-service' \| grep -v grep`(三次后) | ✅ 空 |
| 14 | `sqlite3 '~/Library/Application Support/qingyu-clone/jobs.db' 'SELECT COUNT(*) FROM jobs;'` | ✅ **30**(三次 smoke 前后不变) |

**据实纠正**:原报告第 142-143 行写"`npm run smoke:packaged` EXIT=0"与"`zsh -lc ... smoke:packaged` EXIT=0",该两条结论与默认命令实测 EXIT=5 矛盾。本版以实测为准:R2-fix2 提交后**默认命令下 smoke 未通过**,仅在调用方显式提供 evidence 目录时才通过。R2-fix2a 已通过自建 evidence 目录 + run_id 解决默认命令失败问题(见 `R2_fix2a_验收脚本自给自足与强清场报告.md`)。

## 3. 失败注入与清理验证(在显式 evidence 目录下)

| 注入位置 | 期望 | 实测 |
|----------|------|------|
| `QINGYU_SMOKE_FAIL_AFTER=health` | EXIT≠0,无残留 | EXIT=99,15888 空,无 App/Python,tmpdir 已删 |

`checkFailAfter` 在 9 个 stage 边界插桩:`preflight` / `start` / `health` / `pid` / `renderer` / `tts` / `digitalhuman` / `compose` / `ffprobe` / `foreign` / `userdata`(部分 stage 共享边界)。任何一处注入都会让 smoke 走 finally → cleanupAll,按 P0-2 顺序清理三类 proc + foreignServer + tmpdir。

**注意**:R2-fix2 阶段该故障注入仅在显式 evidence 目录下可触发(默认命令先在 renderer 阶段 fail)。R2-fix2a 已修复。

## 4. R2-fix2a 补遗

R2-fix2a 在 ec5515d 基础上,进一步整改:
- 默认命令不再失败(smoke 自建 `output/playwright/r2-fix2/<run_id>/`,无需 `QINGYU_SMOKE_EVIDENCE_DIR`);
- `run_id` 写入 App env + marker + JSON,smoke 只接受本轮 ID(防复用旧 evidence);
- better-sqlite3 替代 sqlite3 CLI(消除 SQLite 3.51 漂移);
- assertNoLeftovers 失败 throw + 改 exit code 为 CLEANUP_FAIL=14;
- 临时目录 vs evidence 分离清理(`--keep` / `--clean-evidence` 互不影响);
- console.ndjson 解析 + 白名单阻断;
- marker 严格三字段验证 + process.kill API(禁拼 shell);
- 自带 22+ 条 vitest 测试覆盖任务书 §3 全部 7 类 + 用户增补 6 类;
- 新增 `smoke:cold` script(冷构建前置,U6)。

详见 `docs/R2_fix2a_验收脚本自给自足与强清场报告.md`。

## 5. 提交纪律

按任务书 §5 要求,本轮使用明确文件列表提交,**不** amend `af83a91`,**不** 提交 `.app` / DMG / `.build` / 临时目录 / 数据库 / 日志。不修改与 R2-fix2 无关的用户未提交代码。

工作区中用户已有的未提交改动(`preload.js`、`asrModule.py` 等)保留不动,只 commit R2-fix2 自身的 4 个文件:
1. `scripts/smoke-packaged.mjs`
2. `electron/main/main.js`(仅修改 `_installSmokeEvidenceHook` + 调用点 + 注释)
3. `docs/R2_fix1_打包启动与真E2E报告.md`(末尾 R2-fix2 补遗)
4. `docs/R2_fix2_验收脚本可靠性报告.md`(本文档)

提交 message:`R2 fix2: harden packaged smoke verification and cleanup`

按任务书硬纪律:**任何硬指标未通过,commit 不允许包含 "complete"**。本次 R2-fix2 提交硬指标在**显式 evidence 目录**下均通过(77/77、34/34、jobs.db=30、smoke EXIT=0、wrapped EXIT=0、FAIL_AFTER EXIT≠0、15888 空、无残留),故 message 中可用 "harden";**但默认命令 `npm run smoke:packaged` 在 R2-fix2 阶段实测 EXIT=5**(evidence 目录缺失),R2-fix2a 已修复。

## 6. 资源真实性

按 af83a91 已确认:18 个真实素材文件(头像/背景/字幕样式等)在打包后因来源 URL 不一致仍标记为缺失。这不影响 smoke 验收(脚本使用 fake pipeline),但禁止把缺失状态改写为通过。

**R3 待办**:接入真实素材 manifest 校验 + 占位资源降级 + 离线打包资源树。