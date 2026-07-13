# R3b 真实开箱资源门禁 — 设计文档

> 日期:2026-07-13
> 范围:无素材分支,只交付 starter profile gate + 测试 + 报告
> 前置:`9242310 docs: add R3b launch checklist (awaiting user-authorized assets)`

## 0. 上下文

R3a(7b9178c)只交付了**基础设施**:manifest schema、文件存在/编码校验、provenance SHA256 校验、UI `availability: local` 合约。**产品验收未通过**:

- 本地数字人:**0**
- 3 个 BGM:349/440/523Hz sine wave + tremolo(ffmpeg lavfi 生成,链路测试占位)
- 3 张背景:1080x1920 纯色 JPG(blue/teal/brown),文件名前缀是标签,**不是真实场景图**

任务书 `ClaudeCode整改任务书_R3b_真实开箱资源入库与验收门禁.md` 规定:无素材时只能做门禁和文档,**不得伪造完成**;用户后续提供真实授权素材后才进入入库分支。

## 1. 硬约束(用户确认,优先级最高)

1. **ESM 主入口守卫**:`main()` 仅在 CLI 直接执行时运行。测试 `import` 任何函数不得触发 main 副作用。
2. **scanStarterProfile 独立取证**:不依赖 baseReport 的 `file_info`(背景图当前不输出),自行重新读 manifest + ffprobe。`ffprobeInfo` 必须补 `pix_fmt`,用于校验数字人 `yuv420p`。
3. **provenance 双向一一对应**:9 项 starter ↔ `provenance.assets` 集合完全相等,`resource_id`、相对路径、SHA256 三项必须一致;反过来任何本地 provenance 资产必须被某个 manifest 引用,否则标 orphan。
4. **当前资源必失败**:跑 R3a 现状时,`starter_profile.passed === false`,failures 必须包含三类具体原因(avatar 数 0 / BGM 仅 demo / 背景仅 demo)。

## 2. CLI 表面

```
node scripts/check-resources.mjs                    # 默认,行为不变
node scripts/check-resources.mjs --json             # 默认 + JSON
node scripts/check-resources.mjs --strict           # 严格,行为不变
node scripts/check-resources.mjs --profile starter  # 默认 + starter 叠加
node scripts/check-resources.mjs --profile starter --json
node scripts/check-resources.mjs --profile starter --strict
```

`package.json` 新增:
```json
"check:resources:starter": "node scripts/check-resources.mjs --profile starter"
```

## 3. 退出码矩阵

| 触发 | 退出码 |
|---|---|
| 全部通过(默认/starter/strict 各种组合) | 0 |
| 默认:missing > 0 或 corrupt > 0 | 1 |
| 默认:provenance schema_invalid 或 hash_mismatch | 1 |
| --strict:placeholder_count + remote_preset_count > 0 | 1 |
| --profile starter:starter 不通过 | 1 |
| **组合**:`--profile starter --strict` 时三个门禁**取并集**,任一失败 → 1 | 1 |
| 路径错误(`--resources` 不存在 / 不是目录 / manifest 不可读 / JSON parse 失败) | **2** |

路径错误与资源缺失严格区分:`2` 表示参数/运行环境错误(用户必须修正命令或环境),`1` 表示资源本身不达标。

## 4. 模块布局

`scripts/check-resources.mjs`(现有 489 行):

```js
// 新增 export
export async function scanStarterProfile(resourcesDir) { ... }
export async function ffprobeInfo(file, ffprobePath) { ... } // 已存在,补 pix_fmt

// 入口守卫
if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(...)
}
```

`scanStarterProfile(resourcesDir)` 内部流程:
1. 读 `resources/avatars/manifest.json` / `bgm/manifest.json` / `backgrounds/manifest.json`
2. 读 `resources/ASSET_PROVENANCE.json`
3. 筛 starter 候选(见 §5)
4. 对每类资源做媒体约束(见 §6)
5. 双向 provenance 一一对应校验(见 §7)
6. 汇总 `starter_profile` 报告(见 §8)

