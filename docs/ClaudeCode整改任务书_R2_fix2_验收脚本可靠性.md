# Claude Code 整改任务书 R2-fix2：验收脚本可靠性

> 独立复验日期：2026-07-12  
> 当前提交：`ec5515d R2 fix2: harden packaged smoke verification and cleanup`  
> 结论：**打包产品主链路通过；自动验收脚本仍未通过。禁止直接进入 R3。**

## 2026-07-12 提交后独立复验（`ec5515d`）

`ec5515d` 已修正 PID 定位、App/Python 关闭顺序、陌生端口测试顺序、PNG filter 解析和 Vue 挂载后截图。独立复验在显式传入全新证据目录时，Fake rewrite、TTS、数字人、compose、最终 MP4、陌生端口保护及正式 userData 不变均能通过；App 自身截图也是真实登录页。因此**禁止继续改业务链路**。

但自动验收脚本仍不合格，必须继续完成以下整改：

1. **P0：默认命令仍失败。** 直接执行 `npm run smoke:packaged`，到 Renderer 阶段报 `QINGYU_SMOKE_EVIDENCE_DIR 未设置`，实测 `EXIT=5`。smoke 必须自行创建本轮唯一证据目录并传给 App，正常用户不应手工准备环境变量。
2. **P0：包装命令仍失败。** `zsh -lc 'echo qingyu-python-service >/dev/null; npm run smoke:packaged'` 的 PID 定位已经正确，但仍因证据目录缺失实测 `EXIT=5`。报告第 142-143 行写成两次 `EXIT=0`，与实测不符，必须纠正并重新生成报告。
3. **P0：清场断言仍可能假通过。** `assertNoLeftovers()` 发现 15888 或自启 PID 残留时只 `console.error`，不会 `throw`、不会改变最终退出码；成功主流程即使清场失败仍可能退出 0。清场失败必须覆盖原成功码并返回非 0。
4. **P0：证据仍可复用旧文件。** 当前 marker、JSON、PNG 没有 `run_id`，`waitForRenderer()` 只看固定文件名；调用者若复用目录，旧 marker 可被本次读取。每次运行必须生成唯一 `run_id`，写入 App 环境、marker 和 JSON，并只接受本轮 ID。
5. **P1：fix2 证据仍写错目录。** `scripts/smoke-packaged.mjs` 仍写 `output/playwright/r2-fix1`，还会覆盖上次 `health.json`、`compose-result.json` 等文件。改为 `output/playwright/r2-fix2/<run_id>/`，每轮独立保留证据。
6. **P1：要求的自动测试仍未增加。** `ec5515d` 只提交 4 个实现/报告文件，没有任何测试文件；当前仍是原有 4 个前端测试文件、77 个测试。至少增加 PID 误匹配、jobs 读取失败、旧 marker/run_id、纯色截图、清场失败、故障注入和临时目录清理测试。
7. **P1：Renderer console error 未记录。** main 钩子只监听 `did-fail-load` 和 `render-process-gone`，未监听 `console-message`。页面启动阶段的 error 级日志必须进入 `renderer.json`，并按明确白名单/阻断规则验收。
8. **P1：SQLite 读取仍依赖 CLI。** 报告称“配合 better-sqlite3”，实际代码只有 `execSync('sqlite3 -readonly ...')`。独立复验曾两次出现 SQLite 3.51 `unable to open database file (14)`，另一次又成功读到 30，存在环境漂移。改为项目已有 `better-sqlite3` 的 `readonly: true, fileMustExist: true`，并用参数化 API 查询，禁止拼 shell 命令。

本次独立复验事实：

- `npm test`：77/77 通过；
- `python-service/venv/bin/python -m pytest -q python-service/tests`：34/34 通过；
- `git diff --check`、两份 Node 语法检查：通过；
- `QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged`：按预期 `EXIT=99`，本轮端口、App/Python、临时目录均已清理；
- 显式使用全新目录 `QINGYU_SMOKE_EVIDENCE_DIR=<mktemp>`：完整 smoke 通过，截图 1400x900、331543 bytes，真实显示登录页；
- 正式 jobs：30 条，失败注入前后未改变；
- `npm run check:resources -- --strict`：仍诚实失败，18 个本地素材缺失、27 个 placeholder、8 个 remote preset；
- 当前残留的两个 `qingyu-r2fix1-userdata-*` 目录时间均为 09:36，早于本次 18:03 失败注入，不是本轮新增。

