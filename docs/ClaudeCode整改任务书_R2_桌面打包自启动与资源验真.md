# Claude Code 整改任务书 R2：桌面打包自启动与资源验真

> 项目：`/Users/a111/qingyu-clone`
>
> 前置提交：
>
> - `97a6453 R1 fix: wire browser workflow and isolate fake E2E`
> - `ed5f44a R1 fix: pass real browser fake workflow acceptance`
>
> 本轮目标：让 macOS arm64 打包产物在没有源码目录、没有开发服务器、没有系统 Python 依赖的情况下启动，并诚实报告内置资源是否真的存在。

---

## 0. 工作区纪律

当前工作区仍有大量用户未提交修改。必须继续遵守：

```text
禁止 git reset --hard
禁止 git checkout --
禁止 git clean
禁止 git add .
禁止覆盖与 R2 无关的用户修改
```

修改前先执行：

```bash
cd /Users/a111/qingyu-clone
git status --short
git diff -- electron/main/main.js package.json
```

所有测试必须使用临时 `userData` / `QINGYU_APP_DATA_DIR`，不得写正式数据库。

---

## 1. 已确认基线

### 1.1 R1 已通过

不要重新实现 R1。当前已确认：

```text
Vitest: 46 passed
pytest: 27 passed
浏览器 Fake E2E: 通过
console errors: 0
正式 jobs.db: 30 -> 30
最终视频: H.264 + AAC / 720x1280 / 3 秒
```

真实证据：

```text
output/playwright/r1/e2e_log.md
output/playwright/r1/*.png
```

### 1.2 当前打包路径是互相矛盾的

`package.json` 把后端放到：

```text
Contents/Resources/python-service/server.py
Contents/Resources/python-service/modules/*.py
Contents/Resources/python-service/venv/bin/python3
```

但 `electron/main/main.js` 生产模式读取：

```text
~/Library/Application Support/.../python-modules/server.py
~/Library/Application Support/.../python-modules/venv/bin/python3
```

因此旧打包产物实际报错：

```text
Server script not found .../python-modules/server.py
```

### 1.3 当前 Python 打包不完整

只复制一个 `venv/bin/python3` 不等于携带 Python 运行时：

- 没有标准库。
- 没有 site-packages。
- 可能依赖本机 Homebrew 路径。
- 换一台 Mac 不能假定存在 `python3`。

开发 venv 当前约 2.4GB，包含 torch、funasr、modelscope、scipy 和大量火山 SDK，禁止整包复制进桌面应用。

### 1.4 当前 FFmpeg 没有进入安装包

生产代码读取：

```text
Contents/Resources/ffmpeg/bin/ffmpeg
Contents/Resources/ffmpeg/bin/ffprobe
```

但当前 `extraResources` 没有复制它们。Homebrew 的 `/opt/homebrew/bin/ffmpeg` 还依赖大量 `/opt/homebrew/Cellar/*.dylib`，不能直接冒充可分发二进制。

### 1.5 当前端口检查会假成功

只要 `127.0.0.1:15888` 被任何进程占用，Electron 就直接标记 `pythonReady=true`。这会把陌生服务误认成青羽后端。

### 1.6 当前资源不是“全部内置”

当前 `resources/` 约 48KB、10 个文件。除 manifest 外，实际只有：

```text
resources/avatars/SHOOTING_GUIDE.md
resources/templates/t1.json
```

本轮禁止继续把 manifest 里有名字、磁盘上不存在的素材显示为“已内置可用”。

---

## 2. R2 完成定义

R2 只在以下全部成立时通过：

1. 生成新的 macOS arm64 `.app` 和 `.dmg`。
2. 启动验收前关闭 5173、15888 和所有源码版服务。
3. 从 `.app` 启动后，Python 子进程路径位于该 App 的 `Contents/Resources` 内。
4. 不依赖 `/Users/a111/qingyu-clone`、`python-service/venv`、Homebrew Python 或系统 `python3`。
5. `/health` 返回明确的青羽服务签名，不能只返回 `status=ready`。
6. 打包后端能执行 Fake 改写、Fake TTS、Fake 数字人和最终合成。
7. 打包后的 ffmpeg/ffprobe 可执行，且不引用 `/opt/homebrew` 动态库。
8. 打包 App 能打开首页，控制台/主进程日志没有 Python 路径错误。
9. 所有文件型资源都经过存在性校验；缺失资源显示“待导入/不可用”，不能显示“已内置”。
10. 正式 `jobs.db` 验收前后数量不变。