`scanStarterProfile` 与现有 `scanResources` 并列调用,不共用内部状态。

## 5. Starter 候选筛选规则

| 资源类型 | 入选条件 |
|---|---|
| avatar | `media_type === 'video'` && `availability === 'local'` && `source_type === 'user_authorized'` && `demo === true` |
| bgm | `source_type === 'user_authorized'` && `demo !== true` && `content_kind === 'music'` |
| background | `type === 'image'` && `source_type === 'user_authorized'` && `demo !== true` && `content_kind === 'real_scene'` |

最低基线:
- avatar 合格数 ≥ 3
- bgm 合格数 ≥ 3 且 `mood` 集合覆盖 `{calm, business, upbeat}` 三种情绪
- background 合格数 ≥ 3 且 `scene` 集合覆盖 `{office, lifestyle, classroom}` 三种场景

R3a 现状不满足任何一条。当前 fixture(`mkFixture`)的资产全部 `demo: true && source_type: original`,**自然被过滤**,不需要额外白名单/黑名单。

## 6. 媒体约束(`scanStarterProfile` 独立 ffprobe)

| 资源 | 机器约束 | 失败字段 |
|---|---|---|
| avatar | vcodec=h264、pix_fmt=yuv420p、width=720、height=1280、5≤duration≤8、size≤12MB | `vcodec` / `pix_fmt` / `width` / `height` / `duration` / `size` |
| bgm | acodec=mp3、20≤duration≤60、size≤4MB | `acodec` / `duration` / `size` |
| background | longestSide = max(width, height) ≤ 1920、size≤2MB;文件扩展名 jpg/jpeg/png | `width` / `height` / `size` / `ext` |

`ffprobeInfo` 需补的字段:
- `pix_fmt`(从 video stream 取,数字人必须 yuv420p)
- 已有字段保留

图片尺寸走 ffprobe(已能解析 JPG/PNG),行为统一;尺寸字段即 `width` / `height`。

## 7. Provenance 双向校验

构造四个集合:
- `S`:starter 候选 9 项(由 §5 筛得)
- `M`:manifest 中所有 `availability === 'local'` 资源 id
- `P`:provenance.assets 的 `resource_id` 集合
- `PL`:provenance.assets 中 `file` 是项目内相对路径(即非 absolute)的条目

校验:
1. **S ⊆ M**:starter 候选必须都在 manifest 的 local 集合里(防止外部拼凑)
2. **|S ∩ P| = |S| 且每个 S 项在 P 中恰好匹配 1 条**:每个 starter 资源必须有且仅有一条 provenance;比对 `provenance.file`(去掉 `resources/` 前缀后的相对路径)、`provenance.sha256` 与实际文件;不允许 1 个 starter 匹配 0 条或 ≥2 条 provenance
3. **PL ⊆ M**:任何本地 provenance 资产必须被 manifest 引用(反向孤儿检查)
4. **provenance.source_type 必为白名单**:`user_authorized` 或 `redistributable_stock`(任务书 §1.2 限定本轮方案 A 默认只收 `user_authorized`;若用户后续放开 stock,白名单可扩展,这里给两个值留口子)

失败信息具体到 `resource_id` + 字段名(如 `provenance[avatar_demo_alice].sha256 mismatch`)。

## 8. 失败输出格式

