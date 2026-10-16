# Claude Code 修改任务书：宝哥口播智能体端到端闭环 V2

更新时间：2026-07-10

项目路径：

```bash
/Users/a111/qingyu-clone
```

## 0. 给 Claude Code 的总任务

请在 `/Users/a111/qingyu-clone` 中修复宝哥口播智能体，让下面这条主链路在浏览器和 Electron 中都能真实走到底：

```text
抖音链接/本地视频
  -> 提取逐字稿
  -> AI 改写
  -> MiniMax/用户 API 音色生成音频
  -> HeyGen 使用该音频驱动数字人
  -> 轮询并下载数字人 MP4
  -> 本地叠加字幕、标题和可用背景
  -> 导出竖版 MP4
```

不要重写整个项目，不要继续扩展 LongCat、InfiniteTalk、阿里云或火山数字人，不要先做自动发布、支付、多用户 SaaS 和批量生产。

本次只完成一条可重复、可中断恢复、可验收的主链路。

## 1. 当前真实状态

以下结论已经在本机实测，不要再次把“能编译”当成“能走通”：

| 能力 | 当前状态 | 证据/问题 |
|---|---|---|
| 前端构建 | 可用 | `npm run build:renderer` 通过 |
| 抖音解析 | 可用但依赖平台状态 | 已从 45.7 秒抖音视频取得逐字稿 |
| 本地 ASR | 可用 | `faster-whisper` 可识别正常语音 |
| LLM 改写后端 | 可用 | `llmModule.sendMessage` 实测返回正常 |
| MiniMax TTS | 可用 | 已产生可播放 MP3 |
| 本地视频合成 | 部分可用 | 可生成 MP4，但大量 UI 参数没有生效 |
| 浏览器主工作台 | 不可闭环 | 改写、HeyGen、任务中心仍调用 `window.api` |
| 自动模式 | 未实现 | 只滚动页面，不执行下一步 |
| HeyGen | 不可验收 | 当前保存 Key 返回 401，且没有已保存 Profile |
| HeyGen 与配音 | 未连接 | MiniMax 音频没有传给 HeyGen |
| HeyGen 与剪辑 | 未连接 | 工作台不轮询，不把结果传给第 5 步 |
| 任务中心 | 有确定性 Bug | Electron IPC 调用了不存在的 `callModule()` |
| 导出 | 未完成 | 没有真正的保存/下载动作 |
| 发布 | 假功能 | 只弹“发布任务已提交” |
| 内置资源 | 大部分是清单占位 | 声音样音、数字人视频、图片背景、BGM 文件缺失 |

## 2. 本次验收边界

### 2.1 必须完成

1. 浏览器 `http://127.0.0.1:5173/#/` 能跑完整主流程。
2. Electron 中使用同一套业务调用代码，不能另写一套流程。
3. 用户在第 3 步生成的音频必须真的用于 HeyGen 数字人。
4. HeyGen 提交后必须显示任务 ID、状态、进度、失败原因。
5. HeyGen 完成后必须自动下载 MP4，并回填为第 5 步视频源。
6. 本地合成必须使用 HeyGen 视频，不能偷偷降级成纯黑底还提示成功。
7. 最终 MP4 必须能预览、下载/另存、打开文件位置。
8. 刷新页面后，进行中的任务能够恢复轮询。
9. 未实现功能必须明确禁用或隐藏，不能假装成功。
10. 必须新增真实的无付费端到端测试。

### 2.2 本次不做

- 不做抖音、视频号自动发布。
- 不做支付和充值闭环。
- 不做平台托管 HeyGen 额度。
- 不做多用户云端 SaaS。
- 不做 LongCat、InfiniteTalk、SadTalker 优化。
- 不下载新的大模型。
- 不补几十套背景、BGM、数字人素材。
- 不做批量矩阵号生产。

## 3. 架构决定

### 3.1 业务接口统一走 Backend Client

新增：

```text
src/services/backendClient.js
```

所有业务模块调用统一改成：

```js
await backendClient.call(moduleName, functionName, params)
```

调用策略：

- 浏览器：`POST http://127.0.0.1:15888/call`
- Electron：可以继续通过 `window.api.python.call`，但必须经过同一个结果归一化函数
- Electron 只额外负责文件选择、另存为、Finder 打开等系统能力
- Vue 页面不能再直接判断多层 `result.data.data`