---

## 3. R2-A：建立单一运行时路径契约

### 3.1 抽出纯路径模块

新增建议：

```text
electron/main/runtimePaths.js
electron/main/runtimePaths.test.js
```

路径函数必须只依赖显式传入的：

```text
isPackaged
appRoot
resourcesPath
userData
```

生产布局统一为：

```text
Contents/Resources/python-runtime/qingyu-python-service
Contents/Resources/python-service/modules/*.py
Contents/Resources/ffmpeg/bin/ffmpeg
Contents/Resources/ffmpeg/bin/ffprobe
Contents/Resources/resources/**
```

`userData` 只允许放数据库、日志、缓存、用户上传文件和输出文件。禁止再从 `userData/python-modules/server.py` 启动程序。

### 3.2 路径测试

至少覆盖：

- dev 模式路径。
- packaged 模式路径。
- 路径不包含源码目录。
- packaged runtime 路径在 `resourcesPath` 下。
- Python 数据目录在 `userData` 下。

---

## 4. R2-B：制作精简、独立的 Python 运行时

### 4.1 禁止复制开发 venv

不能把当前 2.4GB `python-service/venv` 放进 App。

新增：

```text
python-service/requirements-runtime.txt
python-service/qingyu_server.spec
scripts/build-python-runtime.sh
```

### 4.2 运行时方案

采用“独立精简 venv + PyInstaller onedir”，不要采用只复制 `python3` 的方案。

构建脚本必须：

1. 在 `.build/python-runtime-venv` 新建干净 venv。
2. 只安装桌面主线需要的依赖。
3. 安装 PyInstaller。
4. 生成 `.build/python-runtime/qingyu-python-service/`。
5. 运行该目录里的可执行文件并验证 `/health`。

运行时依赖至少覆盖：

```text
fastapi
uvicorn
pydantic
python-multipart
requests
mutagen
numpy
yt-dlp
dashscope
```

以下重型依赖不得默认进入 R2 runtime：

```text
torch
funasr
modelscope
transformers
scipy
sklearn
完整 volcengine SDK 集
任何模型权重
```

可选 Provider 缺依赖时必须返回清楚的“该引擎未安装”，不能让整个服务启动失败。

### 4.3 动态模块加载

`server.py` 继续从环境变量读取：

```text
PYTHON_MODULES_DIR
QINGYU_APP_DATA_DIR
QINGYU_JOB_DB
QINGYU_MAIN_DB
QINGYU_PROVIDER_DB
QINGYU_PROJECT_DB
LOG_DIR
FFMPEG_PATH
FFPROBE_PATH
```

PyInstaller 运行时必须能加载外置 `python-service/modules/*.py`。

### 4.4 大小门槛

输出 runtime 建议不超过 350MB。若超过 500MB，必须列出前 20 个占空间依赖并继续精简，不能直接打包 2.4GB venv。

---

## 5. R2-C：携带可分发 FFmpeg/FFprobe

必须选择 arm64 可分发二进制，并验证：

```bash
file ffmpeg
file ffprobe
otool -L ffmpeg
otool -L ffprobe
```

硬要求：

- arm64 或 universal。
- 有执行权限。
- 不引用 `/opt/homebrew`、`/Users/a111` 或源码目录。
- `ffmpeg -version` 和 `ffprobe -version` 成功。
- 来源和许可证写入 `resources/ffmpeg/NOTICE.md`。

如果没有合法、可分发的二进制，本轮必须明确报告阻塞，禁止复制 Homebrew 文件冒充完成。

Python 模块和 Electron 主进程都优先读取 `FFMPEG_PATH/FFPROBE_PATH`，开发模式再回退 PATH。

---

## 6. R2-D：修复 Electron 后端生命周期

### 6.1 服务身份校验

修改 `/health`，至少返回：

```json
{
  "status": "ready",
  "service": "qingyu-python-service",
  "api_version": 1
}
```

端口已占用时必须请求 `/health` 并核对 `service` 和 `api_version`。陌生服务占用 15888 时：

