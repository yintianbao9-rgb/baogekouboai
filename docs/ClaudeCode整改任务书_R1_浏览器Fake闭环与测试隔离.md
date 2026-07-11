# Claude Code 整改任务书 R1：浏览器 Fake 数字人闭环与测试隔离

## 0. 执行身份与边界

你在下面的仓库继续开发：

```text
/Users/a111/qingyu-clone
```

当前工作区有大量用户未提交修改。必须在现有改动上继续，禁止执行：

```bash
git reset --hard
git checkout -- .
git restore .
git clean -fd
```

本轮只完成 **R1：浏览器端无付费 Fake E2E 闭环**。不要顺手处理其他方向。

本轮禁止：

- 调用真实 HeyGen 生成接口。
- 使用或修改用户真实 API Key。
- 接入 HeyGem / Duix.Avatar / LongCat / InfiniteTalk。
- 下载模型、头像、背景、BGM 或其他大文件。
- 修复 DMG 打包；该项留给 R2。
- 清理用户现有任务历史。
- 把失败降级成纯黑底视频后仍提示数字人成功。
- 只增加文件或测试镜像，不把状态机接入真实页面。

建议提交名：

```text
R1 fix: wire browser workflow and isolate fake E2E
```

---

## 1. 当前验收基线

以下问题已被真实运行确认，不要重复做泛泛代码审查：

### 1.1 浏览器调用契约未统一

- `src/services/backendClient.js` 自身可用。
- 但 `VideoParser.vue` 仍直接调用 `window.api.llm.sendMessage()`。
- `DigitalHuman.vue` 仍直接调用 `window.api.python.call()`。
- 浏览器报错：

```text
Cannot read properties of undefined (reading 'llm')
Cannot read properties of undefined (reading 'python')
```

### 1.2 状态机没有接入页面

- `src/services/workflowState.js` 存在，但没有被任何业务页面导入。
- 当前“自动模式”只执行滚动，不执行后续步骤。
- “脚本模式”仍可点击，但页面自己提示“待开发”。

### 1.3 数字人结果没有回填

- 第4步提交 HeyGen 后只显示本地任务 ID。
- 没有轮询终态。
- 没有把 `output_file` 回填到 `avatarVideo`。
- 第5步在 HeyGen 模式下把 `videoFile` 设置为 `null`，最终会生成纯背景视频。
- 真实 `heygenProviderModule.py` 仍忽略 `audio_file`，该项属于 C3/R3，不在本轮调用真实接口。

### 1.4 测试会污染正式数据

- `python-service/tests/test_queue_e2e.py` 直接读写：

```text
~/Library/Application Support/qingyu-clone/qingyu.db
~/Library/Application Support/qingyu-clone/jobs.db
```

- 测试把普通字节写成 `.mp4`，`ffprobe` 无法读取。
- 测试 monkeypatch `_do_dispatch` 后没有恢复，导致后续测试互相污染。
- C2 测试在 Python 里重写了一份 JS 状态机，没有执行真实 `workflowState.js`。
- 当前全量测试结果：`35 passed, 1 failed, 1 skipped`。

### 1.5 已确认可复用能力

- 抖音链接提取和本地 faster-whisper ASR 可用。
- `backendClient.call()` 在浏览器中可调用 `/call` 并正确抛出业务错误。
- `fakeHeygenModule.py` 在传入真实音频时可生成有效竖版 MP4。
- `videoComposeModule.compose()` 可生成 H.264 + AAC 成片。
- `/task` 可以读取队列任务。

---

## 2. 本轮唯一目标

在不调用任何付费 Provider 的情况下，让真实浏览器完成下面链路：

```text
输入固定测试文案
  -> Fake 改写
  -> Fake TTS 生成有效音频
  -> Fake HeyGen 队列提交
  -> 前端轮询本地 task_id
  -> 回填 avatar_video_path
  -> 本地字幕合成
  -> 最终 MP4
  -> /task 显示同一个 task_id
```

最终 MP4 必须同时具备：

```text
video: H.264, 720x1280
audio: AAC
duration: 2-10 秒
```