统一结果规则：

```js
// 成功：直接返回 Python 模块的业务结果
const data = await backendClient.call(...)

// 失败：统一抛 BackendError
// error.message 是用户可读原因
// error.status 是 HTTP 状态码（如果有）
// error.code 是稳定错误码（如果有）
```

结果归一化必须兼容三种旧返回：

```js
{ success: true, data: payload }
{ success: true, task_id: '...' }
payload
```

如果业务 payload 是：

```js
{ success: false, error: '...' }
```

必须按失败处理，不能因为 Electron 传输成功就显示“连接成功”。

### 3.2 Python 服务是业务真相源

浏览器和 Electron 都使用同一套 Python/SQLite 数据。

新增或整理以下能力：

```text
python-service/modules/configModule.py
python-service/server.py
```

`configModule.py` 只允许读写白名单配置：

- LLM Base URL、Model、Key
- MiniMax Key、默认 Voice ID
- 抖音 Cookie 模式和浏览器类型
- 开发模式开关

敏感字段查询时只返回：

```json
{
  "configured": true,
  "masked": "sk-****1234"
}
```

不要把完整 Key 返回到前端，不要写进日志。

### 3.3 建立唯一流程状态机

主工作台状态必须明确：

```text
idle
parsing
transcript_ready
rewriting
script_ready
synthesizing
audio_ready
avatar_submitting
avatar_queued
avatar_generating
avatar_ready
composing
video_ready
exported
failed
```

每次状态变化都保存：

```json
{
  "project_id": "...",
  "status": "avatar_generating",
  "source_text": "...",
  "script_text": "...",
  "audio_path": "...",
  "audio_duration": 0,
  "avatar_task_id": "...",
  "avatar_video_path": "...",
  "final_video_path": "...",
  "last_error": null,
  "updated_at": "..."
}
```

优先复用 `projectModule.py`；如果现有结构不合适，只做最小扩展，不新建第二套项目数据库。

## 4. 分阶段修改任务

## C1：修复统一调用契约

### 修改文件

```text
src/services/backendClient.js（新增）
src/views/VideoParser.vue
src/views/DigitalHuman.vue
src/views/TaskHistory.vue
src/views/Settings.vue
src/views/VoiceClone.vue
electron/main/main.js
electron/main/preload.js
```

### 必做内容

1. 所有业务 Python 调用改用 `backendClient.call()`。
2. 删除页面里各自实现的 `callPythonModule()`、`pyCall()` 等重复逻辑。
3. 修复 `electron/main/main.js` 中不存在的 `callModule()`：
   - 队列 IPC 可以直接调用已经存在的 `callPythonModule()`；或
   - 队列页面也统一改走 `backendClient.call()`，删除重复 IPC。
4. `TaskHistory.vue` 统一使用 `task_id`，不要混用 `id`。
5. 修复 HeyGen 配置页所有嵌套返回误判：
   - `test_connection` 返回 401 时必须显示失败。
   - `list_avatar_profiles` 必须真实显示列表。
   - `list_avatars` 和 `list_voices` 必须读取真实业务 payload。
6. “清除 HeyGen Key”必须调用后端删除接口，不能只清前端内存。

### C1 验收

```text
[ ] 浏览器点击“一键改写”不再出现 window.api.llm 错误
[ ] 浏览器能读取 HeyGen 状态和 Profile
[ ] 无效 HeyGen Key 显示红色“连接失败/401”
[ ] /task 能加载任务历史
[ ] 任务列表 rowKey、详情 ID、轮询 ID 全部统一为 task_id
```

## C2：把工作台改成真实流程状态机

### 修改文件

```text
src/views/VideoParser.vue
python-service/modules/projectModule.py
```

### 必做内容

1. 手动模式：每一步只执行当前按钮对应动作，成功后解锁下一步。
2. 自动模式：实现真正的 `runPipeline()`，按状态依次执行，不只是滚动。
3. 自动模式遇到以下情况必须暂停：
   - 缺少 LLM 配置
   - 缺少 TTS 配置
   - HeyGen 未连接
   - 未选择 HeyGen Profile
   - 用户需要确认改写文案
