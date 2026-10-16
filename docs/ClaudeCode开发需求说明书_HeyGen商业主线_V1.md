# Claude Code 开发需求说明书：宝哥口播智能体 HeyGen 商业主线 V1

更新时间：2026-07-04

## 1. 结论

当前项目已经不是空壳，已经具备「提取文案 → 改写文案 → 语音合成/音色接入 → 数字人生成 → 视频剪辑 → 导出 → 发布」的前端骨架，也有积分、任务队列、内置资源、Python 服务、MiniMax 音色插件雏形。

下一阶段不要继续把 LongCat / InfiniteTalk 当主线。它们可以保留为研发实验引擎，但第一版商业化主链路必须切到 HeyGen：

- HeyGen 负责数字人生成和口型同步。
- 本项目负责文案、音频、字幕、封面、剪辑、任务队列、成本记录、用户工作流。
- 第一阶段采用 BYOK：用户自己填写 HeyGen API Key、Avatar ID、Voice ID，平台不先垫付生成成本。
- 后续再做平台托管额度、积分套餐和自研降本引擎。

## 2. 当前代码基线

项目路径：

```bash
/Users/a111/qingyu-clone
```

技术栈：

- 前端：Vue 3 + Vite + Ant Design Vue
- 桌面端：Electron
- 后端本地服务：FastAPI Python 服务，端口 `15888`
- 本地数据库：`better-sqlite3` + Python sqlite
- 队列：`python-service/modules/apiQueueModule.py`

已经存在的关键页面：

- `/`：`src/views/VideoParser.vue`，主工作台，7 步口播流程
- `/digital-human`：`src/views/DigitalHuman.vue`，数字人生成页
- `/voice-clone`：`src/views/VoiceClone.vue`，语音克隆/外部音色 API 接入页
- `/task`：`src/views/TaskHistory.vue`，任务历史
- `/settings`：`src/views/Settings.vue`，配置页
- `/account`：`src/views/Account.vue`，积分/会员页

已经存在的能力：

- 抖音链接解析入口，本地视频上传 ASR 入口
- LLM 改写文案入口
- MiniMax TTS、MiniMax 克隆音色、外部 API 音色插件雏形
- 数字人任务队列、积分预扣、失败退款
- LongCat / InfiniteTalk / 阿里云 / 火山等数字人执行器雏形
- 内置资源 manifest：声音、数字人、字幕样式、背景、BGM、模板

当前最主要问题：

- 数字人主引擎仍默认 LongCat，和商业化方向冲突。
- HeyGen 没有被做成正式 Provider。
- 没有 HeyGen API Key / Avatar ID / Voice ID 的用户级绑定。
- 队列引擎链路仍按 `longcat_cloud -> aliyun720 -> aliyun480 -> sadtalker` 设计。
- 前端没有清楚地区分「HeyGen 商业主线」和「本地/云端实验引擎」。
- 任务历史没有 provider 成本、外部 job_id、下载地址、失败原因等 HeyGen 关键字段。

## 3. 产品方向

这个软件不要定位成「数字人模型测试工具」，要定位成：

> 给有经验但不会表达的人，用 AI 自动做口播内容资产的工作台。

用户打开后必须能完成一条视频：

1. 粘贴对标视频链接或上传本地视频
2. 提取逐字稿
3. 改写成自己的口播文案
4. 选择声音或接入自己的 TTS 音色
5. 选择 HeyGen 数字人或绑定自己的 HeyGen Avatar
6. 生成数字人口播视频
7. 自动加字幕、标题、封面、BGM
8. 导出成抖音/视频号可发的竖版成片

## 4. 第一阶段目标

实现一个可演示、可收费、可继续扩展的 HeyGen Provider MVP。

### P0 必须完成

1. 新增 HeyGen Provider 模块
2. 新增用户 HeyGen 配置管理
3. 数字人页默认切到 HeyGen
4. 主工作台「口播形象」支持选择 HeyGen
5. 任务队列支持 HeyGen 提交和轮询
6. 生成结果能下载/保存到本地项目目录
7. 任务历史能看见 HeyGen 任务状态
8. 保留 LongCat / InfiniteTalk，但降级为「实验引擎」

### P1 再做

1. HeyGen Avatar 列表自动拉取
2. HeyGen Voice 列表自动拉取
3. Webhook 回调
4. 成本估算和积分映射
5. 平台托管额度
6. 多用户 SaaS 后端
7. 批量生成