浏览器控制台不得出现业务错误、未处理 Promise rejection 或 4xx/5xx。

---

## 3. R1-A：先隔离测试数据库

### 3.1 新增统一测试路径覆盖

允许下面模块从环境变量读取数据库或应用数据目录；未设置时保持当前默认路径：

```text
python-service/modules/apiQueueModule.py
python-service/modules/pointsModule.py
python-service/modules/heygenProviderModule.py
python-service/modules/projectModule.py（如果本轮测试会导入）
python-service/modules/fakeHeygenModule.py
```

建议环境变量：

```text
QINGYU_APP_DATA_DIR
QINGYU_JOB_DB
QINGYU_MAIN_DB
QINGYU_PROVIDER_DB
QINGYU_PROJECT_DB
```

约束：

- 生产默认行为不变。
- 测试必须使用 `tmp_path`。
- 测试前后正式 `jobs.db` 的记录总数必须完全一致。
- 禁止硬编码 `/Users/a111`。

### 3.2 修复队列测试

修改：

```text
python-service/tests/test_queue_e2e.py
python-service/tests/test_round1_c1_c2_fake_heygen.py
```

要求：

1. 使用 pytest fixture 自动创建和销毁临时数据库。
2. monkeypatch 必须通过 pytest `monkeypatch` fixture，测试结束自动恢复。
3. 禁止手写字节冒充 MP4。
4. Fake 视频统一走 `fakeHeygenModule.generate_digital_human_job()`。
5. 每个宣称成功的视频都必须执行 `ffprobe`。
6. `provider_job_id` 必须保留在队列 `result` 中。
7. 删除硬编码的用户目录断言。
8. 不允许用 `pytest.skip()` 隐藏本轮范围内的失败。

### 3.3 测试隔离验收

运行测试前后分别记录：

```bash
sqlite3 "$HOME/Library/Application Support/qingyu-clone/jobs.db" "select count(*) from jobs;"
```

两次数值必须相同。

---

## 4. R1-B：建立真实前端测试

### 4.1 安装并配置 Vitest

在现有 Vue/Vite 项目中增加最小前端测试能力：

```text
vitest
jsdom
```

在 `package.json` 增加：

```json
{
  "scripts": {
    "test:frontend": "vitest run",
    "test": "npm run test:frontend"
  }
}
```

### 4.2 测试真实 JS 文件

新增测试，直接导入并执行：

```text
src/services/backendClient.js
src/services/workflowState.js
```

至少覆盖：

- direct payload。
- `{success:true,data:...}`。
- 双层嵌套返回。
- 内层 `success:false` 必须抛 `BackendError`。
- 完整状态转换。
- 非法转换报错。
- `saveWorkflow/loadWorkflow` 刷新恢复。
- 活动 `avatar_task_id` 防重复提交。
- `resumePlan` 对 queued/generating/avatar_ready 的行为。

禁止继续在 Python 中手工复制一份 JS 状态机冒充前端测试。

---

## 5. R1-C：全部业务调用统一到 backendClient

### 5.1 修改页面

至少修改：

```text
src/views/VideoParser.vue
src/views/DigitalHuman.vue
src/views/TaskHistory.vue（仅在发现嵌套返回仍不统一时）
```

要求：

1. Python 业务调用统一使用：

```js
backendClient.call(moduleName, functionName, params)
```

2. 队列统一使用：

```js
queueSubmit()
queueStatus()
queueList()
```

3. 删除页面内部重复实现的：

```text
callPythonModule
callPythonPreview
unwrapPythonResult
```

4. `VideoParser.vue` 不得再出现：

```text
window.api.llm.sendMessage
window.api.python.call
```

5. `DigitalHuman.vue` 不得再出现业务层 `window.api.python.call`。

文件选择、打开 Finder、Electron 数据库等仅 Electron 才有的桌面能力可以继续使用 `window.api`，但必须做浏览器降级。

### 5.2 LLM 浏览器路径

真实模式下，改写和标题生成通过 `llmModule` 的 Python 接口调用，不再依赖 Electron 专用 LLM IPC。