下一次提交请使用：

```text
R2 fix2a: make packaged smoke self-contained and enforce cleanup
```

只有下面四条同时满足才允许通过：默认 smoke `EXIT=0`；包装 smoke `EXIT=0`；故障注入非 0 且无残留；新增自动测试实际执行并通过。报告不得先写结果再补证据。

## 2026-07-12 首次复验退回补充（历史记录，已部分修复）

当时 fix2 实现仍处于未提交状态，独立复验确认以下问题。当前执行以本文顶部“提交后独立复验”列出的剩余问题为准，本节仅保留原始证据链。

1. **正常命令立即失败**：`npm run smoke:packaged` 在读取正式 jobs.db 时执行 `sqlite3 -readonly ...`，本机 SQLite 3.51 返回 `unable to open database file (14)`。建议直接使用项目已有 `better-sqlite3` 的 `readonly + fileMustExist` 模式读取，避免依赖不同 sqlite3 CLI 参数实现。
2. **默认证据目录缺失**：正常 `npm run smoke:packaged` 没有设置 `QINGYU_SMOKE_EVIDENCE_DIR`，即使 jobs 查询修好，也会在 `waitForRenderer()` 直接失败。smoke 必须自己创建唯一的 fix2 证据目录并传给 App，不要求调用者额外设置环境变量。
3. **ESM 运行时报错**：文件已经 `import zlib from 'node:zlib'`，但 `checkPngNotBlank()` 内又调用 `require('node:zlib')`；`.mjs` 中 `require` 未定义。独立复验实际错误为 `ReferenceError: require is not defined`。
4. **Renderer 截图时机错误**：新的 App 自身 `capturePage()` 截图是 1400x900 的纯黑画面，只有约 7.2KB。`did-finish-load` 不等于 Vue 已完成绘制。必须等待 `#app` 有可见子节点、正文非空，并至少等待两个 `requestAnimationFrame` 后再截图。
5. **证据可复用旧文件**：固定 evidence 目录不清空、不含 run_id，smoke 会立即读取上一次的 marker/PNG。每次必须使用唯一 run_id，main.js 写出的 marker/meta 必须携带相同 run_id，smoke 只接受本次运行证据。
6. **PNG 颜色判断实现不可靠**：当前代码直接读取 PNG 解压后的过滤数据，没有还原 PNG scanline filter，白/黑比例不是实际像素。推荐在 Electron main 中直接对 `nativeImage.toBitmap()` 采样并把 `unique_colors / dominant_ratio` 写入 renderer.json，smoke 只校验可信元数据。
7. **正常流程必然误报 Python 泄漏**：§2.12 只等待 Python 退出，却没有先终止 `ctx.proc`；App 正常运行时 Python当然不会退出，8 秒后必然被判泄漏。必须先精确关闭本次 Electron App，再等待对应 Python PID 退出。
8. **第二次启动顺序错误**：§2.13 启动的陌生 HTTP server 没有在 §2.14 前关闭，第二次 App 仍会面对被占用的 15888。必须先关闭 proc2 和 foreignServer，确认端口空闲，再启动 proc3。
9. **清场失败不会改变成功退出码**：`assertNoLeftovers()` 目前只打印错误，不 throw，也不修改 exitCode。若成功主流程后仍有端口/PID残留，脚本仍可能退出 0。清场断言失败必须让最终退出码非 0。
10. **没有新增自动测试**：当前仍只有原来的 4 个测试文件、77 个前端测试，任务书第 3 节要求的 PID、jobs、Renderer、故障注入、临时目录测试均未实现。
11. **证据路径仍写 r2-fix1**：当前 smoke 输出继续写 `output/playwright/r2-fix1`。fix2 必须写独立的 `output/playwright/r2-fix2/<run_id>/`，不得覆盖上一轮证据。
12. **缺少 fix2 报告和提交**：当前没有 `docs/R2_fix2_验收脚本可靠性报告.md`，也没有 fix2 commit。只有设计/计划文档不算完成。

独立复验已确认当前产品基础仍正常：`npm test 77/77`、`pytest 34/34`、Renderer build 和 arm64 desktop build 均通过；正式 jobs.db 仍为 30，失败路径最终能清掉本次 App/Python/临时 userData。后续只修验收脚本及 smoke 证据钩子，禁止再碰业务模块。