## 5. 后端开发任务

### 5.1 新增 `python-service/modules/heygenProviderModule.py`

必须提供这些函数：

```python
def get_status(user_id: str = None) -> dict:
    """检查 HeyGen 配置是否完整，不直接暴露 API Key。"""

def save_account(api_key: str, account_name: str = "HeyGen", user_id: str = None) -> dict:
    """保存用户 HeyGen API Key。第一版可存在本地 sqlite，后续要加密。"""

def list_avatars(user_id: str = None) -> dict:
    """调用 HeyGen API 拉取 avatar 列表。失败时返回清晰错误。"""

def list_voices(user_id: str = None) -> dict:
    """调用 HeyGen API 拉取 voice 列表。"""

def save_avatar_profile(name: str, avatar_id: str, voice_id: str = "", aspect_ratio: str = "9:16", user_id: str = None) -> dict:
    """保存一个可复用的 HeyGen 数字人配置。"""

def list_avatar_profiles(user_id: str = None) -> dict:
    """列出用户保存的 HeyGen 数字人配置。"""

def submit_video(script_text: str = "", audio_file: str = "", avatar_id: str = "", voice_id: str = "", title: str = "", aspect_ratio: str = "9:16", user_id: str = None) -> dict:
    """提交 HeyGen 视频生成任务，返回 provider_job_id。支持文本驱动，后续再支持上传音频。"""

def get_video_status(provider_job_id: str, user_id: str = None) -> dict:
    """轮询 HeyGen 任务状态，返回 processing/completed/failed 和 video_url。"""

def download_video(video_url: str, output_dir: str, filename: str = "") -> dict:
    """下载 HeyGen 成片到本地，返回 output_file。"""
```

第一版可以只支持「文本 + avatar_id + voice_id」生成，暂时不强求上传音频驱动。原因：先跑通商业闭环，别一开始卡在音频上传兼容。

### 5.2 新增本地表

可以在 `heygenProviderModule.py` 内部维护 sqlite，建议路径：

```bash
~/Library/Application Support/qingyu-clone/provider_accounts.db
```

表结构建议：

```sql
CREATE TABLE IF NOT EXISTS provider_accounts (
  id TEXT PRIMARY KEY,
  user_id TEXT DEFAULT '',
  provider TEXT NOT NULL,
  account_name TEXT,
  api_key TEXT NOT NULL,
  status TEXT DEFAULT 'active',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS heygen_avatar_profiles (
  id TEXT PRIMARY KEY,
  user_id TEXT DEFAULT '',
  name TEXT NOT NULL,
  avatar_id TEXT NOT NULL,
  voice_id TEXT DEFAULT '',
  aspect_ratio TEXT DEFAULT '9:16',
  preview_url TEXT DEFAULT '',
  metadata_json TEXT DEFAULT '{}',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS provider_usage_logs (
  id TEXT PRIMARY KEY,
  user_id TEXT DEFAULT '',
  provider TEXT NOT NULL,
  provider_job_id TEXT,
  local_job_id TEXT,
  status TEXT,
  estimated_seconds REAL DEFAULT 0,
  estimated_cost_usd REAL DEFAULT 0,
  request_json TEXT DEFAULT '{}',
  response_json TEXT DEFAULT '{}',
  created_at TEXT DEFAULT CURRENT_TIMESTAMP
);
```

注意：

- API Key 不能写到日志。
- 前端展示时只能显示 masked key，比如 `sk-****abcd`。
- 后续再做系统 Keychain 加密，第一版先本地 sqlite 跑通。

### 5.3 改 `python-service/modules/apiQueueModule.py`

当前数字人链路：

```python
ENGINE_CHAIN = {
    "digital_human": ["longcat_cloud", "aliyun720", "aliyun480", "sadtalker"],
    "default": ["primary"],
}
```

需要改为：

```python
ENGINE_CHAIN = {
    "digital_human": ["heygen", "longcat_cloud", "aliyun720", "aliyun480", "sadtalker"],
    "default": ["primary"],
}
```

但注意：第一版不要默认自动 failover 到 LongCat。建议逻辑：

- 如果用户明确选择 `heygen`，HeyGen 失败后任务直接失败，提示用户检查 Key / Avatar / Voice / 余额。
- LongCat、InfiniteTalk、阿里云只放在「实验引擎」高级开关里。
- 不要悄悄切引擎，因为不同引擎成本、效果和授权都不一样。