`starter_profile` JSON 块:
```json
{
  "starter_profile": {
    "passed": false,
    "counts": {
      "avatar_qualified": 0,
      "bgm_qualified": 0,
      "background_qualified": 0
    },
    "missing_moods": ["calm", "business", "upbeat"],
    "missing_scenes": ["office", "lifestyle", "classroom"],
    "failures": [
      {"category": "avatar", "reason": "count=0,need>=3", "resource_id": null},
      {"category": "bgm", "reason": "demo=true (not user_authorized)", "resource_id": "bgm_demo_calm"},
      {"category": "bgm", "reason": "content_kind!=music", "resource_id": "bgm_demo_calm"},
      {"category": "background", "reason": "demo=true (not user_authorized)", "resource_id": "bg_demo_office_blue"},
      {"category": "background", "reason": "content_kind!=real_scene", "resource_id": "bg_demo_office_blue"},
      {"category": "provenance", "reason": "no_starter_avatar_provenance", "resource_id": null}
    ]
  }
}
```

中文人读输出(仅当 `--json` 未启用):
```
── Starter profile gate
   avatar 合格       : 0 / 3 (需 ≥3, source_type=user_authorized, demo=true 演示形象)
   BGM 合格          : 0 / 3 (需 mood 覆盖 calm/business/upbeat)
   背景 合格         : 0 / 3 (需 scene 覆盖 office/lifestyle/classroom)
   ✗ avatar: count=0,need>=3
   ✗ bgm[bgm_demo_calm]: demo=true (not user_authorized)
   ✗ bgm[bgm_demo_calm]: content_kind!=music
   ✗ background[bg_demo_office_blue]: demo=true (not user_authorized)
   ✗ background[bg_demo_office_blue]: content_kind!=real_scene
   ✗ provenance: 9 个 starter 资源未匹配 provenance
```

avatar 缺失不引用 `ASSET_PROVENANCE.json` 现有 `blockers` 字段(避免文档/字段变动误判门禁),以 `avatar_qualified === 0` 作为机器事实。

## 9. 测试计划

`scripts/check-resources.test.mjs` 新增 `describe('check-resources R3b starter', ...)`:

| 测试用例 | 断言 |
|---|---|
| **当前 R3a resources 默认 0** | `check-resources`(无 profile)EXIT 0;`--profile starter` EXIT 1,输出含 avatar/BGM/background failures,`avatar_qualified === 0` |
| **合法 3+3+3 fixture** | 临时目录创建 9 个 starter 资产 + 完整 provenance;`--profile starter` EXIT 0 |
| **缺一个 avatar** | 合法 fixture 删 1 avatar → EXIT 1,`failures` 含 `avatar count` 失败 |
| **缺一个 mood** | bgm 三条改 `mood: 'calm'/'calm'/'calm'` → EXIT 1,`missing_moods` 含 business/upbeat |
| **缺一个 scene** | background 同理 → EXIT 1,`missing_scenes` 含 lifestyle/classroom |
| **provenance 孤儿** | 加一条 manifest 未引用的 provenance 条目 → EXIT 1,failures 含 `orphan provenance` |
| **hash 不一致** | 篡改 fixture 中一条 starter 的 sha256 → EXIT 1 |
| **错误编码** | avatar 用 mpeg4 编码 → EXIT 1,failures 含 `vcodec=mpeg4,need h264` |
| **错误尺寸** | avatar 改 1280x720 → EXIT 1 |
| **错误时长** | avatar 改 3 秒 → EXIT 1 |
| **path 错误** | `--resources /nonexistent` EXIT 2;`--resources <file>`(非目录)EXIT 2;manifest JSON 损坏 EXIT 2 |
| **ESM 主入口守卫** | 测试中 `import { scanStarterProfile } from '../../scripts/check-resources.mjs'` 不抛错、不执行 main |

`mkStarterFixture(tmp)` 工具函数:
- 用 ffmpeg 生成 3 个 720x1280 5 秒 H.264 yuv420p MP4(每个约 200KB)
- 用 ffmpeg 生成 3 个 30 秒 MP3(sine wave,**只通过 acodec/duration/size 机器校验**;绝不作为产品内置音乐,只用作测试 fixture — fixture 不进 `resources/`,与产品 manifest 物理隔离)
- 用 ffmpeg 生成 3 张 1080x1920 JPG(色彩复杂点,比如 gradient;**长边≤1920,size≤2MB**)
- 写 manifest 三份,带 source_type=user_authorized、demo 缺省(false)、mood/scene/content_kind/availability 全
- 写 ASSET_PROVENANCE.json,resource_id/相对路径/SHA256 全部对齐

