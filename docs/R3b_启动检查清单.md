# R3b 启动检查清单(等待你素材到位)

> 触发 commit:`b9f70eb R3: honestly mark 7b9178c as infra-only, surface R3b blockers`
> 用户决策(2026-07-12):方案 A — 提供 user_authorized 素材
> 前置:`7b9178c` R3 资源校验基础设施(check-resources + provenance + manifest schema + UI 合约)

## 0. 现状

| 项 | 状态 |
|---|------|
| `resources/avatars/` | 只有 `SHOOTING_GUIDE.md` + 空 `manifest.json`(7b9178c) |
| `resources/bgm/` | 3 个 sine wave demo(`bgm_demo_*.mp3`)+ 3 条 manifest |
| `resources/backgrounds/` | 3 张纯色 JPG demo(`bg_demo_*.jpg`)+ 5 个 color placeholder |
| `resources/ASSET_PROVENANCE.json` | 6 条 original + 3 条 blocker(诚实降级) |
| 用户素材扫描 | 无(~/Desktop/qingyu_r3b_assets 不存在,~/Downloads 有抖音/其他无授权素材不能入库) |

## 1. 你需要提供的素材(方案 A)

### 1.1 数字人(≥3 段,**强授权约束**)

| 文件名(建议) | 规格 | 数量 |
|---|---|---|
| `resources/avatars/avatar_demo_01.mp4` | 720x1280,5-8 秒,H.264(yuv420p),单文件 ≤12MB | ≥3 段 |

**授权声明(强约束,缺不接收)**:

```text
数字人素材授权声明

授权人姓名:_______________
身份证号(可选):_______________
联系方式:_______________
素材文件名:avatar_demo_0X.mp4(列出全部)
授权用途:可随 qingyu-clone 桌面应用再分发,用于 AI 口播视频演示
授权范围:□ 全球  □ 非独占  □ 可再分发  □ 可商用
是否需要署名:□ 是  □ 否
授权日期:_______________
签名(手写或电子):_______________
```

文件格式:`*.txt` / `*.md` / 手写拍照 / 微信截图都行。放到 `resources/avatars/AUTHORIZATION_<姓名>.txt` 或类似位置。

### 1.2 BGM(3 首)

| 文件名(建议) | 规格 | 情绪 |
|---|---|---|
| `resources/bgm/bgm_user_01_calm.mp3` | 20-60 秒,单文件 ≤4MB | 平静 / 课程 |
| `resources/bgm/bgm_user_02_business.mp3` | 20-60 秒,单文件 ≤4MB | 商务 / 节奏 |
| `resources/bgm/bgm_user_03_upbeat.mp3` | 20-60 秒,单文件 ≤4MB | 轻快 / 活泼 |

**授权声明(自制原创版)**:

```text
本人_______________确认上述 3 个 MP3 文件为本人自制/已获合法授权,
可随 qingyu-clone 桌面应用再分发、可商用、非独占。
日期:_______________ 签名:_______________
```

### 1.3 背景(3 张)

| 文件名(建议) | 规格 | 场景 |
|---|---|---|
| `resources/backgrounds/bg_user_01_office.jpg` | JPG/PNG,最长边 ≤1920,单文件 ≤2MB | 办公室 |
| `resources/backgrounds/bg_user_02_lifestyle.jpg` | 同上 | 生活方式 |
| `resources/backgrounds/bg_user_03_classroom.jpg` | 同上 | 课堂 |

授权声明同 BGM。

## 2. 严禁入库(自动判定)

下列任何情况,即便用户口头授权也**不接收**:

- 抖音 / 快手 / 影视 / 公开视频网站下载的真人形象(`/Users/a111/douyin-downloads/*` `/Users/a111/Downloads/video*.mp4` 等)
- 第三方付费数字人服务截图/录屏
- 来源不明的 stock 图(未带 license URL)
- 网上"免费音乐下载站"的 MP3(无法确认授权链)
- AI 生成的人脸(Sora / Midjourney / HeyGen demo 等,即便用户授权也按"未授权真人"处理)
- 商业音乐 / 商业素材库未带凭证

**判定依据**:R3 任务书 §1 "不抓取抖音、影视、人像或音乐作为内置素材"、§3 "只允许 original / user_authorized / 有明确再分发权的素材"。

## 3. 素材到位后我会执行

1. **sha256 + 文件类型校验**:`shasum -a 256` + ffprobe,任何不通过拒收
2. **登记 `resources/ASSET_PROVENANCE.json`**:
   - 每条资产 `source_type=user_authorized`
   - `license` 字段写授权声明摘要(授权人姓名 + 授权日期 + 授权范围)
   - `attribution_required` 按授权方选择
   - `notes` 写授权方信息(脱敏)
   - 旧 6 条 original 资产 **保留**(用于链路测试),新条目追加
3. **改 3 个 manifest**:
   - `avatars/manifest.json`:加 ≥3 条 `demo:true + media_type:'video' + source_type:'user_authorized'`
   - `bgm/manifest.json`:加 3 条 `source_type:'user_authorized'`(保留 3 条 demo 占位)
   - `backgrounds/manifest.json`:加 3 条 `type:'image' + source_type:'user_authorized'`(保留 5 color + 3 demo)
4. **`DigitalHuman.vue` 自动渲染新 avatars**(无需改代码,`selectableAvatars` 已按 `availability==='local'` 过滤)
5. **跑全套验收**:
   - `git diff --check`
   - `npm test` 129/129 + 9 新增
   - `python-service/venv/bin/python -m pytest -q`
   - `npm run check:resources`(默认 + `--strict`)
   - `npm run smoke:cold`
   - `npm run smoke:packaged`
6. **写 `docs/R3b_真实开箱资源报告.md`**(每条资产来源/授权方/许可范围/sha256)
7. **Commit**:`R3b: ship user-authorized real avatars, BGM, backgrounds`

## 4. 进度跟踪(任务系统)

| ID | 任务 | 状态 |
|---|---|---|
| 65 | 收集数字人素材 + 授权 | pending(等你素材) |
| 66 | 收集 BGM 素材 + 授权 | pending(等你素材) |
| 67 | 收集背景素材 + 授权 | pending(等你素材) |
| 68 | R3b 实施:入库 + provenance + manifest + 测试 | blocked-by 65/66/67 |

## 5. 等你动作

把 9 个素材 + 授权声明放到以下任一位置:

- 直接放 `resources/avatars/` / `resources/bgm/` / `resources/backgrounds/`(我用 mv 入库)
- 或放 `~/Desktop/qingyu_r3b_assets/`(我创建该目录,先放这再 mv)

放好后回我"已就位",我立刻开始 §3 实施。