`_do_dispatch()` 增加：

```python
if feature_key == "digital_human" and engine == "heygen":
    hp = importlib.import_module("heygenProviderModule")
    return hp.generate_digital_human_job(**params)
```

在 `heygenProviderModule.py` 提供包装函数：

```python
def generate_digital_human_job(script_text="", audio_file="", avatar_id="", voice_id="", output_dir="", title="", aspect_ratio="9:16", user_id=None):
    submit = submit_video(...)
    # 轮询直到 completed/failed，建议最多 30 分钟
    # completed 后 download_video
    return {"output_file": "...", "provider": "heygen", "provider_job_id": "..."}
```

### 5.4 改 `humanModule.py`

不要删除 LongCat / InfiniteTalk 代码，但要调整定位：

- `heygen` 作为推荐路径
- `longcat_cloud` 标记为实验路径
- `infinitetalk` 标记为实验路径
- 阿里云标记为高成本兜底，不默认使用

如果保留 `generateDigitalHuman()` 入口，要支持：

```python
model_version == "heygen"
```

## 6. 前端开发任务

### 6.1 改 `src/views/DigitalHuman.vue`

当前问题：

- 页面标题是「云端 GPU 口播生成」
- 默认 `engine = 'longcat_cloud'`
- LongCat 被标记为推荐

需要改成：

- 页面标题：`数字人生成`
- 副标题：`HeyGen 商业主线 · 支持绑定自己的 Avatar / Voice`
- 默认 `engine = 'heygen'`
- 引擎选择顺序：
  1. HeyGen，推荐
  2. LongCat，实验
  3. InfiniteTalk，实验
  4. 阿里云万相，高成本兜底
  5. 火山引擎，备份通道

新增 HeyGen 配置区：

- API Key 输入框
- 保存/测试连接按钮
- Avatar ID 输入框
- Voice ID 输入框
- 名称输入框，比如「宝哥数字人」
- 保存为常用数字人按钮
- 已保存数字人列表
- 一键选择某个 HeyGen 数字人

生成时传参：

```js
params: {
  script_text: ttsText.value || ttsPreviewText.value || '',
  audio_file: audio,
  image_or_video: image,
  output_dir: outDir,
  avatar_id: selectedHeygenAvatarId.value,
  voice_id: selectedHeygenVoiceId.value,
  title: title || 'HeyGen数字人口播',
  aspect_ratio: '9:16'
}
primary_engine: 'heygen'
```

第一版允许 `image_or_video` 不参与 HeyGen 生成。HeyGen 依赖的是后台 Avatar ID，不是本地图片视频。

### 6.2 改 `src/views/VideoParser.vue`

当前「口播形象」有：

- 真人视频
- 照片驱动
- 无人物

需要改为：

- HeyGen 数字人，推荐
- 真人视频
- 无人物
- 实验引擎，折叠高级选项

用户选择 HeyGen 后：

- 可以选择已保存的 HeyGen 数字人
- 如果没有配置，按钮跳到 `/digital-human`
- 生成流程里第 4 步调用 HeyGen，而不是跳去照片驱动页

### 6.3 改 `src/views/VoiceClone.vue`

这个页面已有 API 音色插件雏形，不要重做。

只需要补：

- 保存成功后隐藏完整 API Key，只显示 masked。
- MiniMax API 音色保存后，主工作台声音列表能稳定出现。
- 给 HeyGen Voice ID 做说明：HeyGen 的 Voice ID 属于数字人生成配置，不放在 MiniMax TTS 音色里混淆。

### 6.4 改 `src/views/TaskHistory.vue`

增加展示字段：

- provider
- provider_job_id
- engine
- cost_points
- estimated_cost
- output_file
- error
- engines_tried

任务失败时提示要具体：

- API Key 错误
- Avatar ID 不存在
- Voice ID 不存在
- HeyGen 余额不足
- HeyGen 并发限制
- 生成超时

## 7. Electron / IPC

当前通用 Python 调用已经够用：

```js
window.api.python.call(moduleName, functionName, params)
```

第一版不必新增专门 IPC。前端直接调用：

```js
window.api.python.call('heygenProviderModule', 'save_account', {...})
window.api.python.call('heygenProviderModule', 'list_avatar_profiles', {...})
window.api.python.call('heygenProviderModule', 'save_avatar_profile', {...})
```

