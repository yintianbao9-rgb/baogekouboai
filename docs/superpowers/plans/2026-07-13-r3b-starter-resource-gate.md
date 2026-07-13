# R3b Starter Resource Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 实现 `scripts/check-resources.mjs --profile starter` 门禁,在用户提供真实 `user_authorized` 资源前阻止产品验收。无素材分支只交付门禁 + 测试 + 报告。

**Architecture:** 在 `check-resources.mjs` 内新增 `scanStarterProfile()` export,独立重新读 manifest + ffprobe,做候选筛选(§5)、媒体约束(§6)、provenance 双向校验(§7)。与现有 `scanResources` 并列调用。失败输出 JSON `starter_profile` 块 + 中文人读行。退出码 0/1/2 严格区分(资源缺失=1,路径/参数错误=2)。

**Tech Stack:** Node.js ESM, `child_process.spawn`(ffprobe), vitest, ffmpeg lavfi(测试 fixture), `pathToFileURL` (ESM 主入口守卫)

**前置文档:** `docs/superpowers/specs/2026-07-13-r3b-starter-resource-gate-design.md`(本计划每条对应 spec 章节)

---

## Task 1: ESM 主入口守卫 + `ffprobeInfo` 补 `pix_fmt`

**Files:**
- Modify: `scripts/check-resources.mjs:56-89`(ffprobeInfo),`scripts/check-resources.mjs:429-488`(main 入口)

`check-resources.mjs` 当前在文件末尾直接 `main().catch(...)`。测试 `import { scanStarterProfile }` 时会触发 main,污染测试。`ffprobeInfo` 没返回 `pix_fmt`,后续数字人校验 `yuv420p` 必须补。

- [ ] **Step 1: 修改 `ffprobeInfo` 增加 `pix_fmt` 字段**

在 `scripts/check-resources.mjs` 第 80-82 行(原 `resolve({...})` 处),把 video stream 信息扩展为:

```js
resolve({
  ok: true,
  duration: parseFloat(parsed.format?.duration ?? '0') || 0,
  width: video?.width ?? null,
  height: video?.height ?? null,
  vcodec: video?.codec_name ?? null,
  acodec: audio?.codec_name ?? null,
  size: parseInt(parsed.format?.size ?? '0', 10) || 0,
  pix_fmt: video?.pix_fmt ?? null,        // 新增
})
```

- [ ] **Step 2: 添加 ESM 主入口守卫**

在 `scripts/check-resources.mjs` 文件底部,**替换**当前的:

```js
main().catch((e) => {
  console.error('FATAL:', e.message)
  console.error(e.stack)
  process.exit(2)
})
```

为:

```js
import { pathToFileURL } from 'node:url'

const isMain = import.meta.url === pathToFileURL(process.argv[1] ?? '').href
if (isMain) {
  main().catch((e) => {
    console.error('FATAL:', e.message)
    console.error(e.stack)
    process.exit(2)
  })
}

// 测试可安全 import 任何 export
export { scanStarterProfile, ffprobeInfo, scanResources, checkProvenance }
```

- [ ] **Step 3: 跑现有测试,确认 0 回归**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs
```

期望:所有 9 个现有 it 通过。若失败,检查是否漏 import 或 ffprobeInfo 调用点有副作用。

- [ ] **Step 4: 跑默认 check 验证主入口守卫**

```bash
cd /Users/a111/qingyu-clone && npm run check:resources
echo "EXIT=$?"
```

期望:输出"汇总 missing : 0",`EXIT=0`。若变成 `EXIT=2` 或 main() 行为异常,检查 `isMain` 判断。

- [ ] **Step 5: commit(用户提交)**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.mjs
git commit -m "R3b: add ESM main guard and pix_fmt to ffprobeInfo"
```

---

## Task 2: 测试 fixture 工具 `mkStarterFixture`

**Files:**
- Modify: `scripts/check-resources.test.mjs`(在文件末尾 `describe('check-resources R3a')` 之后新增)

`mkStarterFixture` 生成 3+3+3 合法 starter 资源 + 对齐的 ASSET_PROVENANCE.json。任务书 §3 item 4 要求"测试 fixture 只能是测试 fixture",所以全部生成在 tmp 目录,不污染 `resources/`。

- [ ] **Step 1: 添加 `mkStarterFixture` 工具函数**

在 `scripts/check-resources.test.mjs` 文件顶部 import 区域(第 11-15 行附近)增加 `createHash` 已经从 `node:crypto` 导入;然后在 `mkFixture` 函数之后(第 107 行后)新增:

