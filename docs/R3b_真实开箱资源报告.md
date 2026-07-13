# R3b 真实开箱资源报告(无素材分支)

> 日期:2026-07-13
> 状态:**blocked — 等待 user_authorized 真实素材**
> 前置任务书:`ClaudeCode整改任务书_R3b_真实开箱资源入库与验收门禁.md`
> 本轮提交:`446866c R3b: ship starter profile gate (media + provenance + CLI)` + `2461950 R3b: add negative coverage tests`

## 1. 当前状态

R3b 这一轮只交付**门禁代码** + **测试** + **本报告**,**不交付真实开箱资源**。当前 `resources/` 下的本地资源(0 avatar / 3 BGM / 3 background)是 R3a 的链路测试占位:

- BGM:ffmpeg lavfi sine wave(349/440/523Hz + tremolo),纯链路测试音,**不是真实音乐**
- 背景:ffmpeg color filter 生成的纯色 JPG(blue/teal/brown),**不是真实场景图**
- 数字人:**0 个本地资源**,`avatars/manifest.json` 为空

门禁 `npm run check:resources:starter` 在 R3a 现状下**必失败**(预期行为,见 §3)。

## 2. 资源清单(占位,非真实可用)

| 资源 ID | 用途 | 当前类型 | 当前 SHA256 | 人工试听/视觉 | 所需类型 |
|---|---|---|---|---|---|
| `bgm_demo_calm` | BGM calm | `original`(sine 440Hz) | `c287d053df84b25aa011fdd9e522a66df7d2454af8c2aaeebd4e88e82c43c6d7` | 占位,非真实音乐 | `user_authorized` |
| `bgm_demo_upbeat` | BGM upbeat | `original`(sine 523Hz) | `0c61f20e9a4fa88e60aa0459a99ce2e857d40728718c9e6052dc9435effb3eb5` | 占位,非真实音乐 | `user_authorized` |
| `bgm_demo_focused` | BGM(任务书要求 calm/business/upbeat) | `original`(sine 349Hz) | `d43dde6a2229cb0a8c2cf3d0b12bb2bffaebc0084cd288f32481a6f61b3e1191` | 占位,非真实音乐;mood 标签需改 | `user_authorized`,mood=`business` |
| `bg_demo_office_blue` | 背景 office | `original`(纯色 JPG) | `eb8696358f2a1fc3771a971c081079ebafc77d4fea47e69cf4d0b8f9f7d62c12` | 占位,纯色块 | `user_authorized` |
| `bg_demo_lifestyle_teal` | 背景 lifestyle | `original`(纯色 JPG) | `0a2de6641d05aa2285558ff793facf0d4fc40859d42af3560b70219b05920718` | 占位,纯色块 | `user_authorized` |
| `bg_demo_classroom_brown` | 背景 classroom | `original`(纯色 JPG) | `e728b31506d1c403f017989a22ebc00ff967a4da00b8e7fa0cdfebd1320f0a8e` | 占位,纯色块 | `user_authorized` |
| (3 avatar) | 数字人 | **缺失** | — | — | `user_authorized`,720x1280 5-8s H.264 yuv420p ≤12MB |

所有资源**脱敏授权编号:N/A**(当前无授权),授权范围:N/A。

## 3. 命令输出原文

### 3.1 `npm run check:resources:starter`(R3a 现状必失败)