## 0. 本轮范围

进入项目：

```bash
cd /Users/a111/qingyu-clone
```

本轮只修：

- `scripts/smoke-packaged.mjs`
- 必要时在 `electron/main/main.js` 增加仅 smoke 环境启用的 Renderer 证据钩子
- 对应 Node 测试
- `docs/R2_fix2_验收脚本可靠性报告.md`

禁止：

- 修改数字人、TTS、合成、抖音解析和业务页面；
- 修改或重写 `af83a91` 历史；
- `git reset`、`git checkout --`、`git clean`、`git add .`；
- 调用真实 API、下载模型、写正式数据库；
- 用全局 `pkill` 清理进程。

当前工作区仍有用户未提交修改。不得顺手提交或格式化这些文件。

## 1. 已确认通过的部分

独立复验已经确认：

- `npm test`：77/77；
- `pytest`：34/34；
- Renderer 构建通过；
- 真实 `.app` 能显示登录页；
- App 内 Python runtime 自启动；
- 临时 userData 生效；
- Fake rewrite、TTS、数字人、compose 全部通过；
- 最终 MP4 为 H.264 + AAC、720x1280、3 秒；
- 陌生端口保护通过；
- 正式 `/Users/a111/Library/Application Support/qingyu-clone/jobs.db` 实测仍为 30 条且 mtime/size 未变；
- 退出后 15888 空闲，无 App/Python 残留。

不要重复改这些业务实现。本轮只让 smoke 能可靠证明这些事实。

## 2. 必修问题

### P0-1：Python PID 通过全局字符串搜索，存在误匹配

当前 `assertPythonInApp()` 执行：

```text
ps ... | grep qingyu-python-service
```

独立复验把 smoke 放在一个命令文本中运行时，父级 shell 的命令行恰好包含 `qingyu-python-service`，脚本把该 shell 当成 Python，错误退出 4：

```text
Python PID 17811 可执行路径不在 .app 内: /bin/zsh -lc ...
```

要求：

- 禁止依赖命令字符串 grep；
- 从 15888 的实际 LISTEN PID 获取进程，或从 Electron `proc.pid` 的子进程关系定位；
- 同时断言 PID、PPID、可执行绝对路径；
- 只接受 `<app>/Contents/Resources/python-runtime/.../qingyu-python-service`；
- 增加测试：父级命令行包含 `qingyu-python-service` 时仍能定位正确 PID。

### P0-2：失败路径没有 finally，App 和 15888 会残留

上面的 PID 误判发生后，smoke 返回 4，但 App、Python 和 15888 仍在运行。独立复验只能按 Electron PID 手动清理。

要求：

- 不要在主流程中到处直接 `process.exit()`；
- 用异常或返回值传播失败；
- 顶层 `try/finally` 统一关闭 `proc`、`proc2`、`proc3`、陌生 HTTP server；
- 精确记录并终止自己创建的 PID；
- finally 后断言 15888 空闲且所有自启 PID 均不存在；
- 任意阶段失败都必须清场，包括 health、PID、截图、TTS、compose、ffprobe 和陌生端口阶段；
- 增加故障注入，例如 `QINGYU_SMOKE_FAIL_AFTER=health`，验证退出非 0 且没有残留。

### P0-3：正式 jobs.db 检查查错了文件

当前 `snapshotFormalUserData()` 打开：

```text
~/Library/Application Support/qingyu-clone/qingyu.db
```

并在里面执行 `SELECT COUNT(*) FROM jobs`。该库没有 jobs 表，脚本得到 `null`，但仍打印“正式 userData 未修改”。

真正的正式任务库是：

```text
/Users/a111/Library/Application Support/qingyu-clone/jobs.db
```

当前真实数量是 30。

要求：

- 分别快照 `jobs.db`、`qingyu.db` 和 `logs/python-service.log`；
- `jobs.db` 存在时，SQL 查询失败或计数为 null 必须直接失败；
- 比较 jobs 数量、mtime、size；
- 比较 qingyu.db mtime/size；
- 比较正式日志 mtime；
- 最终输出必须明确显示 `jobs: 30 -> 30`，不能再用“无 jobs 表”代替。

### P0-4：整屏截图大于 1KB 不能证明 App Renderer 正常

当前 smoke 使用整屏：

```text
screencapture -x -o -t png ...
```

只判断 PNG 大于 1KB。即使 App 没窗口，桌面截图仍然很大，也会假通过。