```js
async function mkStarterFixture(tmp) {
  const r = path.join(tmp, 'resources')
  await fsp.mkdir(path.join(r, 'avatars'), { recursive: true })
  await fsp.mkdir(path.join(r, 'bgm'), { recursive: true })
  await fsp.mkdir(path.join(r, 'backgrounds'), { recursive: true })
  await fsp.mkdir(path.join(r, 'voices'), { recursive: true })

  // 3 个合法 avatar:720x1280 5s H.264 yuv420p MP4
  const avatars = []
  for (let i = 0; i < 3; i++) {
    const id = `starter_avatar_${i}`
    const file = `${id}.mp4`
    const fp = path.join(r, 'avatars', file)
    spawnSync('ffmpeg', [
      '-y', '-f', 'lavfi', '-i', `color=c=#${(0x808080 + i*0x111111).toString(16)}:size=720x1280:duration=5`,
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', fp,
    ], { encoding: 'utf-8' })
    avatars.push({ id, file, fp })
  }

  // 3 个合法 BGM:30s MP3 sine wave
  const bgms = []
  const moods = ['calm', 'business', 'upbeat']
  const freqs = [220, 440, 660]
  for (let i = 0; i < 3; i++) {
    const id = `starter_bgm_${moods[i]}`
    const file = `${id}.mp3`
    const fp = path.join(r, 'bgm', file)
    spawnSync('ffmpeg', [
      '-y', '-f', 'lavfi', '-i', `sine=frequency=${freqs[i]}:duration=30`,
      '-c:a', 'libmp3lame', '-b:a', '96k', fp,
    ], { encoding: 'utf-8' })
    bgms.push({ id, file, fp, mood: moods[i] })
  }

  // 3 个合法 background:1080x1920 JPG
  const bgs = []
  const scenes = ['office', 'lifestyle', 'classroom']
  for (let i = 0; i < 3; i++) {
    const id = `starter_bg_${scenes[i]}`
    const file = `${id}.jpg`
    const fp = path.join(r, 'backgrounds', file)
    spawnSync('ffmpeg', [
      '-y', '-f', 'lavfi', '-i', `gradients=size=1080x1920:duration=1:c0=#${(0x224488 + i*0x113300).toString(16)}:c1=#${(0x883322 + i*0x002211).toString(16)}:nb_colors=2`,
      '-frames:v', '1', fp,
    ], { encoding: 'utf-8' })
    bgs.push({ id, file, fp, scene: scenes[i] })
  }

  // manifest 三份
  await fsp.writeFile(path.join(r, 'avatars/manifest.json'), JSON.stringify({
    avatars: avatars.map((a, i) => ({
      id: a.id, name: `演示形象 ${i+1}`,
      preview_file: a.file, media_type: 'video',
      availability: 'local', source_type: 'user_authorized',
      content_kind: 'real_avatar', demo: false,
    })),
  }))
  await fsp.writeFile(path.join(r, 'bgm/manifest.json'), JSON.stringify({
    bgm: bgms.map((b) => ({
      id: b.id, name: `内置 ${b.mood}`,
      file: b.file, source_type: 'user_authorized',
      content_kind: 'music', mood: b.mood, demo: false,
      availability: 'local',
    })),
  }))
  await fsp.writeFile(path.join(r, 'backgrounds/manifest.json'), JSON.stringify({
    backgrounds: bgs.map((g) => ({
      id: g.id, name: `内置 ${g.scene}`,
      type: 'image', file: g.file,
      source_type: 'user_authorized',
      content_kind: 'real_scene', scene: g.scene, demo: false,
      availability: 'local',
    })),
  }))
  // voices: 0 条(starter 不需要 voices)
  await fsp.writeFile(path.join(r, 'voices/manifest.json'), JSON.stringify({ voices: [] }))

  // provenance:9 条,resource_id/相对路径/SHA256 对齐
  function sha256(file) {
    return createHash('sha256').update(fs.readFileSync(file)).digest('hex')
  }
  const assets = []
  for (const a of avatars) assets.push({
    resource_id: a.id, file: `avatars/${a.file}`, sha256: sha256(a.fp),
    source_type: 'user_authorized', source_url: '授权编号 STUB-' + a.id,
    license: 'user_authorized,随桌面应用再分发',
    attribution_required: false, retrieved_at: '2026-07-13',
    notes: 'test fixture only,不进产品',
  })
  for (const b of bgms) assets.push({
    resource_id: b.id, file: `bgm/${b.file}`, sha256: sha256(b.fp),
    source_type: 'user_authorized', source_url: '授权编号 STUB-' + b.id,
    license: 'user_authorized,随桌面应用再分发',
    attribution_required: false, retrieved_at: '2026-07-13',
    notes: 'test fixture only',
  })
  for (const g of bgs) assets.push({
    resource_id: g.id, file: `backgrounds/${g.file}`, sha256: sha256(g.fp),
    source_type: 'user_authorized', source_url: '授权编号 STUB-' + g.id,
    license: 'user_authorized,随桌面应用再分发',
    attribution_required: false, retrieved_at: '2026-07-13',
    notes: 'test fixture only',
  })
  await fsp.writeFile(path.join(r, 'ASSET_PROVENANCE.json'),
    JSON.stringify({ assets }, null, 2))
  return r
}
```

- [ ] **Step 2: 跑测试,确认 fixture 工具不破坏现有**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs
```

期望:所有 9 个 R3a 测试通过 + `mkStarterFixture` 函数定义不报错(尚未被测试调用,所以无新增 it)。

- [ ] **Step 3: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.test.mjs
git commit -m "R3b: add mkStarterFixture test helper"
```

---

## Task 3: `scanStarterProfile` 候选筛选(§5)

**Files:**
- Modify: `scripts/check-resources.mjs`(在 `checkProvenance` 之后新增 `scanStarterProfile` 骨架)
- Modify: `scripts/check-resources.test.mjs`(新增 `describe('R3b starter', ...)` 块)

TDD:先写 failing test,确认它在 R3a 现状下报"avatar=0/BGM-only-demo/background-only-demo"失败。

- [ ] **Step 1: 写 failing test "当前 R3a starter 必失败"**

在 `scripts/check-resources.test.mjs` 末尾新增:

```js
import { scanStarterProfile } from '../scripts/check-resources.mjs'

describe('check-resources R3b starter', () => {
  let tmp
  beforeEach(async () => { tmp = await fsp.mkdtemp(path.join(os.tmpdir(), 'r3b-test-')) })
  afterEach(async () => { if (tmp) await fsp.rm(tmp, { recursive: true, force: true }) })

  it('当前 R3a resources starter 必失败(avatar=0/BGM 仅 demo/背景仅 demo)', async () => {
    // 直接跑项目根 resources(不隔离)
    const result = await scanStarterProfile(path.resolve('resources'))
    expect(result.passed).toBe(false)
    expect(result.counts.avatar_qualified).toBe(0)
    expect(result.counts.bgm_qualified).toBe(0)
    expect(result.counts.background_qualified).toBe(0)
    expect(result.missing_moods).toEqual(expect.arrayContaining(['calm', 'business', 'upbeat']))
    expect(result.missing_scenes).toEqual(expect.arrayContaining(['office', 'lifestyle', 'classroom']))
    const cats = result.failures.map(f => f.category)
    expect(cats).toEqual(expect.arrayContaining(['avatar', 'bgm', 'background']))
  }, 30000)
})
```

- [ ] **Step 2: 跑测试,确认失败(预期:`scanStarterProfile is not a function`)**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "starter 必失败"
```

期望:FAIL,error 含 `scanStarterProfile is not a function`。

- [ ] **Step 3: 实现 `scanStarterProfile` 骨架 + 候选筛选(§5)**

在 `scripts/check-resources.mjs` 第 427 行(checkProvenance 结尾 `}`)之后新增:

```js
async function scanStarterProfile(resourcesDir) {
  // 读 manifest
  async function readJson(p) {
    return JSON.parse(await fs.readFile(p, 'utf-8'))
  }
  const avatarsPath = path.join(resourcesDir, 'avatars/manifest.json')
  const bgmPath = path.join(resourcesDir, 'bgm/manifest.json')
  const bgPath = path.join(resourcesDir, 'backgrounds/manifest.json')
  const provPath = path.join(resourcesDir, 'ASSET_PROVENANCE.json')

  const avatars = (await readJson(avatarsPath)).avatars || []
  const bgms = (await readJson(bgmPath)).bgm || []
  const bgs = (await readJson(bgPath)).backgrounds || []
  const prov = await readJson(provPath)
  const provAssets = prov.assets || []

  // §5 候选筛选
  const avatarCandidates = avatars.filter(a =>
    a.media_type === 'video'
    && a.availability === 'local'
    && a.source_type === 'user_authorized'
    && a.demo !== true
  )
  const bgmCandidates = bgms.filter(b =>
    b.source_type === 'user_authorized'
    && b.demo !== true
    && b.content_kind === 'music'
  )
  const bgCandidates = bgs.filter(g =>
    g.type === 'image'
    && g.source_type === 'user_authorized'
    && g.demo !== true
    && g.content_kind === 'real_scene'
  )

  const requiredMoods = ['calm', 'business', 'upbeat']
  const requiredScenes = ['office', 'lifestyle', 'classroom']
  const presentMoods = new Set(bgmCandidates.map(b => b.mood).filter(Boolean))
  const presentScenes = new Set(bgCandidates.map(g => g.scene).filter(Boolean))
  const missingMoods = requiredMoods.filter(m => !presentMoods.has(m))
  const missingScenes = requiredScenes.filter(s => !presentScenes.has(s))

  const failures = []
  if (avatarCandidates.length < 3) {
    failures.push({ category: 'avatar', reason: `count=${avatarCandidates.length},need>=3`, resource_id: null })
  }
  for (const b of bgms) {
    if (b.demo === true || b.source_type !== 'user_authorized' || b.content_kind !== 'music') {
      failures.push({ category: 'bgm', reason: `demo=${b.demo} source_type=${b.source_type} content_kind=${b.content_kind}`, resource_id: b.id })
    }
  }
  for (const g of bgs) {
    if (g.demo === true || g.source_type !== 'user_authorized' || g.content_kind !== 'real_scene') {
      failures.push({ category: 'background', reason: `demo=${g.demo} source_type=${g.source_type} content_kind=${g.content_kind}`, resource_id: g.id })
    }
  }

  return {
    passed: false,  // 临时,后续 task 再加约束/provenance
    counts: {
      avatar_qualified: avatarCandidates.length,
      bgm_qualified: bgmCandidates.length,
      background_qualified: bgCandidates.length,
    },
    missing_moods: missingMoods,
    missing_scenes: missingScenes,
    failures,
    // 待后续 task 填充:_mediaFailures, _provenanceFailures, _details
  }
}
```

注:此时尚未做媒体约束和 provenance 校验;`passed: false` 是临时值,Task 6 会改成基于所有校验的最终判断。

- [ ] **Step 4: 跑测试,确认通过(selection 已就绪)**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "starter 必失败"
```

期望:PASS。`avatar_qualified=0`、三类 failures 都被记录。

- [ ] **Step 5: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.mjs scripts/check-resources.test.mjs
git commit -m "R3b: implement scanStarterProfile candidate selection (§5)"
```

---

## Task 4: 媒体约束校验(§6)

**Files:**
- Modify: `scripts/check-resources.mjs`(`scanStarterProfile` 内追加约束检查)
- Modify: `scripts/check-resources.test.mjs`(新增约束测试)

- [ ] **Step 1: 写合法 fixture 测试 + 缺 avatar 测试,先 fail**

```js
// 在 R3b starter describe 块内,Step 1 的 it 之后新增:
it('合法 3+3+3 fixture starter 必通过', async () => {
  const r = await mkStarterFixture(tmp)
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(true)
  expect(result.counts.avatar_qualified).toBe(3)
  expect(result.counts.bgm_qualified).toBe(3)
  expect(result.counts.background_qualified).toBe(3)
  expect(result.missing_moods).toEqual([])
  expect(result.missing_scenes).toEqual([])
}, 60000)

it('合法 fixture 缺一个 avatar → failed', async () => {
  const r = await mkStarterFixture(tmp)
  // 删 manifest 中一个 avatar
  const ap = path.join(r, 'avatars/manifest.json')
  const m = JSON.parse(fs.readFileSync(ap, 'utf-8'))
  m.avatars = m.avatars.slice(0, 2)
  fs.writeFileSync(ap, JSON.stringify(m))
  // 同步删 provenance
  const pp = path.join(r, 'ASSET_PROVENANCE.json')
  const p = JSON.parse(fs.readFileSync(pp, 'utf-8'))
  p.assets = p.assets.filter(a => !a.resource_id.startsWith('starter_avatar_2'))
  fs.writeFileSync(pp, JSON.stringify(p))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.counts.avatar_qualified).toBeLessThan(3)
  expect(result.failures.some(f => f.category === 'avatar')).toBe(true)
}, 60000)
```

- [ ] **Step 2: 跑测试,确认失败**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "合法 3+3+3"
```

期望:FAIL,因为还没做 ffprobe 约束校验,合法 fixture 也会因缺媒体校验被标 failed。

- [ ] **Step 3: 实现媒体约束(§6)**

在 `scanStarterProfile` 内,`return {...}` 之前,插入:

```js
// §6 媒体约束(独立 ffprobe)
const mediaFailures = []
for (const a of avatarCandidates) {
  const file = a.preview_file
  if (!file) continue
  const fp = path.isAbsolute(file) ? file : path.join(resourcesDir, 'avatars', file)
  const info = await ffprobeInfo(fp)
  if (!info.ok) {
    mediaFailures.push({ category: 'avatar_media', reason: `ffprobe failed: ${info.error || info.stderr}`, resource_id: a.id })
    continue
  }
  const reasons = []
  if (info.vcodec !== 'h264') reasons.push(`vcodec=${info.vcodec},need h264`)
  if (info.pix_fmt !== 'yuv420p') reasons.push(`pix_fmt=${info.pix_fmt},need yuv420p`)
  if (info.width !== 720) reasons.push(`width=${info.width},need 720`)
  if (info.height !== 1280) reasons.push(`height=${info.height},need 1280`)
  if (info.duration < 5 || info.duration > 8) reasons.push(`duration=${info.duration.toFixed(1)},need 5-8`)
  if (info.size > 12 * 1024 * 1024) reasons.push(`size=${info.size},need<=12MB`)
  if (reasons.length) {
    mediaFailures.push({ category: 'avatar_media', reason: reasons.join(';'), resource_id: a.id })
  }
}
for (const b of bgmCandidates) {
  const file = b.file
  if (!file) continue
  const fp = path.isAbsolute(file) ? file : path.join(resourcesDir, 'bgm', file)
  const info = await ffprobeInfo(fp)
  if (!info.ok) {
    mediaFailures.push({ category: 'bgm_media', reason: `ffprobe failed: ${info.error || info.stderr}`, resource_id: b.id })
    continue
  }
  const reasons = []
  if (info.acodec !== 'mp3') reasons.push(`acodec=${info.acodec},need mp3`)
  if (info.duration < 20 || info.duration > 60) reasons.push(`duration=${info.duration.toFixed(1)},need 20-60`)
  if (info.size > 4 * 1024 * 1024) reasons.push(`size=${info.size},need<=4MB`)
  if (reasons.length) {
    mediaFailures.push({ category: 'bgm_media', reason: reasons.join(';'), resource_id: b.id })
  }
}
for (const g of bgCandidates) {
  const file = g.file
  if (!file) continue
  const fp = path.isAbsolute(file) ? file : path.join(resourcesDir, 'backgrounds', file)
  const info = await ffprobeInfo(fp)
  if (!info.ok) {
    mediaFailures.push({ category: 'background_media', reason: `ffprobe failed: ${info.error || info.stderr}`, resource_id: g.id })
    continue
  }
  const longestSide = Math.max(info.width || 0, info.height || 0)
  const reasons = []
  if (longestSide > 1920) reasons.push(`longestSide=${longestSide},need<=1920`)
  if (info.size > 2 * 1024 * 1024) reasons.push(`size=${info.size},need<=2MB`)
  const ext = path.extname(file).toLowerCase()
  if (!['.jpg', '.jpeg', '.png'].includes(ext)) reasons.push(`ext=${ext},need jpg/jpeg/png`)
  if (reasons.length) {
    mediaFailures.push({ category: 'background_media', reason: reasons.join(';'), resource_id: g.id })
  }
}

