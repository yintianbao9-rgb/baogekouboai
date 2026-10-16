# Claude Code 整改任务书 R3a：资源真实性与开箱资源

> 前置提交：`6eb48dd R2 fix2a: repair cold smoke Node ABI`  
> 当前结论：打包链路和 smoke 已通过；`npm run check:resources` 仍因 **18 个本地素材缺失**退出 1。  
> 本轮目标：让用户打开后有真实、可选、可追溯的起步资源，不能再把不存在的文件显示为“内置资源”。

## 0. 当前事实

资源检查当前缺失：

| 分类 | 缺失数 | 当前问题 |
|---|---:|---|
| 数字人预览 | 5 | `resources/avatars/manifest.json` 指向不存在的 MP4，页面显示“待导入素材” |
| BGM | 6 | manifest 指向不存在的 MP3 |
| 背景图 | 7 | manifest 指向不存在的 JPG |
| 远端声音 | 8 | MiniMax provider preset，可保留为远端资源，不算本地缺失 |
| 配置型模板 | 27 | 字幕、封面、文案等是 placeholder；本轮不把它们伪装成实际媒体 |

`npm run check:resources -- --strict` 对 remote preset / placeholder 也会失败，这是设计语义；本轮硬指标是**普通模式** `npm run check:resources` 退出 0，且 `missing=0`、`corrupt=0`。

## 1. 范围与非范围

本轮只处理：

1. `resources/avatars`、`resources/bgm`、`resources/backgrounds` 的真实资源、manifest、来源记录；
2. `electron/main/main.js` 的 `resources:list` 返回的可用性字段；
3. `src/views/DigitalHuman.vue` 中无法使用资源的展示和选择逻辑；
4. 资源真实性检查、对应测试、R3a 报告。

禁止：

- 不抓取抖音、影视、人像或音乐作为内置素材；
- 不使用可识别真人的人脸、声音、视频，除非项目内已有用户书面授权素材；
- 不调用付费 TTS / 数字人 API，不下载大模型；
- 不为了让检查通过而删除全部 manifest 条目，或把不存在文件改名为 placeholder；
- 不碰用户当前未提交的业务文件；
- 不提交 API Key、Cookie、用户上传视频、数据库、日志、`.app`、DMG 或 `output/`。

## 2. 最小可用资源基线

第一版不追求资源数量，追求“打开即可试”。最终至少满足：

| 类型 | 最低基线 | 规则 |
|---|---:|---|
| 数字人演示素材 | 3 | 720x1280、5-8 秒、H.264；只能使用授权或原创的非可识别演示形象；在 UI 明示“演示形象” |
| BGM | 3 | 20-60 秒 MP3；轻快、商务、温和三种情绪；可随产品重新分发的授权 |
| 背景图 | 3 | JPG/PNG；办公室、课程、生活方式三个场景；可随产品重新分发的授权 |
| 远端声音 | 保留现有 8 | 清晰标记为“需配置 MiniMax”，不宣称已内置样音 |
| 纯色背景、字幕、文案策略 | 保留现有配置 | 不计入本地媒体，但页面可正常选择 |

可以将当前 5 个数字人、6 个 BGM、7 个图片背景的 manifest 收缩到上述最小基线；不能留下无文件条目。

## 3. 授权与来源硬要求

每个新本地媒体文件必须有一条来源记录，新增：

```text
resources/ASSET_PROVENANCE.json
```

每项至少包含：

```json
{
  "resource_id": "bgm_business_tech",
  "file": "bgm/bgm_business_tech.mp3",
  "sha256": "...",
  "source_type": "original | user_authorized | redistributable_stock",
  "source_url": "https://... 或 original",
  "license": "明确的可再分发授权说明",
  "attribution_required": false,
  "retrieved_at": "2026-07-12",
  "notes": "为何可以随桌面应用分发"
}
```

只允许 `original`、`user_authorized`，或有**明确再分发权**的素材。找不到明确授权时，不下载、不入库，并在报告中列为 blocker。

## 4. Manifest 与 UI 合约

### 4.1 资源可用性

`resources:list` 为每一项返回：