4. 删除或禁用“脚本模式”，在真正实现前不能显示为可用入口。
5. 页面刷新时读取最近项目：
   - 如果任务仍在生成，恢复轮询。
   - 如果音频已完成，不重复调用收费 TTS。
   - 如果 HeyGen 视频已完成，不重复提交收费任务。
6. 所有按钮根据状态设置 `disabled/loading`，禁止重复点击产生多份收费任务。

### C2 验收

```text
[ ] 手动模式每一步成功后进入下一步
[ ] 自动模式会实际调用下一步
[ ] 刷新页面不会重复提交 TTS 或 HeyGen
[ ] 同一项目最多只有一个活动 HeyGen task_id
[ ] 失败后能从失败步骤重试，不必从第一步重跑
```

## C3：HeyGen 使用用户真实音频

### 修改文件

```text
python-service/modules/heygenProviderModule.py
python-service/modules/apiQueueModule.py
src/views/VideoParser.vue
src/views/DigitalHuman.vue
```

### 技术要求

HeyGen V3 `POST /v3/videos` 支持预录音频输入。官方参考：

```text
https://developers.heygen.com/reference/create-video
```

实现两种明确模式：

```text
audio 模式：使用第 3 步生成的 MiniMax/用户 API 音频（本项目默认）
text 模式：使用 HeyGen Voice ID 直接读文案（备用）
```

默认必须使用 `audio` 模式。

### 必做内容

1. 新增音频资产上传函数，例如：

```python
def upload_audio_asset(audio_file: str, user_id: str | None = None) -> dict:
    """上传本地音频到 HeyGen，返回 audio_asset_id 或可用 audio_url。"""
```

2. `submit_video()` 必须真正使用 `audio_file`：

```python
def submit_video(
    script_text="",
    audio_file="",
    avatar_id="",
    voice_id="",
    drive_mode="audio",
    ...
):
```

3. `drive_mode == "audio"` 时：
   - 校验音频存在、时长大于 1 秒。
   - 上传音频资产。
   - 请求体使用 `audio_asset_id` 或官方支持的 `audio_url`。
   - 不得静默改回 text 模式。
4. `drive_mode == "text"` 时才要求 `voice_id`。
5. 队列参数必须保存：

```json
{
  "drive_mode": "audio",
  "audio_file": "...",
  "avatar_id": "...",
  "aspect_ratio": "9:16"
}
```

6. API Key、音频内容和授权 URL 不能写入日志。
7. HeyGen 请求失败不得切换到阿里云、LongCat 或其他收费引擎。

### C3 验收

```text
[ ] 第 3 步 audio_path 被传入 HeyGen 队列
[ ] 缺少音频时 audio 模式立即失败，不扣费、不提交
[ ] text 模式和 audio 模式在任务记录中可区分
[ ] MiniMax 自定义音色不会被 HeyGen Voice ID 替换
[ ] HeyGen 失败后不会静默切换 Provider
```

## C4：提交、轮询、恢复和结果回填

### 修改文件

```text
python-service/modules/apiQueueModule.py
python-service/modules/heygenProviderModule.py
src/views/VideoParser.vue
src/views/DigitalHuman.vue
src/views/TaskHistory.vue
```

### 必做内容

1. 工作台提交 HeyGen 后立即保存 `task_id`。
2. 每 3-5 秒查询一次本地队列状态，不要让前端直接高频请求 HeyGen。
3. 支持状态：

```text
queued / running / succeeded / failed / cancelled / expired
```

4. 成功时从 `job.result.output_file` 读取本地 MP4，写入：

```js
avatarVideo.value = output_file
```

5. 第 5 步视频源必须显示 HeyGen 文件名和可播放预览。
6. 失败时显示用户可理解的原因：
   - API Key 无效
   - Avatar 不存在/无权限
   - 音频上传失败
   - 额度不足
   - 并发超限
   - 内容审核失败
   - 网络失败
   - 超时
7. 页面卸载时清理前端定时器，但后台任务继续。
8. 页面重新打开时根据 `task_id` 恢复轮询。
9. 任务中心必须能打开成片、复制路径、在 Finder 中显示。

### C4 验收

```text
[ ] 工作台显示真实 task_id
[ ] 状态变化在工作台和任务中心一致
[ ] HeyGen 成功后第 5 步自动出现视频
[ ] 刷新页面后继续显示原任务进度
[ ] 失败原因不是笼统的“未知错误”
```