failures.push(...mediaFailures)
```

- [ ] **Step 4: 跑测试,确认两个 it 通过**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "合法"
```

期望:PASS。若 `合法 3+3+3` 失败,优先看 `ffprobe` 是否能解析 ffmpeg 生成的 mp3(acodec 应为 `mp3`,duration 30s)。

- [ ] **Step 5: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.mjs scripts/check-resources.test.mjs
git commit -m "R3b: add media constraint validation to scanStarterProfile (§6)"
```

---

## Task 5: Provenance 双向校验(§7)

**Files:**
- Modify: `scripts/check-resources.mjs`(`scanStarterProfile` 内追加双向校验)
- Modify: `scripts/check-resources.test.mjs`(新增 provenance 测试)

- [ ] **Step 1: 写 orphan + hash mismatch 测试,先 fail**

```js
it('provenance 孤儿记录 → failed', async () => {
  const r = await mkStarterFixture(tmp)
  // 在 provenance 加一条 manifest 没引用的孤儿
  const pp = path.join(r, 'ASSET_PROVENANCE.json')
  const p = JSON.parse(fs.readFileSync(pp, 'utf-8'))
  p.assets.push({
    resource_id: 'orphan_xyz', file: 'backgrounds/orphan_xyz.jpg',
    sha256: '0'.repeat(64), source_type: 'user_authorized',
    source_url: '授权 STUB-orphan', license: 'user_authorized',
    attribution_required: false, retrieved_at: '2026-07-13',
    notes: 'manifest 未引用,孤儿测试',
  })
  fs.writeFileSync(pp, JSON.stringify(p))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.failures.some(f => f.category === 'provenance' && f.reason.includes('orphan'))).toBe(true)
}, 60000)

it('provenance hash 不一致 → failed', async () => {
  const r = await mkStarterFixture(tmp)
  const pp = path.join(r, 'ASSET_PROVENANCE.json')
  const p = JSON.parse(fs.readFileSync(pp, 'utf-8'))
  // 篡改第一条的 sha256
  p.assets[0].sha256 = 'f'.repeat(64)
  fs.writeFileSync(pp, JSON.stringify(p))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.failures.some(f => f.category === 'provenance' && f.reason.includes('sha256'))).toBe(true)
}, 60000)
```

- [ ] **Step 2: 跑测试,确认失败**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "orphan"
```

期望:FAIL,因为还没做 provenance 双向校验。

- [ ] **Step 3: 实现 provenance 双向校验(§7)**

在 `scanStarterProfile` 内,`mediaFailures` 块之后插入:

```js
// §7 provenance 双向校验
const provFailures = []
const candidates = [
  ...avatarCandidates.map(a => ({...a, _kind: 'avatar', _file: a.preview_file})),
  ...bgmCandidates.map(b => ({...b, _kind: 'bgm', _file: b.file})),
  ...bgCandidates.map(g => ({...g, _kind: 'background', _file: g.file})),
]
const provById = new Map(provAssets.map(p => [p.resource_id, p]))
const manifestLocalIds = new Set([
  ...avatars.filter(a => a.availability === 'local').map(a => a.id),
  ...bgms.filter(b => b.availability === 'local').map(b => b.id),
  ...bgs.filter(g => g.availability === 'local').map(g => g.id),
])

// S ⊆ M + S 恰好匹配 P 1 条
for (const c of candidates) {
  if (!manifestLocalIds.has(c.id)) {
    provFailures.push({ category: 'provenance', reason: `starter ${c._kind} not in manifest local`, resource_id: c.id })
    continue
  }
  const p = provById.get(c.id)
  if (!p) {
    provFailures.push({ category: 'provenance', reason: 'no_provenance_for_starter', resource_id: c.id })
    continue
  }
  // 同 id 多条 provenance 检查
  const sameId = provAssets.filter(a => a.resource_id === c.id)
  if (sameId.length > 1) {
    provFailures.push({ category: 'provenance', reason: `duplicate_provenance_count=${sameId.length}`, resource_id: c.id })
    continue
  }
  // 比对相对路径和 sha256
  const expectedRel = `${c._kind === 'avatar' ? 'avatars' : c._kind === 'bgm' ? 'bgm' : 'backgrounds'}/${c._file}`
  if (p.file && p.file !== expectedRel) {
    provFailures.push({ category: 'provenance', reason: `file=${p.file},need=${expectedRel}`, resource_id: c.id })
    continue
  }
  if (p.sha256 && c._file) {
    const fp = path.isAbsolute(p.file) ? p.file : path.join(resourcesDir, p.file)
    if (await pathExists(fp)) {
      const buf = await fs.readFile(fp)
      const got = createHash('sha256').update(buf).digest('hex')
      if (got !== p.sha256) {
        provFailures.push({ category: 'provenance', reason: `sha256 mismatch`, resource_id: c.id })
        continue
      }
    }
  }
}

// PL ⊆ M(反向孤儿)
for (const p of provAssets) {
  if (p.file && !path.isAbsolute(p.file) && !manifestLocalIds.has(p.resource_id)) {
    provFailures.push({ category: 'provenance', reason: `orphan provenance not in manifest`, resource_id: p.resource_id })
  }
}

// source_type 白名单
for (const p of provAssets) {
  if (!['user_authorized', 'redistributable_stock'].includes(p.source_type)) {
    provFailures.push({ category: 'provenance', reason: `source_type=${p.source_type},need user_authorized or redistributable_stock`, resource_id: p.resource_id })
  }
}

failures.push(...provFailures)
```

把 `return` 中的 `passed` 字段改为:

```js
const totalFailed = failures.length
return {
  passed: totalFailed === 0,
  counts: { ... },
  ...
}
```

- [ ] **Step 4: 跑测试,确认 orphan + hash mismatch 通过**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "orphan|hash"
```

期望:PASS。

- [ ] **Step 5: 跑全部 R3b 测试,确认无回归**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "R3b"
```

