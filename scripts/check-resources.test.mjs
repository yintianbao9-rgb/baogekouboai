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
  const { createHash } = await import('node:crypto')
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