如果 `llmModule` 的函数签名与页面不一致，只做最小适配，不新建第二个 LLM 客户端。

---

## 6. R1-D：把 workflowState 接入 VideoParser

### 6.1 页面必须真实导入

`VideoParser.vue` 必须导入并使用：

```js
STATES
getInitialState
transition
saveWorkflow
loadWorkflow
hasActiveAvatarTask
resumePlan
runPipeline
```

仅导入不调用不算完成。

### 6.2 手动模式

- 每个按钮只执行当前动作。
- 成功后写入 workflow 并解锁下一步。
- 失败后保存失败步骤和错误。
- 从失败步骤重试，不回到第一步。
- loading 期间按钮禁用，禁止重复收费/重复任务。

### 6.3 自动模式

点击“自动”后必须真正调用 `runPipeline()`，不能只滚动。

自动模式在以下情况暂停并显示明确原因：

- 真实模式缺少 LLM 配置。
- 真实模式缺少 TTS 配置。
- 真实模式 HeyGen 未连接。
- 未选择 Profile。
- 等待用户确认改写文案。

### 6.4 删除假入口

- 隐藏“脚本模式”。
- 删除假的 `publishVideo()` 成功提示。
- 第7步改名为“成片交付”。
- 只显示下载、打开、复制路径等真实能力。
- 未实现的平台发布显示“发布能力待接入”，不能显示成功。

---

## 7. R1-E：无付费 Fake Pipeline

### 7.1 增加测试模式

使用明确的开发环境变量开启：

```text
VITE_FAKE_E2E=1
```

要求：

- 生产构建默认关闭。
- 页面清楚显示“Fake E2E 测试模式”，不能伪装成真实 HeyGen。
- 测试模式不读取真实 HeyGen Key。
- 测试模式不扣积分。

### 7.2 Fake 改写和 Fake TTS

可以新建一个小型测试模块：

```text
python-service/modules/fakePipelineModule.py
```

只提供：

```python
def rewrite_text(text: str) -> dict
def synthesize_audio(text: str, output_dir: str) -> dict
```

要求：

- `rewrite_text` 返回稳定的固定改写结果。
- `synthesize_audio` 使用本机 ffmpeg 生成 2-4 秒有效 WAV/MP3。
- 音频必须能被 `ffprobe` 读取。
- 仅在 `VITE_FAKE_E2E=1` 使用。

### 7.3 Fake 数字人提交和轮询

第4步测试模式必须：

1. 把第3步的 `audio_path` 传给队列。
2. 使用 `primary_engine='fake_heygen'`。
3. 保存本地 `task_id`。
4. 每1秒轮询 `queueStatus(task_id)`。
5. 到 `succeeded` 后读取：

```text
result.output_file
result.provider_job_id
```

6. 写回：

```text
workflow.avatar_task_id
workflow.avatar_video_path
avatarVideo
```

7. 页面刷新后继续轮询同一个 task，不能重复提交。

### 7.4 合成连接

修复 `composeVideo()`：

```text
visualMode=heygen/fake_heygen -> videoFile 必须等于 avatarVideo
```

约束：

- HeyGen/Fake 模式没有 `avatarVideo` 时，合成按钮必须禁用并说明原因。
- 禁止传 `videoFile=null` 继续生成纯背景视频。
- 合成成功后保存 `final_video_path`。
- 最终文件必须通过 `ffprobe`。

---

## 8. 浏览器硬验收

启动：

```bash
cd /Users/a111/qingyu-clone
VITE_FAKE_E2E=1 npm run dev:renderer -- --host 127.0.0.1 --port 5173
python-service/venv/bin/python python-service/server.py --port 15888
```

用真实浏览器自动化完成：

1. 打开 `http://127.0.0.1:5173/#/`。
2. 确认显示 Fake E2E 测试模式。
3. 输入固定测试文案。
4. 点击改写，得到非空改写文案。
5. 点击生成声音，得到可播放音频。
6. 提交 Fake 数字人。
7. 页面显示本地 task_id 和 provider_job_id。
8. 轮询到 `avatar_ready`。
9. 页面出现数字人视频预览。
10. 生成最终视频。
11. 刷新页面，状态和路径仍存在。
12. 打开 `/task`，能找到同一个 task_id。