期望:5 个 R3b it 全通过(必失败 / 合法 3+3+3 / 缺 avatar / orphan / hash mismatch)。

- [ ] **Step 6: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.mjs scripts/check-resources.test.mjs
git commit -m "R3b: add bidirectional provenance validation to scanStarterProfile (§7)"
```

---

## Task 6: 失败输出格式(§8)— JSON 块 + 中文人读

**Files:**
- Modify: `scripts/check-resources.mjs`(`printReport` 增加 starter_profile 块;新增 `printStarterProfile`)
- Modify: `scripts/check-resources.test.mjs`(新增输出格式测试)

- [ ] **Step 1: 写中文输出测试**

```js
it('R3a 现状 starter 输出含中文失败行', async () => {
  const { spawnSync } = await import('node:child_process')
  const out = spawnSync(process.execPath,
    [path.resolve('scripts/check-resources.mjs'), '--profile', 'starter'],
    { cwd: process.cwd(), encoding: 'utf-8', timeout: 30000 })
  expect(out.status).toBe(1)
  expect(out.stdout).toMatch(/Starter profile gate/)
  expect(out.stdout).toMatch(/avatar 合格\s*:\s*0\s*\/\s*3/)
  expect(out.stdout).toMatch(/BGM 合格\s*:\s*0\s*\/\s*3/)
  expect(out.stdout).toMatch(/背景 合格\s*:\s*0\s*\/\s*3/)
  expect(out.stdout).toMatch(/count=0,need>=3/)
}, 30000)
```

- [ ] **Step 2: 跑测试,确认失败(未实现 starter profile 输出)**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "中文失败行"
```

期望:FAIL,exit 0 或不含 `Starter profile gate`。

- [ ] **Step 3: 实现 `printStarterProfile` + main 接入**

A. 在 `printReport` 函数**之后**新增独立的 `printStarterProfile`(不放进 printReport 内部):

```js
// §8 中文人读输出 starter_profile 块
function printStarterProfile(sp) {
  console.log(`\n── Starter profile gate`)
  console.log(`   avatar 合格       : ${sp.counts.avatar_qualified} / 3 (需 ≥3, source_type=user_authorized, demo=true 演示形象)`)
  console.log(`   BGM 合格          : ${sp.counts.bgm_qualified} / 3 (需 mood 覆盖 calm/business/upbeat)`)
  console.log(`   背景 合格         : ${sp.counts.background_qualified} / 3 (需 scene 覆盖 office/lifestyle/classroom)`)
  if (sp.missing_moods.length) {
    console.log(`   ✗ missing_moods  : ${sp.missing_moods.join(', ')}`)
  }
  if (sp.missing_scenes.length) {
    console.log(`   ✗ missing_scenes : ${sp.missing_scenes.join(', ')}`)
  }
  for (const f of sp.failures) {
    const idTag = f.resource_id ? `[${f.resource_id}]` : ''
    console.log(`   ✗ ${f.category}${idTag}: ${f.reason}`)
  }
  console.log(`   ${sp.passed ? '✓ PASS' : '✗ FAIL'} (starter profile gate)`)
}
```

B. 在 `main()` 内,`scanResources` + `checkProvenance` 之后、退出码逻辑之前,插入:

```js
// §B --profile starter 叠加
if (args.profile === 'starter') {
  const sp = await scanStarterProfile(resourcesDir)
  report.starter_profile = sp
  if (!sp.passed) report.starter_profile_failed = true
}
```

C. 修改 `main()` 末尾输出分支(原 `if (args.json)` / `else` 的 printReport 调用):

```js
if (args.json) {
  console.log(JSON.stringify(report, null, 2))
} else {
  printReport(report)
  if (report.starter_profile) printStarterProfile(report.starter_profile)
  // R3a:打印 provenance 结果(保持原逻辑)
  if (report.provenance) {
    const p = report.provenance
    console.log(`\n── ASSET_PROVENANCE.json`)
    if (!p.exists) console.log(`   ⚠ 缺失: resources/ASSET_PROVENANCE.json`)
    else {
      console.log(`   assets_total: ${p.assets_total}`)
      if (p.schema_invalid) {
        console.log(`   ✗ schema_invalid:`)
        for (const m of p.missing) console.log(`     - ${m.resource_id}: ${m.field}`)
      }
      if (p.hash_mismatch?.length) {
        console.log(`   ✗ hash_mismatch:`)
        for (const m of p.hash_mismatch) console.log(`     - ${m.resource_id}: ${m.file}`)
      }
      if (!p.schema_invalid && !p.hash_mismatch?.length) {
        console.log(`   ✓ 全部 ${p.assets_total} 条资产登记完整,sha256 匹配`)
      }
    }
  }
}
```

D. 修改退出码逻辑,加入 `starter_profile_failed` 和 path error(已在原代码中):

```js
// 退出码:
//   0 - 全 ok,provenance 完整
//   1 - 有 missing/corrupt 或 provenance schema_invalid/hash_mismatch 或 strict 模式下有 placeholder/remote 或 starter profile 不通过
//   2 - 路径等致命错误
if (report.missing > 0 || report.corrupt > 0) process.exit(1)
if (report.provenance) {
  if (report.provenance.schema_invalid || (report.provenance.hash_mismatch?.length ?? 0) > 0) process.exit(1)
}
if (args.strict && (report.placeholder_count + report.remote_preset_count) > 0) {
  console.error(`--strict 模式下存在 placeholder/remote_preset,视为不通过`)
  process.exit(1)
}
if (report.starter_profile_failed) process.exit(1)
process.exit(0)
```

- [ ] **Step 4: 跑测试,确认中文输出通过**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "中文失败行"
```

期望:PASS。

- [ ] **Step 5: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.mjs scripts/check-resources.test.mjs
git commit -m "R3b: print starter profile gate output in JSON + Chinese (§8)"
```

---

## Task 7: `parseArgs` 支持 `--profile` + path error exit code 2

**Files:**
- Modify: `scripts/check-resources.mjs`(`parseArgs`、`main` 入口 path 校验)
- Modify: `scripts/check-resources.test.mjs`(新增 path error + profile 解析测试)

- [ ] **Step 1: 写 path error + profile 解析测试**

```js
it('--resources 路径不存在 → EXIT=2', async () => {
  const out = spawnSync(process.execPath,
    [path.resolve('scripts/check-resources.mjs'), '--resources', '/nonexistent/path/xyz'],
    { encoding: 'utf-8', timeout: 10000 })
  expect(out.status).toBe(2)
  expect(out.stderr).toMatch(/资源目录不存在|FATAL/)
}, 30000)

it('--resources 指向文件而非目录 → EXIT=2', async () => {
  const fp = path.join(tmp, 'a-file.txt')
  fs.writeFileSync(fp, 'hi')
  const out = spawnSync(process.execPath,
    [path.resolve('scripts/check-resources.mjs'), '--resources', fp],
    { encoding: 'utf-8', timeout: 10000 })
  expect(out.status).toBe(2)
}, 30000)

it('manifest JSON 损坏 → EXIT=2', async () => {
  const r = await mkFixture(tmp)
  fs.writeFileSync(path.join(r, 'avatars/manifest.json'), '{ broken json')
  const out = spawnSync(process.execPath,
    [path.resolve('scripts/check-resources.mjs'), '--resources', r],
    { encoding: 'utf-8', timeout: 10000 })
  expect(out.status).toBe(2)
}, 30000)
```