## C5：本地剪辑和导出只保留真实能力

### 修改文件

```text
python-service/modules/videoComposeModule.py
src/views/VideoParser.vue
python-service/server.py
electron/main/main.js
electron/main/preload.js
```

### 必做内容

1. `videoComposeModule.compose()` 新增音频来源：

```text
audioMode = "video"：保留 HeyGen 视频自带音频
audioMode = "external"：使用指定 audioFile 替换视频音频
```

2. HeyGen 主线默认 `audioMode="video"`，避免音画再次漂移。
3. 当选择 HeyGen 时，如果 `avatarVideo` 不存在，禁止合成。
4. 不得在 HeyGen 模式下偷偷退化为纯黑底视频并提示成功。
5. 如果触发最简降级输出，返回：

```json
{
  "fallback": "minimal",
  "warning": "..."
}
```

前端必须显示黄色警告，不能显示普通成功。

6. 让以下已展示参数真实生效，否则从界面隐藏：
   - 字幕开关
   - 字幕样式
   - 人声音量
   - BGM 开关和音量（只有真实文件存在才显示）
   - 纯色背景
7. 暂时隐藏或禁用：
   - 自动混剪
   - 自动剪静音
   - 不存在的图片背景
   - 没有实体文件的 BGM
   - 封面裁剪
8. 字幕时间优先使用 ASR segments；不得只按字符数平均分配。
9. 实现真实导出：
   - Electron：另存为对话框。
   - 浏览器：提供下载接口和下载按钮。
10. 导出前使用 `ffprobe` 校验：
    - 有视频流。
    - 有音频流。
    - 竖版尺寸为 720x1280 或 1080x1920。
    - 时长与数字人源视频误差不超过 0.3 秒。

### C5 验收

```text
[ ] 合成输入确实是 HeyGen MP4
[ ] 合成后口型与声音不因二次替换产生漂移
[ ] 字幕样式选择可见生效
[ ] 缺失资源不会出现在下拉框
[ ] 浏览器能下载最终 MP4
[ ] Electron 能另存最终 MP4
[ ] ffprobe 验收全部通过
```

## C6：移除假完成和建立硬验收

### 修改文件

```text
src/views/VideoParser.vue
python-service/tests/
tests/（如新增前端测试目录）
package.json
```

### UI 收口

1. 删除或禁用当前假的 `publishVideo()`。
2. 第 7 步暂时改为“成片交付”，只保留：
   - 下载视频
   - 打开视频
   - 打开文件位置
   - 复制路径
3. 未接入发布平台时明确显示“发布能力待接入”，不能弹成功。
4. “自动”“手动”只有真实差异；“脚本”入口未实现就隐藏。

### 测试要求

新增两层测试。

#### A. 默认无付费测试

使用 Fake HeyGen Provider：

- 输入固定测试音频和头像配置。
- Fake Provider 返回 fixture MP4。
- 完整跑过状态机、队列、结果回填、合成、导出。
- 不访问真实 HeyGen，不消耗积分。

必须覆盖：

```text
[ ] backendClient 解包 direct/nested/success/failure 四种返回
[ ] 无效业务 success=false 不会被传输层 success=true 掩盖
[ ] 自动模式完整推进
[ ] 页面刷新恢复 task_id
[ ] 重复点击不会重复提交
[ ] HeyGen 输出回填到 videoFile
[ ] 最终文件存在且 ffprobe 合格
[ ] /task 能显示任务
[ ] 假发布按钮不存在
```

#### B. 真实 HeyGen 付费验收

默认禁止执行。只有显式设置时才能运行：

```bash
RUN_PAID_HEYGEN_E2E=1
```

真实验收只生成 8-10 秒：

```text
文案 -> MiniMax 音频 -> HeyGen 音频驱动 -> 下载 -> 字幕包装 -> 最终 MP4
```

测试完成必须记录：

- 本地 task_id
- HeyGen provider_job_id
- 输入音频时长
- HeyGen 视频时长
- 最终视频时长
- 输出尺寸
- 音频流/视频流
- 输出文件绝对路径
- 是否发生 fallback

任何一项缺失都不能写“端到端通过”。

## 5. 测试与命令