- 不得设置 `pythonReady=true`。
- 不得杀掉陌生进程。
- 显示明确错误并写日志。

### 6.2 启动参数

生产模式直接 spawn App 内的 runtime executable，并显式传：

```text
--host 127.0.0.1
--port 15888
```

环境变量全部指向本次测试的 `userData`。

### 6.3 就绪和失败

- 只以健康检查成功作为 ready。
- 30 秒未 ready 必须 reject，禁止“超时后假设 ready”。
- 子进程退出必须保存 exit code 和 stderr。
- App 退出时终止自己启动的子进程。
- 不得自动启动 `~/.openclaw/workspace/scripts/transcriber_web.py`；该旧入口改为显式可选或删除自动调用。

### 6.4 UI 启动顺序

建议先启动后端，成功后再显示主窗口；失败时显示可操作错误对话框，包含 runtime 路径、日志路径和错误摘要。不能静默打开一个所有按钮都报“后端不可达”的窗口。

---

## 7. R2-E：修正 electron-builder 配置

`package.json` 的 `extraResources` 改为与第 3 节布局一致。

删除旧的：

```text
python-service/venv/bin/python3
```

加入：

```text
.build/python-runtime/qingyu-python-service/**
python-service/modules/*.py
resources/**
可分发 ffmpeg/ffprobe
```

增加最小脚本：

```json
{
  "scripts": {
    "build:python-runtime": "...",
    "build:desktop": "...",
    "smoke:packaged": "..."
  }
}
```

生产构建默认不得开启 `VITE_FAKE_E2E=1`。允许单独提供“验收构建”脚本，但文件名、窗口和日志必须清楚标记 Smoke/Fake。

---

## 8. R2-F：资源真实性检查

新增：

```text
scripts/check-resources.mjs
```

对所有 manifest：

1. 找出 `file` / `sample_file` / `preview_file`。
2. 验证对应文件存在。
3. 图片用可解析工具验证尺寸。
4. 音频/视频用 ffprobe 验证。
5. 输出总数、存在数、缺失数、损坏数。
6. 缺失文件返回非零退出码。

资源类型必须明确：

```text
local_asset       本地文件必须存在
remote_preset     远程音色 ID，可没有本地音频，但 UI 要标“需 Provider”
placeholder       只能显示“待导入”，不能显示“已内置”
```

本轮不负责采购/生成商业数字人素材；缺失的 2-3 个真实数字人素材应列入 R3 资产任务，不能用色块视频伪装成商业素材。

---

## 9. 单元和集成测试

### 9.1 Node 测试

至少新增：

```text
runtimePaths dev/prod
health 身份判断
陌生端口不复用
spawn 参数和环境变量
超时失败不假 ready
```

不要在测试里真正杀系统进程。

### 9.2 Python runtime smoke

直接运行打包 runtime：

```bash
QINGYU_APP_DATA_DIR=/tmp/qingyu-r2-runtime \
PYTHON_MODULES_DIR=/绝对路径/python-service/modules \
FFMPEG_PATH=/绝对路径/ffmpeg \
FFPROBE_PATH=/绝对路径/ffprobe \
.build/python-runtime/qingyu-python-service/qingyu-python-service \
  --host 127.0.0.1 --port 15889
```

验证 `/health`、Fake rewrite、Fake TTS、Fake avatar queue、final compose 和最终 ffprobe。

### 9.3 正式数据库隔离

测试前后：

```bash
sqlite3 "$HOME/Library/Application Support/qingyu-clone/jobs.db" "select count(*) from jobs;"
```

必须相同。

---

## 10. 打包硬验收

### 10.1 验收前清场

```bash
lsof -nP -iTCP:5173 -sTCP:LISTEN
lsof -nP -iTCP:15888 -sTCP:LISTEN
pgrep -fl "python-service/server.py|qingyu-python-service"
```

关闭本任务启动的开发服务，确认 5173 和 15888 空闲。

### 10.2 构建

```bash
npm run build:python-runtime
npm run build:desktop
```

记录 App、DMG、Python runtime 的绝对路径和大小。

### 10.3 从打包 App 启动

使用临时 userData：

```text
/tmp/qingyu-r2-packaged-user-data
```

启动后必须证明：