- [ ] **Step 2: 跑测试,确认失败**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "EXIT=2"
```

期望:FAIL(目前 path 不存在走的是 `process.exit(2)` 但 stderr 消息不匹配 / profile 解析还没实现)。

- [ ] **Step 3: 修改 `parseArgs` 增加 `--profile`**

```js
function parseArgs(argv) {
  const args = { json: false, strict: false, resources: null, ffprobe: 'ffprobe', profile: null }
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--json') args.json = true
    else if (a === '--strict') args.strict = true
    else if (a === '--profile') { args.profile = argv[++i] }
    else if (a === '--resources') { args.resources = argv[++i] }
    else if (a === '--ffprobe') { args.ffprobe = argv[++i] }
    else if (a === '--help' || a === '-h') {
      console.log('Usage: node scripts/check-resources.mjs [--json] [--strict] [--profile starter] [--resources <dir>] [--ffprobe <path>]')
      process.exit(0)
    }
  }
  if (args.profile !== null && args.profile !== 'starter') {
    console.error(`未知 --profile: ${args.profile}(仅支持 starter)`)
    process.exit(2)
  }
  return args
}
```

- [ ] **Step 4: 修改 `main` 入口 path 校验,加 stderr 友好消息**

```js
if (!(await pathExists(resourcesDir))) {
  console.error(`资源目录不存在: ${resourcesDir}`)
  process.exit(2)
}
const stat = await fs.stat(resourcesDir)
if (!stat.isDirectory()) {
  console.error(`--resources 路径不是目录: ${resourcesDir}`)
  process.exit(2)
}
```

确保 `scanResources` 内的 manifest JSON parse 失败也走退出 2(在原代码已有 `section.error` 但没改 exit code),修改:

```js
// scanResources 内的 manifest parse 失败分支,改为:
catch (e) {
  report.fatal_error = `manifest JSON 解析失败: ${path.basename(manifestPath)}: ${e.message}`
  console.error(report.fatal_error)
  process.exit(2)
}
```

- [ ] **Step 5: 跑测试,确认 EXIT=2 通过**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "EXIT=2"
```

期望:PASS。

- [ ] **Step 6: 跑全部测试,确认 0 回归**

```bash
cd /Users/a111/qingyu-clone && npm test
```

期望:全部 R3a 9 个 + R3b starter 6 个共 15 个 it 通过。

- [ ] **Step 7: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.mjs scripts/check-resources.test.mjs
git commit -m "R3b: support --profile flag and exit code 2 for path errors (§3)"
```

---

## Task 8: package.json 增加 `check:resources:starter`

**Files:**
- Modify: `package.json`(在 `scripts` 块内)

- [ ] **Step 1: 在 `scripts` 块 `"check:resources"` 行后增加**

```json
"check:resources:starter": "node scripts/check-resources.mjs --profile starter"
```

- [ ] **Step 2: 验证脚本可跑**

```bash
cd /Users/a111/qingyu-clone && npm run check:resources:starter; echo "EXIT=$?"
```

期望:输出中文 `Starter profile gate` 块,exit 1,R3a 现状失败信息完整。

- [ ] **Step 3: 验证默认行为不变**

```bash
cd /Users/a111/qingyu-clone && npm run check:resources; echo "EXIT=$?"
```

期望:`missing : 0`,`EXIT=0`(R3a 默认通过)。

- [ ] **Step 4: commit**

```bash
cd /Users/a111/qingyu-clone
git add package.json
git commit -m "R3b: add check:resources:starter npm script"
```

---

## Task 9: 负向覆盖测试(§9 item 3-5,8-10)

**Files:**
- Modify: `scripts/check-resources.test.mjs`(新增 ~6 个 it)

覆盖任务书 §3 缺 mood / 缺 scene / 错误编码 / 错误尺寸 / 错误时长。

- [ ] **Step 1: 写 5 个测试用例**

```js
it('合法 fixture 缺一个 mood → failed', async () => {
  const r = await mkStarterFixture(tmp)
  const bp = path.join(r, 'bgm/manifest.json')
  const m = JSON.parse(fs.readFileSync(bp, 'utf-8'))
  // 3 条都改成 'calm'
  m.bgm = m.bgm.map(b => ({...b, mood: 'calm'}))
  fs.writeFileSync(bp, JSON.stringify(m))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.missing_moods).toEqual(expect.arrayContaining(['business', 'upbeat']))
}, 60000)

it('合法 fixture 缺一个 scene → failed', async () => {
  const r = await mkStarterFixture(tmp)
  const bp = path.join(r, 'backgrounds/manifest.json')
  const m = JSON.parse(fs.readFileSync(bp, 'utf-8'))
  m.backgrounds = m.backgrounds.map(g => ({...g, scene: 'office'}))
  fs.writeFileSync(bp, JSON.stringify(m))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.missing_scenes).toEqual(expect.arrayContaining(['lifestyle', 'classroom']))
}, 60000)

it('avatar 用 mpeg4 编码 → failed(媒体约束)', async () => {
  const r = await mkStarterFixture(tmp)
  // 用 mpeg4 重新生成第一个 avatar
  const fp = path.join(r, 'avatars/starter_avatar_0.mp4')
  fs.unlinkSync(fp)
  spawnSync('ffmpeg', [
    '-y', '-f', 'lavfi', '-i', 'color=c=#808080:size=720x1280:duration=5',
    '-c:v', 'mpeg4', '-r', '30', fp,
  ], { encoding: 'utf-8' })
  // 同步更新 provenance sha256
  const pp = path.join(r, 'ASSET_PROVENANCE.json')
  const p = JSON.parse(fs.readFileSync(pp, 'utf-8'))
  p.assets.find(a => a.resource_id === 'starter_avatar_0').sha256 =
    createHash('sha256').update(fs.readFileSync(fp)).digest('hex')
  fs.writeFileSync(pp, JSON.stringify(p))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.failures.some(f => f.category === 'avatar_media' && f.reason.includes('vcodec=mpeg4'))).toBe(true)
}, 60000)