Claude Code 每完成一个 C 阶段，就运行该阶段相关测试；不要等最后一次性测试。

### 5.1 前端

```bash
cd /Users/a111/qingyu-clone
npm run build:renderer
```

新增前端测试后还要运行：

```bash
npm test
```

### 5.2 Python

环境统一到 Python 3.11；不要继续以系统 Python 3.14 作为交付基线。

```bash
cd /Users/a111/qingyu-clone/python-service
source venv/bin/activate
python --version
python -m py_compile server.py modules/*.py
pytest -q
```

如果现有 venv 不是 Python 3.11，先创建新环境，不要覆盖旧环境：

```bash
python3.11 -m venv venv311
source venv311/bin/activate
pip install -r requirements.txt
pip install pytest
```

### 5.3 本地服务

```bash
cd /Users/a111/qingyu-clone
python-service/venv311/bin/python python-service/server.py --port 15888
npm run dev:renderer -- --host 127.0.0.1
```

检查：

```bash
curl http://127.0.0.1:15888/health
curl -I http://127.0.0.1:5173/
```

### 5.4 浏览器验收

必须用真实浏览器自动化，不只读代码：

```text
1. 打开 http://127.0.0.1:5173/#/
2. 粘贴测试链接或上传 fixture 视频
3. 点击提取
4. 点击改写
5. 生成测试音频
6. 选择 Fake HeyGen Profile
7. 提交任务
8. 等待 avatar_ready
9. 生成最终视频
10. 下载 MP4
11. 打开 /task 查看同一 task_id
```

测试必须捕获：

- 页面控制台错误
- 未处理 Promise rejection
- 后端 4xx/5xx
- 按钮重复提交
- 状态不一致

## 6. 阶段提交要求

不要把所有修改堆在一个提交里。建议顺序：

```text
C1 fix: unify backend client and response contract
C2 fix: add persistent workflow state machine
C3 feat: drive HeyGen with generated audio
C4 fix: poll and restore avatar jobs
C5 feat: compose and export real avatar video
C6 test: add anti-fake-pass end-to-end acceptance
```

每个阶段提交前必须：

1. 查看 `git diff --check`。
2. 只提交本阶段文件。
3. 不覆盖用户现有未提交修改。
4. 在回复里列出修改文件、测试命令、测试数量和残留问题。

## 7. 禁止假通过

以下情况一律不能写“已完成”或“全部跑通”：

- 只运行了 `npm run build:renderer`。
- 只运行了 Python 编译。
- HeyGen 数据库里有 Key，但没有测试连接。
- Provider 测试只有 `configured=true`，没有输出 MP4。
- 数字人失败后用纯黑底视频继续合成。
- 测试脚本跳过数字人步骤后仍打印“Pipeline 跑通”。
- 页面只显示 task_id，没有轮询到终态。
- 输出文件存在，但没有检查音频流、视频流、时长和尺寸。
- 浏览器失败但只在 Electron 中验收，或反过来。
- 发布按钮只弹提示，没有真实平台接口。

## 8. 最终交付格式

Claude Code 完成后必须按下面格式汇报：

```markdown
# 完成范围
- C1：通过/未通过
- C2：通过/未通过
- C3：通过/未通过
- C4：通过/未通过
- C5：通过/未通过
- C6：通过/未通过

# 真实链路结果
- 输入来源：
- transcript 字数：
- TTS 音频：路径 / 时长
- HeyGen task_id：
- HeyGen provider_job_id：
- HeyGen 视频：路径 / 时长 / 尺寸
- 最终视频：路径 / 时长 / 尺寸 / 文件大小
- fallback：无/有（原因）

# 测试
- 前端构建：
- Python 测试：多少通过、多少失败
- 浏览器 E2E：多少通过、多少失败
- ffprobe：音视频流、尺寸、时长

# 未完成
- 逐条列出，不得省略
```

## 9. 第一轮只执行到哪里

第一轮不要直接跑真实付费 HeyGen。

第一轮只完成：

```text
C1 + C2 + Fake HeyGen E2E
```

第一轮验收通过后，再执行：

```text
C3 + C4 + 8-10 秒真实 HeyGen 付费验收
```

真实 HeyGen 通过后，最后执行：

```text
C5 + C6 + 最终交付验收
```

这样可以先证明系统编排正确，再消耗外部额度。
