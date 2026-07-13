/**
 * R3a 资源真实性检查测试
 * 覆盖:
 *  - 合法最小 resources fixture 默认检查 EXIT=0
 *  - local 文件缺失时 EXIT=1
 *  - remote voice 不因无 sample_file 变成 missing
 *  - provenance 缺失 / hash 不符时检查失败
 *  - ASSET_PROVENANCE.json schema(source_type 白名单 + 必填字段)
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import fsp from 'node:fs/promises'
import path from 'node:path'
import os from 'node:os'
import { createHash } from 'node:crypto'
import { scanStarterProfile } from '../scripts/check-resources.mjs'

const CHECK = path.resolve('scripts/check-resources.mjs')

function runCheck(args, cwd) {
  return spawnSync(process.execPath, [CHECK, ...args], {
    cwd: cwd ?? process.cwd(),
    encoding: 'utf-8',
    timeout: 30000,
  })
}

// 工具:创建合法最小 resources fixture
async function mkFixture(tmp) {
  const r = path.join(tmp, 'resources')
  await fsp.mkdir(path.join(r, 'avatars'), { recursive: true })
  await fsp.mkdir(path.join(r, 'bgm'), { recursive: true })
  await fsp.mkdir(path.join(r, 'backgrounds'), { recursive: true })
  await fsp.mkdir(path.join(r, 'voices'), { recursive: true })

  // avatars: 1 local mp4(720x1280 5s)用 ffmpeg 生成
  // 注:此 fixture 用 ffmpeg 生成最小合法 MP4(720x1280,2 秒,约 30KB)
  const mp4 = path.join(r, 'avatars', 'avatar_demo.mp4')
  const ffmpeg = spawnSync('ffmpeg', [
    '-y', '-f', 'lavfi', '-i', 'color=c=#888888:size=720x1280:duration=2',
    '-frames:v', '60',
    '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
    mp4,
  ], { encoding: 'utf-8' })
  if (ffmpeg.status !== 0) throw new Error('ffmpeg 不可用:' + ffmpeg.stderr.slice(-200))

  await fsp.writeFile(path.join(r, 'avatars', 'manifest.json'), JSON.stringify({
    avatars: [{
      id: 'avatar_demo', name: '演示',
      preview_file: 'avatar_demo.mp4', media_type: 'video',
      availability: 'local', demo: true,
    }],
  }))

  // bgm: 1 mp3(30s sine)
  const mp3 = path.join(r, 'bgm', 'bgm_demo.mp3')
  spawnSync('ffmpeg', [
    '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=30',
    '-c:a', 'libmp3lame', '-b:a', '96k', mp3,
  ], { encoding: 'utf-8' })
  await fsp.writeFile(path.join(r, 'bgm', 'manifest.json'), JSON.stringify({
    bgm: [{ id: 'bgm_demo', name: '演示', file: 'bgm_demo.mp3', demo: true }],
  }))

  // backgrounds: 1 color + 1 image
  const jpg = path.join(r, 'backgrounds', 'bg_demo.jpg')
  spawnSync('ffmpeg', [
    '-y', '-f', 'lavfi', '-i', 'color=c=#888888:size=1080x1920:duration=1',
    '-frames:v', '1', jpg,
  ], { encoding: 'utf-8' })
  await fsp.writeFile(path.join(r, 'backgrounds', 'manifest.json'), JSON.stringify({
    backgrounds: [
      { id: 'bg_pure', name: '纯白', type: 'color', color: '#FFFFFF' },
      { id: 'bg_demo', name: '演示', type: 'image', file: 'bg_demo.jpg', demo: true },
    ],
  }))

  // voices: 8 remote preset(无 sample_file → 不算 missing)
  const voices = []
  for (let i = 0; i < 8; i++) {
    voices.push({ id: `voice_${i}`, name: `远端 ${i}`, provider: 'minimax', voice_id: `minimax_${i}` })
  }
  await fsp.writeFile(path.join(r, 'voices', 'manifest.json'), JSON.stringify({ voices }))

  // provenance: 3 条
  function sha256(file) {
    return createHash('sha256').update(fs.readFileSync(file)).digest('hex')
  }
  const prov = {
    assets: [
      { resource_id: 'avatar_demo', file: 'avatars/avatar_demo.mp4', sha256: sha256(mp4),
        source_type: 'original', source_url: 'original', license: '原创',
        attribution_required: false, retrieved_at: '2026-07-12',
        notes: 'ffmpeg color filter 生成,无版权风险' },
      { resource_id: 'bgm_demo', file: 'bgm/bgm_demo.mp3', sha256: sha256(mp3),
        source_type: 'original', source_url: 'original', license: '原创',
        attribution_required: false, retrieved_at: '2026-07-12',
        notes: 'ffmpeg sine wave,无版权风险' },
      { resource_id: 'bg_demo', file: 'backgrounds/bg_demo.jpg', sha256: sha256(jpg),
        source_type: 'original', source_url: 'original', license: '原创',
        attribution_required: false, retrieved_at: '2026-07-12',
        notes: 'ffmpeg color filter,无版权风险' },
    ],
  }
  await fsp.writeFile(path.join(r, 'ASSET_PROVENANCE.json'), JSON.stringify(prov, null, 2))
  return r
}

// 工具:创建合法 starter resources fixture(3+3+3 + provenance)
// 仅在 tmp 下生成,不污染项目 resources/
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

describe('check-resources R3a', () => {
  let tmp
  beforeEach(async () => { tmp = await fsp.mkdtemp(path.join(os.tmpdir(), 'check-res-test-')) })
  afterEach(async () => { if (tmp) await fsp.rm(tmp, { recursive: true, force: true }) })

  it('合法最小 fixture 默认 EXIT=0', async () => {
    const r = await mkFixture(tmp)
    const out = runCheck(['--resources', r], tmp)
    expect(out.status).toBe(0)
    expect(out.stdout).toMatch(/missing\s*:\s*0/)
    expect(out.stdout).toMatch(/corrupt\s*:\s*0/)
    expect(out.stdout).toMatch(/ASSET_PROVENANCE\.json/)
    expect(out.stdout).toMatch(/sha256 匹配/)
  }, 30000)

  it('合法 fixture 默认 EXIT=0 但 --strict EXIT=1(placeholder/remote)', async () => {
    const r = await mkFixture(tmp)
    const out = runCheck(['--resources', r, '--strict'], tmp)
    expect(out.status).toBe(1)
  }, 30000)

  it('local 文件缺失时 EXIT=1', async () => {
    const r = await mkFixture(tmp)
    // 删掉 bgm_demo.mp3,manifest 仍指向它
    fs.unlinkSync(path.join(r, 'bgm', 'bgm_demo.mp3'))
    const out = runCheck(['--resources', r], tmp)
    expect(out.status).toBe(1)
    expect(out.stdout).toMatch(/missing\s*:\s*[1-9]/)
    expect(out.stdout).toMatch(/bgm_demo/)
  }, 30000)

  it('remote voice 无 sample_file 不算 missing', async () => {
    const r = await mkFixture(tmp)
    const out = runCheck(['--resources', r], tmp)
    expect(out.stdout).toMatch(/voices.*remote=8/)
    expect(out.stdout).toMatch(/remote_preset 远端 : 8/)
  }, 30000)

  it('provenance 缺失 → EXIT=1', async () => {
    const r = await mkFixture(tmp)
    fs.unlinkSync(path.join(r, 'ASSET_PROVENANCE.json'))
    const out = runCheck(['--resources', r], tmp)
    expect(out.status).toBe(1)
    expect(out.stdout).toMatch(/缺失:.*ASSET_PROVENANCE\.json/)
  }, 30000)

  it('provenance hash 不符 → EXIT=1', async () => {
    const r = await mkFixture(tmp)
    // 篡改 bgm 的 sha256
    const provPath = path.join(r, 'ASSET_PROVENANCE.json')
    const prov = JSON.parse(fs.readFileSync(provPath, 'utf-8'))
    prov.assets[1].sha256 = '0'.repeat(64)  // 错的 sha256
    fs.writeFileSync(provPath, JSON.stringify(prov))
    const out = runCheck(['--resources', r], tmp)
    expect(out.status).toBe(1)
    expect(out.stdout).toMatch(/hash_mismatch/)
    expect(out.stdout).toMatch(/bgm_demo/)
  }, 30000)

  it('provenance schema 缺字段 → EXIT=1', async () => {
    const r = await mkFixture(tmp)
    const provPath = path.join(r, 'ASSET_PROVENANCE.json')
    const prov = JSON.parse(fs.readFileSync(provPath, 'utf-8'))
    delete prov.assets[0].license  // 缺必填字段
    fs.writeFileSync(provPath, JSON.stringify(prov))
    const out = runCheck(['--resources', r], tmp)
    expect(out.status).toBe(1)
    expect(out.stdout).toMatch(/schema_invalid/)
  }, 30000)

  it('provenance source_type 不在白名单 → EXIT=1', async () => {
    const r = await mkFixture(tmp)
    const provPath = path.join(r, 'ASSET_PROVENANCE.json')
    const prov = JSON.parse(fs.readFileSync(provPath, 'utf-8'))
    prov.assets[0].source_type = 'pirated'
    fs.writeFileSync(provPath, JSON.stringify(prov))
    const out = runCheck(['--resources', r], tmp)
    expect(out.status).toBe(1)
    expect(out.stdout).toMatch(/source_type_invalid/)
  }, 30000)

  it('项目根 resources 真实跑通(missing=0, corrupt=0, provenance 完整)', () => {
    // 不隔离 tmp,直接对项目 resources 跑默认检查
    const out = runCheck([], process.cwd())
    expect(out.stdout).toMatch(/missing\s*:\s*0/)
    expect(out.stdout).toMatch(/corrupt\s*:\s*0/)
    expect(out.stdout).toMatch(/sha256 匹配/)
    // strict 模式下应 EXIT=1(remote/placeholder 仍存在)
    const outStrict = runCheck(['--strict'], process.cwd())
    expect(outStrict.status).toBe(1)
  }, 30000)
})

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

  it('合法 3+3+3 fixture 的 starter profile 通过，CLI 输出 JSON', async () => {
    const r = await mkStarterFixture(tmp)
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(true)
    expect(result.counts).toEqual({ avatar_qualified: 3, bgm_qualified: 3, background_qualified: 3 })
    const out = runCheck(['--resources', r, '--profile', 'starter', '--json'], tmp)
    expect(out.status).toBe(0)
    expect(JSON.parse(out.stdout).starter_profile.passed).toBe(true)
  }, 30000)

  it('starter profile 对 provenance 孤儿记录失败', async () => {
    const r = await mkStarterFixture(tmp)
    const provenancePath = path.join(r, 'ASSET_PROVENANCE.json')
    const provenance = JSON.parse(fs.readFileSync(provenancePath, 'utf-8'))
    provenance.assets.push({ ...provenance.assets[0], resource_id: 'orphan', file: 'avatars/orphan.mp4' })
    fs.writeFileSync(provenancePath, JSON.stringify(provenance))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.failures).toEqual(expect.arrayContaining([
      expect.objectContaining({ category: 'provenance', resource_id: 'orphan' }),
    ]))
  }, 30000)

  it('starter profile 对 starter 资产 hash 不一致失败', async () => {
    const r = await mkStarterFixture(tmp)
    const provenancePath = path.join(r, 'ASSET_PROVENANCE.json')
    const provenance = JSON.parse(fs.readFileSync(provenancePath, 'utf-8'))
    provenance.assets[0].sha256 = '0'.repeat(64)
    fs.writeFileSync(provenancePath, JSON.stringify(provenance))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.failures).toEqual(expect.arrayContaining([
      expect.objectContaining({ category: 'provenance', resource_id: 'starter_avatar_0' }),
    ]))
  }, 30000)

  it('starter profile 在合法 fixture 全部 mood 重复时报告 missing mood', async () => {
    const r = await mkStarterFixture(tmp)
    const bgmPath = path.join(r, 'bgm/manifest.json')
    const manifest = JSON.parse(fs.readFileSync(bgmPath, 'utf-8'))
    manifest.bgm = manifest.bgm.map((entry) => ({ ...entry, mood: 'calm' }))
    fs.writeFileSync(bgmPath, JSON.stringify(manifest))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.missing_moods).toEqual(expect.arrayContaining(['business', 'upbeat']))
    expect(result.failures.map((f) => f.reason).join('\n')).toMatch(/mood|scene|missing/)
  }, 30000)

  it('starter profile 在合法 fixture 全部 scene 重复时报告 missing scene', async () => {
    const r = await mkStarterFixture(tmp)
    const backgroundPath = path.join(r, 'backgrounds/manifest.json')
    const manifest = JSON.parse(fs.readFileSync(backgroundPath, 'utf-8'))
    manifest.backgrounds = manifest.backgrounds.map((entry) => ({ ...entry, scene: 'office' }))
    fs.writeFileSync(backgroundPath, JSON.stringify(manifest))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.missing_scenes).toEqual(expect.arrayContaining(['lifestyle', 'classroom']))
  }, 30000)

  it('starter profile 检测 avatar 视频编码错误（非 h264）', async () => {
    const r = await mkStarterFixture(tmp)
    const avatarFile = path.join(r, 'avatars/starter_avatar_0.mp4')
    fs.unlinkSync(avatarFile)
    const regen = spawnSync('ffmpeg', [
      '-y', '-f', 'lavfi', '-i', 'color=c=#808080:size=720x1280:duration=5',
      '-c:v', 'mpeg4', '-r', '30', avatarFile,
    ], { encoding: 'utf-8' })
    if (regen.status !== 0) throw new Error('ffmpeg mpeg4 regen failed: ' + regen.stderr.slice(-200))
    const provenancePath = path.join(r, 'ASSET_PROVENANCE.json')
    const provenance = JSON.parse(fs.readFileSync(provenancePath, 'utf-8'))
    provenance.assets.find((a) => a.resource_id === 'starter_avatar_0').sha256 =
      createHash('sha256').update(fs.readFileSync(avatarFile)).digest('hex')
    fs.writeFileSync(provenancePath, JSON.stringify(provenance))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.failures).toEqual(expect.arrayContaining([
      expect.objectContaining({ category: 'avatar_media', resource_id: 'starter_avatar_0', reason: expect.stringMatching(/vcodec|h264/) }),
    ]))
  }, 30000)

  it('starter profile 检测 avatar 视频尺寸错误（非 720x1280）', async () => {
    const r = await mkStarterFixture(tmp)
    const avatarFile = path.join(r, 'avatars/starter_avatar_1.mp4')
    fs.unlinkSync(avatarFile)
    const regen = spawnSync('ffmpeg', [
      '-y', '-f', 'lavfi', '-i', 'color=c=#808080:size=1280x720:duration=5',
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', avatarFile,
    ], { encoding: 'utf-8' })
    if (regen.status !== 0) throw new Error('ffmpeg size regen failed: ' + regen.stderr.slice(-200))
    const provenancePath = path.join(r, 'ASSET_PROVENANCE.json')
    const provenance = JSON.parse(fs.readFileSync(provenancePath, 'utf-8'))
    provenance.assets.find((a) => a.resource_id === 'starter_avatar_1').sha256 =
      createHash('sha256').update(fs.readFileSync(avatarFile)).digest('hex')
    fs.writeFileSync(provenancePath, JSON.stringify(provenance))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.failures).toEqual(expect.arrayContaining([
      expect.objectContaining({ category: 'avatar_media', resource_id: 'starter_avatar_1', reason: expect.stringMatching(/720x1280|size/) }),
    ]))
  }, 30000)

  it('starter profile 检测 avatar 视频时长错误（3 秒，应为 5-8）', async () => {
    const r = await mkStarterFixture(tmp)
    const avatarFile = path.join(r, 'avatars/starter_avatar_2.mp4')
    fs.unlinkSync(avatarFile)
    const regen = spawnSync('ffmpeg', [
      '-y', '-f', 'lavfi', '-i', 'color=c=#808080:size=720x1280:duration=3',
      '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-r', '30', avatarFile,
    ], { encoding: 'utf-8' })
    if (regen.status !== 0) throw new Error('ffmpeg duration regen failed: ' + regen.stderr.slice(-200))
    const provenancePath = path.join(r, 'ASSET_PROVENANCE.json')
    const provenance = JSON.parse(fs.readFileSync(provenancePath, 'utf-8'))
    provenance.assets.find((a) => a.resource_id === 'starter_avatar_2').sha256 =
      createHash('sha256').update(fs.readFileSync(avatarFile)).digest('hex')
    fs.writeFileSync(provenancePath, JSON.stringify(provenance))
    const result = await scanStarterProfile(r)
    expect(result.passed).toBe(false)
    expect(result.failures).toEqual(expect.arrayContaining([
      expect.objectContaining({ category: 'avatar_media', resource_id: 'starter_avatar_2', reason: expect.stringMatching(/duration|5-8/) }),
    ]))
  }, 30000)
})