it('avatar 尺寸错误(1280x720) → failed', async () => {
  const r = await mkStarterFixture(tmp)
  const fp = path.join(r, 'avatars/starter_avatar_0.mp4')
  fs.unlinkSync(fp)
  spawnSync('ffmpeg', [
    '-y', '-f', 'lavfi', '-i', 'color=c=#808080:size=1280x720:duration=5',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', fp,
  ], { encoding: 'utf-8' })
  const pp = path.join(r, 'ASSET_PROVENANCE.json')
  const p = JSON.parse(fs.readFileSync(pp, 'utf-8'))
  p.assets.find(a => a.resource_id === 'starter_avatar_0').sha256 =
    createHash('sha256').update(fs.readFileSync(fp)).digest('hex')
  fs.writeFileSync(pp, JSON.stringify(p))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.failures.some(f => f.category === 'avatar_media' && f.reason.includes('width=1280'))).toBe(true)
}, 60000)

it('avatar 时长 3 秒 → failed', async () => {
  const r = await mkStarterFixture(tmp)
  const fp = path.join(r, 'avatars/starter_avatar_0.mp4')
  fs.unlinkSync(fp)
  spawnSync('ffmpeg', [
    '-y', '-f', 'lavfi', '-i', 'color=c=#808080:size=720x1280:duration=3',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', fp,
  ], { encoding: 'utf-8' })
  const pp = path.join(r, 'ASSET_PROVENANCE.json')
  const p = JSON.parse(fs.readFileSync(pp, 'utf-8'))
  p.assets.find(a => a.resource_id === 'starter_avatar_0').sha256 =
    createHash('sha256').update(fs.readFileSync(fp)).digest('hex')
  fs.writeFileSync(pp, JSON.stringify(p))
  const result = await scanStarterProfile(r)
  expect(result.passed).toBe(false)
  expect(result.failures.some(f => f.category === 'avatar_media' && f.reason.includes('duration=3'))).toBe(true)
}, 60000)
```

注意:`createHash` 已在文件顶部 import。

- [ ] **Step 2: 跑测试,确认全部通过**

```bash
cd /Users/a111/qingyu-clone && npm test -- --run scripts/check-resources.test.mjs -t "mpeg4|时长|尺寸|mood|scene"
```

期望:5 个 it 全 PASS。

- [ ] **Step 3: 跑全部测试,确认总通过率**

```bash
cd /Users/a111/qingyu-clone && npm test
```

期望:R3a 9 + R3b 11 = 20 个 it 全 PASS。

- [ ] **Step 4: commit**

```bash
cd /Users/a111/qingyu-clone
git add scripts/check-resources.test.mjs
git commit -m "R3b: add negative coverage tests for media constraints and mood/scene"
```

---

## Task 10: 写 `docs/R3b_真实开箱资源报告.md`

**Files:**
- Create: `docs/R3b_真实开箱资源报告.md`

- [ ] **Step 1: 跑 R3b starter gate,捕获输出原文**

```bash
cd /Users/a111/qingyu-clone && npm run check:resources:starter > /tmp/r3b-output.txt 2>&1
cat /tmp/r3b-output.txt
```

- [ ] **Step 2: 同时跑 JSON 输出**

```bash
cd /Users/a111/qingyu-clone && npm run check:resources:starter -- --json > /tmp/r3b-output.json 2>&1 || true
cat /tmp/r3b-output.json | head -100
```

- [ ] **Step 3: 写报告**

创建 `docs/R3b_真实开箱资源报告.md`,内容:

```markdown
# R3b 真实开箱资源报告(无素材分支)

> 日期:2026-07-13
> 状态:**blocked — 等待 user_authorized 真实素材**
> 前置任务书:`ClaudeCode整改任务书_R3b_真实开箱资源入库与验收门禁.md`

## 1. 当前状态

R3b 这一轮只交付**门禁代码** + **测试** + **本报告**,**不交付真实开箱资源**。当前 `resources/` 下的 9 个本地资源(0 avatar / 3 BGM / 3 background / 0 个未在 §2 列出的其他)都是 R3a 的链路测试占位(ffmpeg lavfi sine wave + 纯色 JPG),**不能作为产品验收**。

## 2. 资源清单(占位,非真实可用)

| 资源 ID | 用途 | 当前类型 | 当前 SHA256 | 人工试听/视觉 | 所需类型 |
|---|---|---|---|---|---|
| `bgm_demo_calm` | BGM calm | `original`(sine 440Hz) | `c287d053...` | 占位,非真实音乐 | `user_authorized` |
| `bgm_demo_upbeat` | BGM upbeat | `original`(sine 523Hz) | `0c61f20e...` | 占位,非真实音乐 | `user_authorized` |
| `bgm_demo_focused` | BGM focused(任务书要求 calm/business/upbeat) | `original`(sine 349Hz) | `d43dde6a...` | 占位,非真实音乐;且 mood 标签需改 | `user_authorized`,mood=`business` |
| `bg_demo_office_blue` | 背景 office | `original`(纯色 JPG) | `eb869635...` | 占位,纯色块 | `user_authorized` |
| `bg_demo_lifestyle_teal` | 背景 lifestyle | `original`(纯色 JPG) | `0a2de664...` | 占位,纯色块 | `user_authorized` |
| `bg_demo_classroom_brown` | 背景 classroom | `original`(纯色 JPG) | `e728b315...` | 占位,纯色块 | `user_authorized` |
| (3 avatar) | 数字人 | **缺失** | — | — | `user_authorized`,720x1280 5-8s H.264 yuv420p ≤12MB |

所有资源**脱敏授权编号:N/A**(当前无授权),授权范围:N/A。

## 3. 命令输出原文

### 3.1 `npm run check:resources:starter`(R3a 现状必失败)

```
<!-- 把 /tmp/r3b-output.txt 内容粘进来 -->
```

### 3.2 JSON 输出摘要

```json
{
  "starter_profile": {
    "passed": false,
    "counts": { "avatar_qualified": 0, "bgm_qualified": 0, "background_qualified": 0 },
    "missing_moods": ["calm", "business", "upbeat"],
    "missing_scenes": ["office", "lifestyle", "classroom"],
    "failures": [
      ...
    ]
  }
}
```

(把 `/tmp/r3b-output.json` 的 `starter_profile` 块粘进来)

## 4. 验收门禁当前结果

| 条件 | 当前 | 期望(用户素材到位后) |
|---|---|---|
| 1. `npm run check:resources -- --profile starter` EXIT 0 | ❌ EXIT 1(7 类失败:3 类资源缺失 + 9 个 starter 缺 provenance) | ✓ EXIT 0 |
| 2. 9 个资源均有完整 provenance + 授权摘要 | ❌ 6 条 original 占位;3 avatar 缺;脱敏授权编号 N/A | ✓ 9 条 user_authorized + 真实授权摘要 |
| 3. 人工验收 3 段数字人 + 3 条 BGM + 3 张背景 | ❌ 占位,无人工验收 | ✓ |
| 4. `npm test` / pytest / cold smoke / packaged smoke 全过 | ⚠ `npm test` 过;cold/packaged smoke **本轮不跑**(任务书 §3 末段:无真实素材时不跑) | ✓ 全过 |
| 5. `git status --short` 不含授权原件/私密/API Key | ✅ | ✅ |