1. 15888 的监听进程由该 App 启动。
2. Python 可执行文件路径在 `.app/Contents/Resources/python-runtime/`。
3. `/health` 有青羽签名。
4. App 首页真实可见，不是白屏。
5. 关闭 App 后，它自己启动的 Python 子进程退出。

### 10.4 打包后端 Fake E2E

在没有源码版后端的情况下，通过打包服务完成 Fake rewrite、Fake TTS、Fake avatar 和 final compose。

最终 MP4 必须：

```text
H.264
AAC
720x1280
2-10 秒
ffprobe exit code 0
```

### 10.5 陌生端口测试

先用最小 HTTP 服务占用 15888，返回非青羽 health。再启动 App：

- App 必须明确失败。
- 不得复用陌生服务。
- 不得杀陌生服务。
- 关闭测试服务后，App 能正常启动。

---

## 11. 必跑命令

```bash
cd /Users/a111/qingyu-clone

git diff --check
npm run build:renderer
npm test
python-service/venv/bin/python -m py_compile \
  python-service/server.py \
  python-service/modules/*.py
python-service/venv/bin/python -m pytest -q python-service/tests
npm run build:python-runtime
npm run build:desktop
npm run smoke:packaged
node scripts/check-resources.mjs
```

资源检查若因真实资产缺失失败，必须把 R2 判定为“部分通过/未通过”，不能把缺失项改成 warning 后声称完成。

---

## 12. 禁止假通过

以下任一情况发生，R2 必须判定未通过：

- 打包 App 复用了正在运行的源码版 15888。
- App 启动但 Python 实际来自 `/opt/homebrew` 或系统 PATH。
- 只修了路径，仍未携带 site-packages。
- 把 2.4GB 开发 venv 整包复制进 App。
- 复制 Homebrew ffmpeg 但仍引用 `/opt/homebrew/Cellar`。
- 端口超时后直接把 `pythonReady` 设为 true。
- 打包 App 白屏但 curl 后端成功。
- 只验证 `.app` 文件存在，没有实际启动。
- 用 curl 模拟 App 启动，却没验证打包 Electron。
- manifest 引用的文件不存在，仍显示“已内置”。
- 测试写入正式 jobs.db。
- 真实 API Key、Cookie、SQLite 或日志进入 Git/DMG。

---

## 13. 允许修改文件

建议控制在：

```text
electron/main/main.js
electron/main/runtimePaths.js
electron/main/runtimePaths.test.js
python-service/server.py
python-service/requirements-runtime.txt
python-service/qingyu_server.spec
python-service/modules/*（仅环境变量/可选依赖兼容所需）
scripts/build-python-runtime.sh
scripts/check-resources.mjs
scripts/smoke-packaged.*
package.json
package-lock.json
.gitignore（只加构建缓存）
docs/R2_打包验收报告.md
output/playwright/r2/*
```

不得顺手修改口播页面布局、真实 HeyGen 逻辑、抖音解析策略或数字人模型。

---

## 14. 提交纪律

1. 先保存正式 jobs.db 数量。
2. 使用明确文件列表 `git add`。
3. 不提交 `.build/`、`dist-electron/`、DMG、App、venv、模型、日志、SQLite、Key。
4. 截图和 Markdown 验收报告允许提交。
5. 全部硬验收通过后再提交：

```text
R2 fix: package self-contained desktop runtime
```

未全部通过时可以提交修复代码，但提交信息不得写“complete”。

---

## 15. 最终汇报格式

```markdown
# R2 结果
- 路径契约：通过/未通过
- 独立 Python runtime：通过/未通过
- 打包 FFmpeg：通过/未通过
- Electron 自启动：通过/未通过
- 陌生端口保护：通过/未通过
- 资源真实性：通过/未通过
- 打包 App E2E：通过/未通过

# 产物
- App：
- DMG：
- App 大小：
- DMG 大小：
- Runtime 大小：
- 最终 Fake MP4：

# 证据
- Python 子进程绝对路径：
- health JSON：
- ffmpeg otool 结果：
- ffprobe 结果：
- App 截图：
- 主进程日志：

# 测试
- npm test：
- pytest：
- packaged smoke：
- 正式 jobs.db 前/后：

# 未完成
- 逐条列出

# Git
- commit：
```

本轮不调用真实 HeyGen，不下载模型，不进入 R3。