必须捕获：

- 浏览器 console errors。
- 未处理 Promise rejection。
- 4xx/5xx。
- 重复点击产生的重复任务。
- 状态机与 UI 显示不一致。

最终截图放到：

```text
output/playwright/r1/
```

---

## 9. 必跑命令

```bash
cd /Users/a111/qingyu-clone

git diff --check
npm run build:renderer
npm test

python-service/venv/bin/python -m py_compile \
  python-service/server.py \
  python-service/modules/*.py

python-service/venv/bin/python -m pytest -q python-service/tests
```

最终视频：

```bash
ffprobe -v error \
  -show_entries format=duration,size \
  -show_entries stream=codec_type,codec_name,width,height,sample_rate \
  -of json "最终视频绝对路径"
```

硬指标：

```text
pytest: 0 failed, 0 error
前端测试: 0 failed
浏览器: 0 console error
正式 jobs.db: 测试前后记录数不变
最终 MP4: H.264 + AAC + 720x1280 + 2-10 秒
```

---

## 10. 禁止假通过

以下任一情况发生，本轮必须汇报“未通过”：

- 只创建了 `workflowState.js`，页面没有使用。
- 自动模式仍只滚动页面。
- 测试重新实现一套状态机，而不执行真实 JS。
- Fake Provider 没有接收第3步音频。
- 页面只显示 task_id，没有轮询到终态。
- 数字人输出没有回填到第5步。
- HeyGen/Fake 模式使用纯黑底继续合成。
- 文件存在但 `ffprobe` 失败。
- 输出只有视频流，没有音频流。
- `pytest.skip()` 跳过本轮验收项。
- 测试向正式数据库增加了任务。
- 浏览器失败但只汇报 Electron 成功。
- `npm run build` 通过就声称端到端通过。

---

## 11. 提交纪律

1. 修改前先看每个目标文件的现有 `git diff`。
2. 只能覆盖本任务涉及的逻辑，保留用户未提交功能。
3. 不提交 `/tmp`、日志、SQLite、缓存、模型或真实 API Key。
4. 使用明确文件列表暂存，禁止 `git add .`。
5. 提交前再次运行全部必跑命令。

建议本轮允许修改：

```text
package.json
package-lock.json
vite.config.js
src/services/backendClient.js
src/services/workflowState.js
src/views/VideoParser.vue
src/views/DigitalHuman.vue
src/views/TaskHistory.vue
python-service/modules/apiQueueModule.py
python-service/modules/pointsModule.py
python-service/modules/heygenProviderModule.py
python-service/modules/fakeHeygenModule.py
python-service/modules/fakePipelineModule.py
python-service/modules/projectModule.py
python-service/tests/conftest.py
python-service/tests/test_queue_e2e.py
python-service/tests/test_round1_c1_c2_fake_heygen.py
前端测试文件
```

如确需修改清单外文件，先在最终报告说明原因，不要扩大重构。

---

## 12. 最终汇报格式

```markdown
# R1 结果
- 测试数据库隔离：通过/未通过
- backendClient 页面接入：通过/未通过
- workflowState 页面接入：通过/未通过
- Fake 音频驱动数字人：通过/未通过
- 轮询与刷新恢复：通过/未通过
- 最终视频合成：通过/未通过

# 真实产物
- local task_id：
- provider_job_id：
- audio_path：
- audio duration：
- avatar_video_path：
- avatar duration / resolution：
- final_video_path：
- final duration / resolution / codecs / size：
- fallback：无/有（原因）

# 测试
- npm run build:renderer：
- npm test：通过数/失败数
- pytest：通过数/失败数/跳过数
- 浏览器 E2E：通过/失败
- console error：数量
- jobs.db 测试前记录数：
- jobs.db 测试后记录数：

# 修改文件
- 逐个列出

# 未完成
- 逐条列出，不得写“后续优化”代替

# Git
- commit：
```

本轮结束后停止，不要继续 R2，也不要调用真实 HeyGen。