如果后续要做更规范 API，可以再在 `preload.js` 暴露：

```js
heygen: {
  saveAccount,
  listAvatars,
  listVoices,
  saveAvatarProfile,
  listAvatarProfiles
}
```

## 8. 成本和商业规则

第一版先 BYOK，原则：

- 用户自己填 HeyGen API Key。
- 用户自己的 HeyGen 账号承担生成成本。
- 我们的软件积分只收「工具服务费」或暂时不扣。
- 不要把 HeyGen 成本混进我们的积分池，除非平台托管额度上线。

建议第一版积分：

- HeyGen BYOK 生成：0 积分或 1 积分服务费
- MiniMax TTS：按当前系统逻辑
- 本地导出/字幕/封面：可免费
- 后续平台托管：再按分钟折算积分

## 9. 隐私和授权

必须在 UI 文案中明确：

- 用户只能上传/绑定自己有授权的形象、声音和数字人。
- API Key 只保存在本地，第一版不上传到我们的服务器。
- 如果未来做云端 SaaS，API Key 必须加密存储，并支持用户随时删除。

不要自动发布用户视频，不要自动外发账号内容。

## 10. 验收标准

### 10.1 功能验收

1. 用户打开 `/digital-human`
2. 默认看到 HeyGen 是推荐引擎
3. 输入 HeyGen API Key，保存成功
4. 输入 Avatar ID、Voice ID，保存为「宝哥数字人」
5. 输入一段 10 秒口播文案
6. 提交 HeyGen 任务
7. 前端出现任务 ID、进度和状态
8. 生成完成后下载 MP4 到本地
9. 页面能播放/打开/复制路径
10. `/task` 能看到该任务

### 10.2 回归验收

这些原能力不能坏：

- `/` 主工作台能打开
- `/voice-clone` 能列出预设声音
- API 音色保存后能出现在声音列表
- 链接提取失败时，本地上传 ASR 入口还在
- 无人物模式还能进入视频合成
- dev mode 仍能跳过积分

### 10.3 命令验收

```bash
cd /Users/a111/qingyu-clone
npm run build:renderer
```

Python 侧至少跑：

```bash
cd /Users/a111/qingyu-clone/python-service
source venv/bin/activate
python -m py_compile modules/heygenProviderModule.py modules/apiQueueModule.py modules/humanModule.py
python server.py --port 15888
```

如果已有测试环境，再跑：

```bash
cd /Users/a111/qingyu-clone/python-service
source venv/bin/activate
python tests/validate_manifests.py
python tests/test_queue_e2e.py
```

## 11. 不要做的事

这次不要做：

- 不要继续下载 LongCat / InfiniteTalk 大模型
- 不要默认启用阿里云 0.9 元/秒方案
- 不要重写整个前端
- 不要新建一套无关 SaaS 后端
- 不要把 API Key 打进日志
- 不要让任务失败后静默切换到另一个高成本引擎
- 不要把 HeyGen Video Agent 当默认路线

## 12. 建议开发顺序

第一步：后端 HeyGen Provider

- 新增 `heygenProviderModule.py`
- 跑通保存 key、保存 profile、提交任务、轮询、下载

第二步：数字人页改造

- 默认 HeyGen
- 新增 HeyGen 配置和 profile 列表
- 提交队列时传 HeyGen 参数

第三步：队列接入

- `apiQueueModule.py` 支持 `engine == "heygen"`
- 任务结果保存 provider 信息

第四步：主工作台接入

- 第 4 步口播形象选择 HeyGen profile
- 能从主流程直接提交 HeyGen 生成

第五步：任务历史和错误提示

- 让用户知道卡在哪里
- 不要只显示 `failed`

第六步：做 10 秒真实样片验收

- 不跑 60 秒，不跑完整版
- 先跑 10 秒，确认 API、口型、下载、成片路径都通

## 13. 给 Claude Code 的一句话任务

请在 `/Users/a111/qingyu-clone` 里，把现有宝哥口播智能体从「LongCat 云端实验主线」改造成「HeyGen Provider 商业主线 MVP」。

要求：保留现有 7 步工作台、语音 API 插件、任务队列、积分系统和资源库；新增 HeyGen Provider、HeyGen 数字人配置、任务提交/轮询/下载；默认数字人引擎改为 HeyGen；LongCat/InfiniteTalk 降级为高级实验引擎；最后用构建和 Python 编译验证。