```
── avatars/manifest.json (local_asset) total=0 ok=0 missing=0 corrupt=0 placeholder=0 remote=0
── voices/manifest.json (dynamic_preset) total=8 ok=0 missing=0 corrupt=0 placeholder=0 remote=8
── bgm/manifest.json (local_asset) total=3 ok=3 missing=0 corrupt=0 placeholder=0 remote=0
── backgrounds/manifest.json (mixed) total=8 ok=3 missing=0 corrupt=0 placeholder=5 remote=0
── templates/manifest.json (placeholder) total=3 ok=0 missing=0 corrupt=0 placeholder=3 remote=0
── cover-templates/manifest.json (placeholder) total=6 ok=0 missing=0 corrupt=0 placeholder=6 remote=0
── subtitle-styles/manifest.json (placeholder) total=8 ok=0 missing=0 corrupt=0 placeholder=8 remote=0
── scripts-templates/manifest.json (placeholder) total=5 ok=0 missing=0 corrupt=0 placeholder=5 remote=0

汇总:
  total_items       : 41
  existing (本地有)  : 6
  missing           : 0
  corrupt           : 0
  placeholder 配置   : 27
  remote_preset 远端 : 8

── ASSET_PROVENANCE.json
   assets_total: 6
   ✓ 全部 6 条资产登记完整,sha256 匹配

── starter profile: FAIL
   avatar=0 bgm=0 background=0
   - [bgm] bgm_demo_calm: not starter candidate: demo=true source_type=original content_kind=undefined
   - [bgm] bgm_demo_upbeat: not starter candidate: demo=true source_type=original content_kind=undefined
   - [bgm] bgm_demo_focused: not starter candidate: demo=true source_type=original content_kind=undefined
   - [background] bg_demo_office_blue: not starter candidate: demo=true source_type=original content_kind=undefined
   - [background] bg_demo_lifestyle_teal: not starter candidate: demo=true source_type=original content_kind=undefined
   - [background] bg_demo_classroom_brown: not starter candidate: demo=true source_type=original content_kind=undefined
   - [avatar] -: qualified_count=0,need>=3
   - [bgm] -: qualified_count=0,need>=3
   - [background] -: qualified_count=0,need>=3
   - [bgm] -: missing mood=calm
   - [bgm] -: missing mood=business
   - [bgm] -: missing mood=upbeat
   - [background] -: missing scene=office
   - [background] -: missing scene=lifestyle
   - [background] -: missing scene=classroom
```

### 3.2 JSON `starter_profile` 摘要(`--json` 模式)

```json
{
  "starter_profile": {
    "passed": false,
    "failures": [
      { "category": "bgm", "reason": "not starter candidate: demo=true source_type=original content_kind=undefined", "resource_id": "bgm_demo_calm" },
      { "category": "bgm", "reason": "not starter candidate: demo=true source_type=original content_kind=undefined", "resource_id": "bgm_demo_upbeat" },
      { "category": "bgm", "reason": "not starter candidate: demo=true source_type=original content_kind=undefined", "resource_id": "bgm_demo_focused" },
      { "category": "background", "reason": "not starter candidate: demo=true source_type=original content_kind=undefined", "resource_id": "bg_demo_office_blue" },
      { "category": "background", "reason": "not starter candidate: demo=true source_type=original content_kind=undefined", "resource_id": "bg_demo_lifestyle_teal" },
      { "category": "background", "reason": "not starter candidate: demo=true source_type=original content_kind=undefined", "resource_id": "bg_demo_classroom_brown" },
      { "category": "avatar", "reason": "qualified_count=0,need>=3", "resource_id": null },
      { "category": "bgm", "reason": "qualified_count=0,need>=3", "resource_id": null },
      { "category": "background", "reason": "qualified_count=0,need>=3", "resource_id": null },
      { "category": "bgm", "reason": "missing mood=calm", "resource_id": null },
      { "category": "bgm", "reason": "missing mood=business", "resource_id": null },
      { "category": "bgm", "reason": "missing mood=upbeat", "resource_id": null },
      { "category": "background", "reason": "missing scene=office", "resource_id": null },
      { "category": "background", "reason": "missing scene=lifestyle", "resource_id": null },
      { "category": "background", "reason": "missing scene=classroom", "resource_id": null }
    ],
    "counts": { "avatar_qualified": 0, "bgm_qualified": 0, "background_qualified": 0 },
    "missing_moods": ["calm", "business", "upbeat"],
    "missing_scenes": ["office", "lifestyle", "classroom"]
  }
}
```

## 4. 验收门禁当前结果

