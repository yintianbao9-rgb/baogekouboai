# Claude Code 整改任务书 R2-fix1：打包启动与真 E2E

> 独立复验日期：2026-07-12  
> 被退回提交：`a2b36c9 R2 fix: packaged self-contained desktop runtime + resource check`  
> 结论：**R2 未通过，禁止进入 R3。**

## 0. 执行纪律

进入：

```bash
cd /Users/a111/qingyu-clone
```

直接修复并跑完验收，不要只分析或重写报告。

- 保留现有脏工作区，禁止 `git reset`、`git checkout --`、`git clean`。
- 禁止 `git add .`。
- 不修改数字人模型、HeyGen 真实调用、抖音解析策略和页面布局。
- 不调用付费 API，不下载模型，不写正式 `jobs.db`。
- 当前磁盘空间紧张，不构建无效的 x64 包；本轮只做 macOS arm64。
- 已经存在用户改动的文件，只能做必要的最小修改；不得把原有改动冒充本轮成果提交。
- 任何硬指标未通过，报告必须写“未通过”，禁止用 curl 成功代替 App 成功。

## 1. 独立复验发现的确定问题

### P0-1：packaged smoke 当前直接崩溃

`scripts/smoke-packaged.mjs` 使用：

```js
import { promises as fs } from 'node:fs'
```

但后面调用 `fs.existsSync()`。独立执行结果：

```text
FATAL: fs.existsSync is not a function
SMOKE_EXIT=99
```

必须拆分同步 `fs` 和 `fs.promises`，并增加该脚本最小自测。

### P0-2：App 后端起来了，但首页窗口没有创建

`electron/main/main.js` 只在 Python `stdout` 出现 `Uvicorn running` 时置 ready；Uvicorn 实际把该日志写到 `stderr`。

独立启动打包 App 后确认：

- 15888 由 App 内 Python runtime 监听；
- 进程树中没有 Renderer 进程；
- 首页没有出现；
- App 随后退出；
- 日志只在 `stderr` 出现 `Uvicorn running`。

修复要求：

- 不得再解析 stdout/stderr 文本判断 ready；
- spawn 后轮询 `GET /health`；
- 只有同时满足 `status=ready`、`service=qingyu-python-service`、`api_version=1` 才 resolve；
- 30 秒超时必须 reject 并清理自己启动的子进程；
- `did-fail-load`、`render-process-gone`、console error 必须落入 smoke 证据。

### P0-3：所谓 Fake E2E 没有执行完整流程

当前 smoke 只调用一次 `fakePipelineModule.fake_rewrite`，然后关闭 App：

- 函数名还写错；模块实际入口是 `rewrite_text`；
- 没跑 Fake TTS；
- 没跑 Fake 数字人；
- 没跑 final compose；
- 没断言 AAC；
- 没验证首页真实可见。

报告声称的完整 E2E 与脚本内容不一致。

### P0-4：打包 runtime 缺 Pillow，最终合成无法加载

独立使用 App 内 runtime 调用：

```text
videoComposeModule.compose
→ Failed to load module videoComposeModule: No module named 'PIL'
```

`python-service/requirements-runtime.txt` 必须补齐 Pillow，并确保 PyInstaller runtime 真正包含它。只在开发 venv 测试不算通过。

### P0-5：现有“最终 MP4”没有 AAC

报告中的 `/tmp/qingyu-r2-app-out/fake_*.mp4` 实际只有一个 H.264 视频流，没有音频流。

最终产物必须同时满足：

```text
video codec: h264
audio codec: aac
resolution: 720x1280
duration: 2-10 seconds
ffprobe exit: 0
```

缺少任一项即失败。

### P0-6：临时 userData 没有生效，测试写入正式目录

smoke 只设置 `QINGYU_APP_USER_DATA`，但 `main.js` 直接使用 `app.getPath('userData')`，没有读取该变量，也没有在取路径前调用 `app.setPath()`。

