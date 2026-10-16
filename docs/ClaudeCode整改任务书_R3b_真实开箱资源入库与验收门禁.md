# Claude Code 整改任务书 R3b：真实开箱资源入库与验收门禁

> 前置：`9242310 docs: add R3b launch checklist (awaiting user-authorized assets)`。
>
> 当前结论：R3a 的文件完整性基础设施已通过，但产品验收未通过：本地数字人 `0`；3 个 BGM 为单音测试音；3 张背景为纯色块。不得把 R3a 标为资源交付完成。
>
> 本轮目标：建立不可绕过的 R3b 资源门禁，并在用户提供已授权真实素材后完成入库。没有素材时只完成门禁和文档，**不得伪造完成**。

## 1. 严格边界

1. 不抓取或内置抖音、影视、第三方真人、商业音乐、来源不明的图片或音频。
2. 只允许 `user_authorized` 或带明确随桌面应用再分发权的 `redistributable_stock`；本轮方案 A 默认只收 `user_authorized`。
3. 不提交授权原件、身份证号、联系方式、签名截图、API Key、Cookie、用户上传原文件以外的私密资料。仓库内 provenance 只保存脱敏授权编号、授权日期、授权范围和文件 SHA256。
4. 不删除 manifest 条目或改成 placeholder 来绕开最低基线；不得将正弦波、纯色块、黑屏、空白视频标为真实开箱资源。
5. 不碰当前未提交的业务文件；只允许改资源、manifest、provenance、资源检查与测试、数字人资源展示、R3b 文档。

## 2. 实施顺序

### 2.1 先做门禁（即使没有素材也必须完成）

为 `scripts/check-resources.mjs` 新增 `--profile starter`：

- 默认模式保持既有“本地文件完整性”语义，不得破坏。
- `--profile starter` 必须以非零退出，直到以下全部满足：
  - `avatars` 中至少 3 项：`media_type: video`、`demo: true`、`source_type: user_authorized`、实际文件存在；
  - `bgm` 中至少 3 项：`demo !== true`、`source_type: user_authorized`、`content_kind: music`，且三个 mood 覆盖 `calm`、`business`、`upbeat`；
  - `backgrounds` 中至少 3 项：`type: image`、`demo !== true`、`source_type: user_authorized`、`content_kind: real_scene`，且 `scene` 覆盖 `office`、`lifestyle`、`classroom`；
  - 上述 9 项都与 `ASSET_PROVENANCE.json` 恰好一一对应，且 SHA256 匹配；反向也必须校验：任何 provenance 本地资产必须被一个 manifest 引用，避免孤儿记录。
- 输出 JSON 新增 `starter_profile`：`passed`、`failures`、三类合格计数、缺失场景或情绪。失败信息必须具体到 resource id/字段。
- 不要试图通过自动听感/图像语义模型认定音乐或场景真实。机器只校验结构、编码、时长、尺寸、来源；真实性必须由人工验收截图和试听确认。

### 2.2 媒体约束

在 `--profile starter` 中校验：

| 资源 | 机器约束 |
|---|---|
| 数字人 | MP4、H.264、yuv420p、720x1280、5-8 秒、≤12MB |
| BGM | MP3、20-60 秒、≤4MB |
| 背景 | JPG/PNG、最长边≤1920、≤2MB |

失败必须阻止 `--profile starter`，但不得改变普通 `npm run check:resources` 的退出码语义。

### 2.3 用户素材到位后的入库

仅在素材与授权摘要齐备时执行：

1. 将 3 个授权半身竖版演示视频、3 条真实音乐、3 张真实场景图加入对应资源目录；保留 R3a 测试占位，但不把它们计入 starter profile。
2. 三个 manifest 新项必须包含 `source_type`、`demo`、`content_kind`；背景还须有 `scene`，BGM 必须有明确 `mood`。
3. provenance 每项记录 `source_type`、`source_url`（用户授权可写受控授权编号而不是个人链接）、`license`、`authorization_ref`、`authorized_at`、`redistribution_scope`、SHA256 和脱敏 notes。
4. UI 中默认只展示 `availability: local` 的资源；对于 starter 资源显示“演示形象/内置音乐/内置场景”，不出现“待导入素材”。选择 MP4 必须写 `customVideo`。

## 3. 测试

新增或扩展 `scripts/check-resources.test.mjs`，至少覆盖：

1. 当前 R3a resources：默认检查为 0，`--profile starter` 非 0，并列出 avatar/BGM/background failures；
2. 合法 3+3+3 fixture：`--profile starter` 为 0；
3. 缺少一个 avatar、一个 mood、一个 scene、provenance 孤儿记录、hash 不一致、错误编码/尺寸/时长分别非 0；
4. 测试 fixture 只能是测试 fixture，不能作为真实内置资源写入产品 manifest；
5. 数字人页面至少验证 3 个 local video resource 显示可选，选择后状态写入 `customVideo`。

执行并记录：

```bash
git diff --check
npm test
python-service/venv/bin/python -m pytest -q python-service/tests
npm run check:resources
npm run check:resources -- --profile starter
npm run check:resources -- --strict; test $? -ne 0
```

无真实素材时，第四条命令**预期失败**，报告必须写“blocked”，不得运行 cold smoke 后声称 R3b 已完成。真实素材入库、starter profile 通过后，再运行：

```bash
npm run smoke:cold
npm run smoke:packaged
```

## 4. 交付与验收

新增 `docs/R3b_真实开箱资源报告.md`，逐项列：资源 ID、用途、来源类型、脱敏授权编号、授权范围、尺寸/时长/编码、SHA256、人工试听/视觉结论、命令输出。

只有以下条件全部满足才允许提交 `R3b: ship user-authorized real starter resources`：

1. `npm run check:resources -- --profile starter` 退出 0；
2. 9 个资源均有完整 provenance 与授权摘要；
3. 人工验收确认 3 段可识别为正常半身口播、3 条为真实可用音乐、3 张为办公室/生活方式/课堂真实场景；
4. `npm test`、pytest、cold smoke、packaged smoke 全部通过；
5. `git status --short` 不含授权原件、私密文件、API Key、Cookie、用户数据库或构建产物。

若用户素材未到位，只提交“R3b 门禁”代码与报告，提交信息使用：

```text
R3b: enforce starter-resource acceptance gate
```