注:任务书 §3 item 4 要求"测试 fixture 只能是测试 fixture,不能作为真实内置资源写入产品 manifest"。本设计通过**物理隔离**(tmp 目录)满足,测试 fixture 不进入 `resources/`。

任务书 §3 item 5(数字人页面选 3 个 local video 后写 customVideo)经用户确认**推迟到入库分支**,本轮不实施、不留 TODO 标记。

## 10. 交付物

1. 代码改动:
   - `scripts/check-resources.mjs`:新增 `scanStarterProfile`、`--profile starter` 参数、ESM 入口守卫、`ffprobeInfo.pix_fmt`、中文人读输出、退出码 2 路径
   - `scripts/check-resources.test.mjs`:新增 `describe('R3b starter', ...)` 块,约 11 个 it
   - `package.json`:新增 `check:resources:starter` 脚本

2. 文档:`docs/R3b_真实开箱资源报告.md`,逐项列:
   - 资源 ID(用 R3a 占位 id,标注"当前为链路占位,非真实可用")
   - 用途
   - 来源类型(current = original链路占位 / required = user_authorized)
   - 脱敏授权编号(当前 N/A)
   - 授权范围(当前 N/A)
   - 尺寸/时长/编码(从 ffprobe 实际读)
   - SHA256(从 provenance 抄)
   - 人工试听/视觉结论:**blocked** — 当前资源为占位,无人工验收
   - 命令输出:实际跑 `npm run check:resources -- --profile starter` 的失败信息原文

3. 提交信息:`R3b: enforce starter-resource acceptance gate`

4. `git status --short` 验收:不含授权原件、私密文件、API Key、Cookie、用户数据库、构建产物;`.gitignore` 已覆盖 `dist-electron/`、`output/`、`.DS_Store`,本次不引入新类型。

## 11. 不在本轮范围

- UI 改动(`数字人`页面选择后写 `customVideo`)
- cold smoke / packaged smoke(任务书 §3 末段说明:无真实素材时这两条不跑)
- 真实素材入库(等用户提供授权素材后,新开 R3b 入库分支)
- 红线放宽:不抓取抖音/影视/第三方真人/商业音乐/不明来源;不内置授权原件/身份证号/联系方式/签名截图/API Key

## 12. 验收命令

```bash
# 1. 默认检查(必须通过)
npm run check:resources
echo "默认 EXIT=$?"

# 2. starter profile(必须失败,R3a 现状)
npm run check:resources:starter
echo "starter EXIT=$?  (expect 1)"

# 3. 严格模式(必须失败,placeholder/remote 仍在)
npm run check:resources -- --strict
echo "strict EXIT=$?  (expect 1)"

# 4. 单测
npm test

# 5. git 卫生
git diff --check
git status --short

# 6. python service 测试(项目内原有,顺手跑)
python-service/venv/bin/python -m pytest -q python-service/tests
```

报告 `docs/R3b_真实开箱资源报告.md` 顶部写明:"当前状态:**blocked — 等待 user_authorized 真实素材**",所有资源 ID 后注明 `(R3a 链路占位,非真实可用)`。

## 13. 风险与回滚

- `scanStarterProfile` 是新增 export,改动独立;若发现误判,回滚只需 `git revert` 当前 commit
- `--profile starter` 是新增 flag,默认行为不变;R3a 的 `npm run check:resources` 仍 EXIT 0
- 测试新增不删旧,R3a 9 个测试用例全保留
- `ffprobeInfo` 加 `pix_fmt` 字段是**新增字段,不删旧字段**;既有 ffprobe 用户(若有)读到 `undefined` 走兼容分支