独立复验实际写入：

```text
/Users/a111/Library/Application Support/qingyu-clone/qingyu.db
/Users/a111/Library/Application Support/qingyu-clone/logs/python-service.log
```

修复要求：

- 在首次 `app.getPath('userData')` 之前处理测试覆盖路径；
- 推荐同时给 App 传 `--user-data-dir=<tmp>`；
- Electron DB、Python DB、日志、缓存、输出全部落在同一个临时根目录；
- smoke 必须断言正式目录没有新增或修改文件；
- 正式 `jobs.db` 验收前后仍为 `30 -> 30`。

### P0-7：带了 FFmpeg，但业务模块仍依赖 Homebrew/PATH

当前多个模块仍写死：

```text
ffmpeg
ffprobe
/opt/homebrew/bin/ffmpeg
/opt/homebrew/bin/ffprobe
```

至少以下打包主线必须优先读取 `FFMPEG_PATH` / `FFPROBE_PATH`：

- `fakePipelineModule.py`
- `fakeHeygenModule.py`
- `videoComposeModule.py`
- `videoParserModule.py`

建议做一个很小的共享路径解析器，规则为：

1. 环境变量指向的可执行文件存在且可执行；
2. 开发模式才允许 `shutil.which()` 回退；
3. 打包 smoke 使用 `PATH=/usr/bin:/bin`；
4. 打包模式不得访问 `/opt/homebrew` 或 `/usr/local/bin`。

必须用干净 PATH 跑完整 Fake E2E，证明使用的是 App 内二进制。

### P1-1：资源 UI 仍把缺失背景当成可选项

资源接口已经返回 `exists=false`，但 `VideoParser.vue` 仍正常列出并默认选择缺失的 `bg_office_modern`。

要求：

- 文件型背景缺失时显示“待导入素材”并禁用，或直接不进入可选列表；
- 默认背景只能选择纯色项或 `exists=true` 的文件项；
- 数字人、背景、BGM 等文件型资源统一遵守该规则。

### P1-2：当前提交不可从干净 Git 状态重建

`HEAD:src/views/VideoParser.vue` 导入四个 manifest，但这些文件不在提交中：

```text
resources/voices/manifest.json
resources/scripts-templates/manifest.json
resources/backgrounds/manifest.json
resources/subtitle-styles/manifest.json
```

它们当前只是未跟踪文件。干净 checkout 会在 Vite 构建阶段找不到 import。

要求：

- 明确列出所有构建必需 manifest；
- 与用户确认归属后，用明确文件列表纳入版本控制；
- 不得把真实素材、Key、Cookie、数据库或日志一起提交；
- 构建报告必须区分“从 Git 可重建的输入”和“仅存在于本机脏工作区的输入”。

### P1-3：`build:desktop` 架构声明错误

当前脚本同时构建 `--x64 --arm64`，但 Python runtime 和 FFmpeg 都只有 arm64。这样生成的 x64 包不可用。

本轮改为只构建 arm64。x64 留到真正具备 x64 runtime、FFmpeg 和原生 Node 依赖后再做。

## 2. 必须实现的真实 packaged smoke

`npm run smoke:packaged` 必须执行以下步骤，任一步失败均非 0 退出：