要求：

- 由真实 `BrowserWindow.webContents` 在 `did-finish-load` 后执行 `capturePage()`；
- 仅在 `QINGYU_SMOKE_EVIDENCE_DIR` 存在时启用，不影响正式运行；
- 写出 App 窗口自身截图 `app-home.png`，不是整个桌面；
- 同时写 `renderer.json`，至少包含 `did_finish_load`、URL、title、width、height、PNG bytes；
- `did-fail-load`、`render-process-gone` 和页面 console error 写入失败证据；
- smoke 等待该 marker，而不是固定 sleep 5 秒；
- 检查截图尺寸、大小和像素变化，纯色/全透明/全白必须失败。

### P1-1：临时目录清理定时器永远不会执行

当前代码：

```js
setTimeout(() => rm..., 30000)
process.exit(0)
```

`process.exit()` 会立即结束 Node，定时器不会运行，临时 userData 会持续积累。

要求：

- 在 finally 中 `await fs.promises.rm(path, { recursive: true, force: true })`；
- `--keep` 时才保留，并打印绝对路径；
- 不使用 shell `rm -rf`；
- 清理本轮创建的 normal、foreign、second 三类临时目录。

### P1-2：修正报告中的 Git 归属表述

`af83a91` 实际提交了此前已脏的：

- `python-service/modules/videoComposeModule.py`
- `python-service/modules/videoParserModule.py`

其中包含大量本轮以前已有的功能改动，不只是 FFmpeg 路径替换。不要重写历史或回退这些内容，但新报告必须如实说明：

- 用户改动已被保留并进入 `af83a91`；
- 本轮 fix2 不再碰这些业务文件；
- 禁止继续声称它们“仍留在工作区、未提交”。

## 3. 必加测试

至少覆盖：

1. PID 定位只接受真实 15888 listener/正确 PPID/正确 App 路径；
2. 父 shell 命令包含 `qingyu-python-service` 不误判；
3. `jobs.db` 为 30 时读取 30；
4. jobs 计数发生变化时 smoke 失败；
5. jobs SQL 不可读时 smoke 失败；
6. Renderer marker 缺失时失败；
7. Renderer capture 是全白/全透明时失败；
8. `QINGYU_SMOKE_FAIL_AFTER=health` 后 App/Python/15888 全部清理；
9. 成功路径临时目录被删除；
10. `--keep` 路径被保留。

可以把可测纯函数拆到 `scripts/smoke-packaged-lib.mjs`，避免 import 主脚本就执行 smoke。

## 4. 独立验收命令

```bash
cd /Users/a111/qingyu-clone

git diff --check
npm test
python-service/venv/bin/python -m pytest -q python-service/tests
npm run build:renderer
npm run build:desktop

# 正常路径
npm run smoke:packaged

# 包装命令包含关键词，仍必须通过
zsh -lc 'echo qingyu-python-service >/dev/null; npm run smoke:packaged'

# 故障注入必须失败，但不能留下进程/端口
QINGYU_SMOKE_FAIL_AFTER=health npm run smoke:packaged; test $? -ne 0
lsof -nP -iTCP:15888 -sTCP:LISTEN
ps -axo pid,ppid,command | grep '宝哥智能体.app\|qingyu-python-service' | grep -v grep

# 正式 jobs 必须明确为 30，且 smoke 前后不变
sqlite3 '/Users/a111/Library/Application Support/qingyu-clone/jobs.db' \
  'SELECT COUNT(*) FROM jobs;'
```

验收后必须满足：

- 两次成功 smoke 都退出 0；
- 故障注入退出非 0；
- 三次运行后 15888 都空闲；
- 无本轮 App/Python 残留；
- 正式 jobs 明确输出 `30 -> 30`；
- App 自身截图非白屏；
- 临时目录按规则清理；
- 资源检查仍诚实报告 18 个素材缺失，禁止改成通过。

## 5. 提交纪律

使用明确文件列表提交。不要 amend `af83a91`，不要提交 `.app`、DMG、`.build`、临时目录、数据库或日志。

全部通过后允许提交：

```text
R2 fix2: harden packaged smoke verification and cleanup
```

最终报告必须将结论分开：

- 打包产品主链路：通过/未通过；
- 自动验收脚本：通过/未通过；
- 资源真实性：部分通过（18 个真实素材待 R3）。