| 条件 | 当前 | 期望(用户素材到位后) |
|---|---|---|
| 1. `npm run check:resources:starter` EXIT 0 | ❌ EXIT 1(15 条失败:6 个非 starter + 3 类计数为 0 + 6 类 mood/scene 缺失) | ✓ EXIT 0 |
| 2. 9 个资源均有完整 provenance + 授权摘要 | ❌ 6 条 original 占位;3 avatar 缺;脱敏授权编号 N/A | ✓ 9 条 user_authorized + 真实授权摘要 |
| 3. 人工验收 3 段数字人 + 3 条 BGM + 3 张背景 | ❌ 占位,无人工验收 | ✓ |
| 4. `npm test` / cold smoke / packaged smoke 全过 | ⚠ 资源门禁文件 `scripts/check-resources.test.mjs` **18 项**(9 R3a + 9 R3b)全过;全量前端 `npm test` **138/138**;cold/packaged smoke **本轮不跑**(任务书 §3 末段:无真实素材时不跑) | ✓ 全过 |
| 5. `git status --short` 不含授权原件/私密/API Key | ✅ 见 §6 | ✅ |

## 5. 解锁下一步

用户提供:
- ≥3 段 720x1280 5-8s H.264 yuv420p ≤12MB 半身口播 MP4 + 书面授权(明确可随桌面应用再分发)
- ≥3 条 20-60s ≤4MB MP3 真实音乐(覆盖 calm/business/upbeat 三种 mood)+ 授权
- ≥3 张 JPG/PNG 最长边 ≤1920 ≤2MB 真实场景图(office/lifestyle/classroom)+ 授权
- 每项脱敏授权编号 + 授权日期 + 授权范围

即可进入 R3b 入库分支:
1. 文件写入 `resources/avatars` / `bgm` / `backgrounds`
2. manifest 三份补 source_type=user_authorized;**avatar 补 `demo: true`(演示形象,任务书 §2.1 + 清单 §3 入选条件),BGM/background 补 `demo: false`(非占位,门禁排除 demo=true);** 各类再补 content_kind/avatar 还须 media_type=video, BGM 还须 mood 覆盖 calm/business/upbeat, background 还须 scene 覆盖 office/lifestyle/classroom
3. provenance 9 条 source_type=user_authorized + sha256 + 脱敏授权编号
4. 跑 `npm run check:resources:starter` → EXIT 0
5. 跑 `npm run smoke:cold` 和 `npm run smoke:packaged`
6. 写 R3b 入库报告,提交 `R3b: ship user-authorized real starter resources`

## 6. 提交元数据

- 本轮 R3b 提交信息(2 个 commit):
  - `446866c R3b: ship starter profile gate (media + provenance + CLI)`
  - `2461950 R3b: add negative coverage tests (mood/scene/codec/size/duration)`
- 改动文件:
  - `scripts/check-resources.mjs`(扫描 + media 约束 + provenance 双向 + main 接入 + parseArgs `--profile` + EXIT=2 + export)
  - `scripts/check-resources.test.mjs`(mkStarterFixture + 9 个 R3b it)
  - `package.json`(`check:resources:starter` 脚本)
  - `docs/R3b_真实开箱资源报告.md`(本文件)
  - `docs/superpowers/specs/2026-07-13-r3b-starter-resource-gate-design.md`(设计文档,未提交)
  - `docs/superpowers/plans/2026-07-13-r3b-starter-resource-gate.md`(实施计划,未提交)
- 本轮全部提交(`git log 9242310..HEAD --oneline`):
  ```
  2461950 R3b: add negative coverage tests (mood/scene/codec/size/duration)
  446866c R3b: ship starter profile gate (media + provenance + CLI)
  960bb6c R3b: implement scanStarterProfile candidate selection (§5)
  038ac8c R3b: add mkStarterFixture test helper
  f80e3a1 R3b: add ESM main guard and pix_fmt to ffprobeInfo
  ```
- `git status --short` 当前工作区:用户其它 dirty 文件未触碰;本轮 4 个 R3b 文件已 commit;无授权原件/私密/API Key

## 7. 设计与计划文档

- 设计:`docs/superpowers/specs/2026-07-13-r3b-starter-resource-gate-design.md`
- 实施计划:`docs/superpowers/plans/2026-07-13-r3b-starter-resource-gate.md`

两份文档均经 brainstorming + writing-plans skill 流程,用户已 review spec 的硬约束(ESM 守卫 / 独立取证 + pix_fmt / provenance 双向 / 当前资源必失败)和 CLI flag 交互(默认检查 + starter 叠加 + EXIT=2 真实实现)。