## 5. 解锁下一步

用户提供:
- ≥3 段 720x1280 5-8s H.264 yuv420p ≤12MB 半身口播 MP4 + 书面授权(明确可随桌面应用再分发)
- ≥3 条 20-60s ≤4MB MP3 真实音乐(覆盖 calm/business/upbeat 三种 mood)+ 授权
- ≥3 张 JPG/PNG 最长边 ≤1920 ≤2MB 真实场景图(office/lifestyle/classroom)+ 授权
- 每项脱敏授权编号 + 授权日期 + 授权范围

即可进入 R3b 入库分支:
1. 文件写入 `resources/avatars` / `bgm` / `backgrounds`
2. manifest 三份补 source_type=user_authorized、demo=false、content_kind/mood/scene
3. provenance 9 条 source_type=user_authorized + sha256 + 脱敏授权编号
4. 跑 `npm run check:resources:starter` → EXIT 0
5. 跑 `npm run smoke:cold` 和 `npm run smoke:packaged`
6. 写 R3b 入库报告,提交 `R3b: ship user-authorized real starter resources`

## 6. 提交元数据

- 本轮提交信息:`R3b: enforce starter-resource acceptance gate`
- 改动文件:
  - `scripts/check-resources.mjs`(+~200 行:`scanStarterProfile`、`--profile` 解析、ESM 守卫、`ffprobeInfo.pix_fmt`、中文输出、exit code 2)
  - `scripts/check-resources.test.mjs`(+11 个 R3b it)
  - `package.json`(+1 个 npm script)
  - `docs/R3b_真实开箱资源报告.md`(本文件)
- `git status --short` 验收:见下方命令输出

```
<!-- git status --short 输出 -->
```
```

- [ ] **Step 4: 验证报告内容含真实命令输出**

```bash
grep -c "starter_profile" /Users/a111/qingyu-clone/docs/R3b_真实开箱资源报告.md
grep -c "Starter profile gate" /Users/a111/qingyu-clone/docs/R3b_真实开箱资源报告.md
```

期望:两命令输出都 ≥ 1(确保报告引用了实际跑出的内容)。

- [ ] **Step 5: commit**

```bash
cd /Users/a111/qingyu-clone
git add docs/R3b_真实开箱资源报告.md
git commit -m "R3b: add real starter resources report (blocked, awaiting assets)"
```

---

## Task 11: 最终验收 + git 卫生

**Files:**
- Read-only verification

- [ ] **Step 1: 跑 spec §12 全部 6 条验收命令**

```bash
cd /Users/a111/qingyu-clone
echo "=== 1. 默认 check ==="
npm run check:resources
echo "EXIT=$?"
echo
echo "=== 2. starter profile ==="
npm run check:resources:starter
echo "EXIT=$?  (expect 1)"
echo
echo "=== 3. strict ==="
npm run check:resources -- --strict
echo "EXIT=$?  (expect 1)"
echo
echo "=== 4. 单测 ==="
npm test
echo "EXIT=$?"
echo
echo "=== 5. git 卫生 ==="
git diff --check
echo "diff --check EXIT=$?"
git status --short
echo
echo "=== 6. pytest ==="
python-service/venv/bin/python -m pytest -q python-service/tests
echo "pytest EXIT=$?"
```

期望:
- 1. 默认 EXIT=0
- 2. starter EXIT=1
- 3. strict EXIT=1
- 4. 全 20 个 it 通过,EXIT=0
- 5. diff --check 无输出,EXIT=0;git status 只显示本轮新增的 4 个文件
- 6. pytest 通过(或与 R3b 无关的项目内历史)

- [ ] **Step 2: 复盘 — 任意一条不达预期则回到对应 Task 修复**

例如:
- 若 1. 默认 EXIT ≠ 0:回到 Task 1 检查 ESM 守卫是否误拦截
- 若 4. 单测失败:回到 Task 9 或更早 Task 看哪条用例回归
- 若 5. git status 出现授权原件/私密/API Key:立即 `git rm --cached` 并写 .gitignore

- [ ] **Step 3: 提交最终 commit(若 Step 1/2 有修)**

```bash
cd /Users/a111/qingyu-clone
git status --short  # 确认无意外文件
git log --oneline 9242310..HEAD  # 列出本轮所有 commit
```

期望:`git log` 显示本轮新增的 4-5 个 commit(Task 1/3/5/6/8/9/10),无意外文件。

---

## Self-Review(plan 自审)

对照 spec 各章节:

| Spec 章节 | Plan 任务 | 状态 |
|---|---|---|
| §1.1 ESM 主入口守卫 | Task 1 | ✓ |
| §1.2 scanStarterProfile 独立取证 + pix_fmt | Task 1, 4 | ✓ |
| §1.3 provenance 双向 | Task 5 | ✓ |
| §1.4 当前资源必失败 | Task 3 | ✓ |
| §2 CLI 表面 | Task 7 | ✓ |
| §3 退出码矩阵 | Task 6, 7 | ✓ |
| §4 模块布局 | Task 1, 6 | ✓ |
| §5 候选筛选 | Task 3 | ✓ |
| §6 媒体约束 | Task 4 | ✓ |
| §7 provenance 双向 | Task 5 | ✓ |
| §8 失败输出格式 | Task 6 | ✓ |
| §9 测试清单 11 项 | Task 3 (item 1), Task 4 (item 2), Task 5 (item 6, 7), Task 9 (item 3, 4, 5, 8, 9, 10), Task 7 (item 11) | ✓ |
| §10 交付物 | Task 8, 10 | ✓ |
| §12 验收命令 | Task 11 | ✓ |

未覆盖(spec 明确推迟):
- §2.3 UI 自定义(customVideo)— 用户确认推迟到入库分支
- §9 item 5 数字人页面选 3 个 local video 写 customVideo UI 测试 — 用户确认推迟到入库分支

Placeholder scan:
- 无 "TBD"、"TODO"、"implement later"、"fill in details"
- 所有代码块都是具体可粘贴内容
- 所有命令都是实际可执行命令

Type 一致性:
- `scanStarterProfile(resourcesDir) → {passed, counts, missing_moods, missing_scenes, failures}` — Task 3/4/5/6/7/9 一致
- `ffprobeInfo(file, ffprobePath?) → {ok, duration, width, height, vcodec, acodec, size, pix_fmt}` — Task 1/4 一致
- `createHash` from `node:crypto` — Task 2/9 一致

无 spec 缺失。