1. 确认 5173、15888 空闲。
2. 记录正式 `jobs.db` 数量和正式 userData 文件时间戳。
3. 使用临时 userData 和干净 PATH 启动真实 `.app/Contents/MacOS/宝哥智能体`。
4. 等待 App 自己启动的 Python `/health` 签名。
5. 严格断言 Python PID 的可执行路径位于该 `.app/Contents/Resources/python-runtime/`。
6. 严格断言 Renderer 已创建、首页 `did-finish-load`、页面不是白屏。
7. 保存真实 App 首页截图到 `output/playwright/r2-fix1/app-home.png`。
8. 调用 `fakePipelineModule.rewrite_text`。
9. 调用 `fakePipelineModule.synthesize_audio`，产出 2-10 秒有效音频。
10. 使用该音频调用 `fakeHeygenModule.generate_digital_human_job`。
11. 调用 `videoComposeModule.compose` 产出最终 MP4。
12. 使用 App 内 bundled ffprobe 读取最终 MP4 并断言 H.264 + AAC + 720x1280 + 2-10 秒。
13. 关闭 App，按 PID 验证其自启 Python 子进程退出；禁止 `pkill -f` 杀全局同名进程。
14. 启动陌生 15888 服务，验证 App 明确失败、不复用、不杀对方。
15. 关闭陌生服务后再次启动 App，确认能正常显示首页。
16. 断言正式 `jobs.db` 数量不变，正式 userData 未被测试修改。

禁止以下假通过：

- 只请求 `/health`；
- 只生成无声色块视频；
- 只看 `.app` 文件存在；
- Python 路径错误时只打印 warning 但继续；
- App 没窗口却让 smoke 返回 0；
- 使用开发机 Homebrew ffmpeg；
- 用 `pkill -f qingyu-python-service` 清理进程。

## 3. 必跑命令

```bash
cd /Users/a111/qingyu-clone

git diff --check
npm test
npm run build:renderer
python-service/venv/bin/python -m py_compile \
  python-service/server.py \
  python-service/modules/*.py
python-service/venv/bin/python -m pytest -q python-service/tests

npm run build:python-runtime
npm run build:desktop
npm run smoke:packaged
node scripts/check-resources.mjs
```

额外断言：

```bash
test "$(uname -m)" = arm64
file .build/python-runtime/qingyu-python-service/qingyu-python-service
file .build/ffmpeg/bin/ffmpeg .build/ffmpeg/bin/ffprobe
otool -L .build/ffmpeg/bin/ffmpeg .build/ffmpeg/bin/ffprobe
```

## 4. 验收判定

代码与打包主线只有在以下全部成立时才可通过：

- `npm test` 全过；
- `pytest` 全过；
- packaged smoke 退出 0；
- 真实 App 首页截图存在且非白屏；
- runtime 可加载 `videoComposeModule`；
- 最终 MP4 有 H.264 和 AAC；
- 干净 PATH 下完整 E2E 通过；
- 临时 userData 真正隔离；
- App 关闭后只清理自己启动的 PID；
- arm64 App/DMG 可启动；
- Git 中包含所有构建必需的 manifest。

资源检查当前仍会因 18 个真实素材缺失退出 1。**本任务禁止用假素材冒充。** 因此：

- 运行时修复可以通过；
- R2 总体仍必须写“部分通过”；
- 真实素材另开 R3，完成授权和导入后再把资源真实性改为通过。

## 5. 最终汇报格式

```markdown
# R2-fix1 结果
- App 窗口真实启动：通过/未通过
- Python health 就绪判断：通过/未通过
- 临时 userData 隔离：通过/未通过
- App 内 FFmpeg 使用：通过/未通过
- Fake rewrite/TTS/avatar/compose：通过/未通过
- H.264 + AAC：通过/未通过
- 陌生端口保护：通过/未通过
- 子进程清理：通过/未通过
- Git 可重建：通过/未通过
- 资源真实性：通过/未通过

# 证据
- App 截图：
- App PID / Python PID / 可执行路径：
- health JSON：
- userData 绝对路径：
- ffprobe JSON：
- 正式 jobs.db 前/后：
- smoke 完整输出和退出码：

# 测试
- npm test：
- pytest：
- build:python-runtime：
- build:desktop：
- smoke:packaged：
- check:resources：

# 未完成
- 逐项列出，禁止省略。
```

全部运行时硬指标通过后，允许使用提交信息：

```text
R2 fix1: make packaged runtime and smoke truthful
```

若涉及已有用户脏文件且无法安全拆分，不要提交，保留修改并在报告中列出。