```js
{
  ...item,
  file_path,
  exists,
  availability: exists ? 'local' : item.provider ? 'remote' : 'unavailable',
  selectable: exists || Boolean(item.provider)
}
```

规则：

- `local`：文件真实存在，可直接选中；
- `remote`：显示“需配置 Provider”，只进入 Provider 路径，不可伪装成本地预览；
- `unavailable`：不渲染为可选内置项，只显示一个明确的上传入口或错误状态。

### 4.2 数字人选择

修正 `DigitalHuman.vue`：

- 本地图片素材：写入 `customImage`；本地视频素材：写入 `customVideo`；不要把 MP4 塞进 `selectedImage`；
- 演示数字人要有 `demo: true` 与 `media_type: 'image' | 'video'`；UI 仅显示“演示形象”，不能暗示可克隆真人；
- 无文件 item 不得继续显示“待导入素材”卡片；应显示“上传你的授权照片/视频”入口；
- 不能因为资源缺失而让提交按钮、数字人生成或路由报错。

### 4.3 媒体约束

- Avatar MP4：H.264、720x1280、5-8 秒，单文件不超过 12MB；
- BGM：MP3、20-60 秒，单文件不超过 4MB；
- 背景：JPG/PNG，最长边不超过 1920，单文件不超过 2MB；
- 所有新增本地媒体总量不超过 60MB。

## 5. 资源检查改造

保留 `scripts/check-resources.mjs` 的现有退出码：

- 默认模式：只要 local asset 无 missing/corrupt 即 EXIT=0；
- `--strict`：remote/placeholder 仍返回非 0，这是预期，不允许在报告里写成通过。

补充检查：

1. 本地媒体存在且扩展名正确；
2. MP4/MP3 用 ffprobe 验证可解码、时长与编码；
3. 图片用平台可用工具验证可读；
4. 每个 local asset 在 `ASSET_PROVENANCE.json` 中恰好有一条记录；
5. provenance 的 SHA256 必须与文件一致；
6. manifest 不能再有 `availability=local` 但文件不存在的项。

新增或扩展测试，覆盖：

- 一个合法最小 resources fixture 默认检查 EXIT=0；
- local 文件缺失时 EXIT=1；
- remote voice 不因无 sample_file 变成 missing；
- provenance 缺失 / hash 不符时检查失败；
- `resources:list` 正确返回 local / remote / unavailable；
- `DigitalHuman` 对本地视频走 `customVideo`，不再写 `selectedImage`。

## 6. 验收命令

```bash
cd /Users/a111/qingyu-clone

git diff --check
npm test
python-service/venv/bin/python -m pytest -q python-service/tests

# 本地媒体完整性：必须 EXIT=0，missing=0，corrupt=0
npm run check:resources

# 严格模式预期因 remote/placeholder 返回非 0，报告必须如实写明
npm run check:resources -- --strict; test $? -ne 0

npm run smoke:cold
npm run smoke:packaged
```

人工界面验收：

1. 打开数字人页面，至少 3 个本地演示素材可见且可选择；
2. 选择本地视频后页面使用视频路径，不出现“待导入素材”；
3. 声音区域将远端音色标为需配置 Provider；
4. 背景与 BGM 选择器至少各有 3 个可用本地项；
5. 断开 Provider 后，本地资源浏览不报错，远端动作提示配置而不是假成功。

## 7. 报告与提交

新增：

```text
docs/R3_资源真实性与开箱资源报告.md
```

报告必须列出：新增文件、每个资源的许可证/来源、文件大小、SHA256、资源检查 JSON 摘要、默认检查结果、严格检查的预期失败原因、UI 截图和剩余 blocker。

提交只允许包含：资源文件、manifest、`ASSET_PROVENANCE.json`、相关检查/测试、必要 UI 合约改动、R3 报告。使用明确文件列表 `git add`。

建议提交信息：

```text
R3: ship verified starter resources and truthful availability
```

任何真实素材、授权或来源无法确认时，不允许提交“资源已补齐”的结论；报告标记为 blocked，并保留上传自有授权素材的路径。
