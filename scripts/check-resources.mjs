#!/usr/bin/env node
/**
 * R2-F 资源真实性检查
 *
 * 扫描 resources/ 下所有 manifest,校验每个 item 引用到的本地文件是否真的存在。
 *
 * 资源类型分类:
 *   local_asset       本地文件必须存在(avatars.preview_file / bgm.file / backgrounds.file 等)
 *   remote_preset     远程 provider(voices 配 minimax 等)→ 没本地文件是允许的,UI 应标 "需 Provider"
 *   placeholder       配置型(cover-templates/subtitle-styles/scripts-templates/templates)→ 不绑定具体文件,只验 schema
 *
 * 退出码:
 *   0  全部 local_asset 都存在(或资源目录整体为空,无 local_asset 引用)
 *   1  有缺失文件 / ffprobe 失败 / 选项 --strict 下任何问题
 *
 * 用法:
 *   node scripts/check-resources.mjs
 *   node scripts/check-resources.mjs --json
 *   node scripts/check-resources.mjs --strict
 *   node scripts/check-resources.mjs --resources /path/to/resources
 */
'use strict'

import { promises as fs } from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)
const PROJECT_ROOT = path.resolve(__dirname, '..')

// ─── 入参解析 ────────────────────────────────────
function parseArgs(argv) {
  const args = { json: false, strict: false, resources: null, ffprobe: 'ffprobe' }
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--json') args.json = true
    else if (a === '--strict') args.strict = true
    else if (a === '--resources') { args.resources = argv[++i] }
    else if (a === '--ffprobe') { args.ffprobe = argv[++i] }
    else if (a === '--help' || a === '-h') {
      console.log('Usage: node scripts/check-resources.mjs [--json] [--strict] [--resources <dir>] [--ffprobe <path>]')
      process.exit(0)
    }
  }
  return args
}

// ─── 工具函数 ────────────────────────────────────
async function pathExists(p) {
  try { await fs.access(p); return true } catch { return false }
}

async function ffprobeInfo(file) {
  const args = ['-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', file]
  return new Promise((resolve) => {
    const proc = spawn(args.ffprobe ?? 'ffprobe', ['-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', file], { timeout: 15000 })
    let out = ''
    let err = ''
    proc.stdout.on('data', (d) => out += d)
    proc.stderr.on('data', (d) => err += d)
    proc.on('close', (code) => {
      if (code !== 0) resolve({ ok: false, code, stderr: err.slice(-200) })
      else {
        try {
          const parsed = JSON.parse(out)
          const streams = parsed.streams || []
          const video = streams.find((s) => s.codec_type === 'video')
          const audio = streams.find((s) => s.codec_type === 'audio')
          const image = streams.find((s) => s.codec_type === 'video' && (parsed.format?.probe_score ?? 0) >= 5 && (streams.length === 1 && !audio))
          resolve({
            ok: true,
            duration: parseFloat(parsed.format?.duration ?? '0') || 0,
            width: video?.width ?? null,
            height: video?.height ?? null,
            vcodec: video?.codec_name ?? null,
            acodec: audio?.codec_name ?? null,
            size: parseInt(parsed.format?.size ?? '0', 10) || 0,
            pix_fmt: video?.pix_fmt ?? null,
          })
        } catch (e) {
          resolve({ ok: false, error: e.message, stderr: err.slice(-200) })
        }
      }
    })
    proc.on('error', (e) => resolve({ ok: false, error: e.message }))
  })
}

// ─── Manifest schema ─────────────────────────────
const SCHEMAS = [
  {
    file: 'avatars/manifest.json',
    key: 'avatars',
    kind: 'local_asset',
    fields: ['preview_file'],
    fileField: 'preview_file',
    expectedExt: ['.mp4'],
    ffprobeCheck: 'video',
  },
  {
    file: 'voices/manifest.json',
    key: 'voices',
    // voices 有 provider 字段(如 minimax/volcengine): voice_id 是云端 ID,本身可工作。
    // sample_file 只是可选试听,缺失不算 hard fail,但要标 "试听缺失"。
    kind: 'dynamic_preset',
    fields: ['sample_file'],
    fileField: 'sample_file',
    expectedExt: ['.mp3', '.wav'],
    ffprobeCheck: 'audio',
    isRemotePreset: (item) =>
      item.provider && String(item.provider).trim() !== ''
        && String(item.provider).toLowerCase() !== 'local',
    remoteNote: '远端 provider 音色(可工作),sample_file 试听缺失',
  },
  {
    file: 'bgm/manifest.json',
    key: 'bgm',
    kind: 'local_asset',
    fields: ['file'],
    fileField: 'file',
    expectedExt: ['.mp3'],
    ffprobeCheck: 'audio',
  },
  {
    file: 'backgrounds/manifest.json',
    key: 'backgrounds',
    kind: 'mixed', // color 类型不绑文件,image/video 类型必须有 file
    fields: [],
    fileField: 'file',
    expectedExt: ['.png', '.jpg', '.jpeg', '.mp4'],
    ffprobeCheck: null,
  },
  {
    file: 'templates/manifest.json',
    key: 'templates',
    kind: 'placeholder',
    // 只有文件 t1.json 等可选用存在性检查
    fields: [],
    fileField: null,
    expectedExt: [],
    ffprobeCheck: null,
  },
  {
    file: 'cover-templates/manifest.json',
    key: 'templates',
    kind: 'placeholder',
    fields: [],
    fileField: null,
    expectedExt: [],
    ffprobeCheck: null,
  },
  {
    file: 'subtitle-styles/manifest.json',
    key: 'styles',
    kind: 'placeholder',
    fields: [],
    fileField: null,
    expectedExt: [],
    ffprobeCheck: null,
  },
  {
    file: 'scripts-templates/manifest.json',
    key: 'templates',
    kind: 'placeholder',
    fields: [],
    fileField: null,
    expectedExt: [],
    ffprobeCheck: null,
  },
]

// ─── 核心扫描 ────────────────────────────────────
async function scanResources(resourcesDir, args) {
  const report = {
    resources_dir: resourcesDir,
    started_at: new Date().toISOString(),
    sections: [],
    total_items: 0,
    existing: 0,
    missing: 0,
    corrupt: 0,
    missing_files: [],
    corrupt_files: [],
    placeholder_count: 0,
    remote_preset_count: 0,
  }

  for (const schema of SCHEMAS) {
    const section = {
      schema: schema.file,
      kind: schema.kind,
      items: [],
      total: 0,
      existing: 0,
      missing: 0,
      corrupt: 0,
      placeholder: 0,
      remote_preset: 0,
    }
    const manifestPath = path.join(resourcesDir, schema.file)
    if (!(await pathExists(manifestPath))) {
      section.note = 'manifest 不存在'
      report.sections.push(section)
      continue
    }

    let manifest
    try {
      manifest = JSON.parse(await fs.readFile(manifestPath, 'utf-8'))
    } catch (e) {
      section.error = `manifest JSON 解析失败: ${e.message}`
      report.sections.push(section)
      continue
    }

    const items = manifest[schema.key] || []
    section.total = items.length

    for (const item of items) {
      const id = item.id || '(no-id)'
      const entry = {
        id,
        kind: schema.kind,
        status: 'unknown',
        note: '',
      }

      if (schema.kind === 'placeholder') {
        entry.status = 'placeholder'
        entry.note = '纯配置项,不绑定文件'
        section.placeholder++
        report.placeholder_count++
        section.items.push(entry)
        continue
      }

      if (schema.kind === 'mixed') {
        // backgrounds: color 不需要 file;image/video 必须有 file
        if (item.type === 'color') {
          entry.status = 'placeholder'
          entry.note = '纯色背景,无文件'
          section.placeholder++
          report.placeholder_count++
          section.items.push(entry)
          continue
        }
      }

      if (schema.kind === 'dynamic_preset') {
        // voices: 有 provider 字段就视为 remote_preset(voice_id 是云端 ID,可用)
        const isRemote = schema.isRemotePreset ? schema.isRemotePreset(item) : false
        const file = item[schema.fileField]
        if (isRemote) {
          if (file && await pathExists(
            path.isAbsolute(file) ? file : path.join(resourcesDir, path.dirname(schema.file), file),
          )) {
            entry.status = 'ok'
            entry.note = '远端 provider + 本地试听齐备'
            section.remote_preset++
            report.remote_preset_count++
          } else if (file) {
            entry.status = 'remote_preset'
            entry.note = schema.remoteNote || '远端 preset,本地试听缺失'
            section.remote_preset++
            report.remote_preset_count++
          } else {
            entry.status = 'remote_preset'
            entry.note = schema.remoteNote || '远端 preset'
            section.remote_preset++
            report.remote_preset_count++
          }
          section.items.push(entry)
          continue
        }
        // 没有 provider 字段 → 当成本地音色,走 local_asset 校验
      }

      const file = item[schema.fileField]
      if (!file) {
        if (schema.kind === 'remote_preset') {
          entry.status = 'remote_preset'
          entry.note = '远端 provider,无需本地文件'
          section.remote_preset++
          report.remote_preset_count++
          section.items.push(entry)
          continue
        }
        // local_asset 但没 file,视为缺失
        entry.status = 'missing'
        entry.note = `缺少 ${schema.fileField} 字段`
        section.missing++
        report.missing++
        section.items.push(entry)
        continue
      }

      const filePath = path.isAbsolute(file) ? file : path.join(resourcesDir, path.dirname(schema.file), file)
      if (!(await pathExists(filePath))) {
        entry.status = 'missing'
        entry.file_path = filePath
        entry.note = `文件不存在: ${file}`
        section.missing++
        report.missing++
        report.missing_files.push({ schema: schema.file, id, file: filePath })
        section.items.push(entry)
        continue
      }

      // 文件存在,做 ffprobe 检查(只对 local_asset)
      if (schema.kind === 'local_asset' && schema.ffprobeCheck) {
        const probe = await ffprobeInfo(filePath)
        if (!probe.ok) {
          entry.status = 'corrupt'
          entry.file_path = filePath
          entry.note = `ffprobe 失败: ${probe.error || probe.stderr || 'unknown'}`
          section.corrupt++
          report.corrupt++
          report.corrupt_files.push({ schema: schema.file, id, file: filePath })
          section.items.push(entry)
          continue
        }
        entry.status = 'ok'
        entry.file_path = filePath
        entry.file_info = {
          duration: probe.duration, width: probe.width, height: probe.height,
          vcodec: probe.vcodec, acodec: probe.acodec, size: probe.size,
        }
        entry.note = schema.ffprobeCheck === 'video'
          ? `${probe.width}x${probe.height} ${probe.vcodec ?? '?'} ${probe.duration.toFixed(1)}s`
          : `audio ${probe.acodec ?? '?'} ${probe.duration.toFixed(1)}s ${probe.size} bytes`
        section.existing++
        report.existing++
        section.items.push(entry)
        continue
      }

      entry.status = 'ok'
      entry.file_path = filePath
      section.existing++
      report.existing++
      section.items.push(entry)
    }

    report.sections.push(section)
    report.total_items += section.total
  }

  return report
}

// ─── 输出 ──────────────────────────────────────────
function printReport(report) {
  console.log(`\nR2-F 资源真实性检查`)
  console.log(`资源目录: ${report.resources_dir}`)
  console.log(`开始时间: ${report.started_at}\n`)
  for (const s of report.sections) {
    console.log(`── ${s.schema} (${s.kind}) total=${s.total} ok=${s.existing} missing=${s.missing} corrupt=${s.corrupt} placeholder=${s.placeholder} remote=${s.remote_preset} ${s.note || ''}`)
    if (s.error) console.log(`   ERROR: ${s.error}`)
    if (!process.env.CHECK_RESOURCES_VERBOSE) {
      if (s.missing > 0 || s.corrupt > 0) {
        for (const it of s.items) {
          if (it.status === 'missing' || it.status === 'corrupt') {
            console.log(`   - [${it.status}] ${it.id}: ${it.note}`)
          }
        }
      }
    } else {
      for (const it of s.items) {
        console.log(`   - [${it.status}] ${it.id}: ${it.note}`)
      }
    }
  }
  console.log(`\n汇总:`)
  console.log(`  total_items       : ${report.total_items}`)
  console.log(`  existing (本地有)  : ${report.existing}`)
  console.log(`  missing           : ${report.missing}`)
  console.log(`  corrupt           : ${report.corrupt}`)
  console.log(`  placeholder 配置   : ${report.placeholder_count}`)
  console.log(`  remote_preset 远端 : ${report.remote_preset_count}`)
}

// ─── ASSET_PROVENANCE 校验 ──────────────────────────
async function checkProvenance(resourcesDir, report) {
  const provPath = path.join(resourcesDir, 'ASSET_PROVENANCE.json')
  if (!(await pathExists(provPath))) {
    report.provenance = { exists: false, assets_total: 0, missing: [], hash_mismatch: [], schema_invalid: true }
    return
  }
  let prov
  try { prov = JSON.parse(await fs.readFile(provPath, 'utf-8')) }
  catch (e) {
    report.provenance = { exists: true, parse_error: e.message, schema_invalid: true }
    return
  }
  const assets = Array.isArray(prov.assets) ? prov.assets : []
  const required = ['resource_id', 'file', 'sha256', 'source_type', 'source_url', 'license', 'attribution_required', 'retrieved_at']
  const allowedSourceTypes = new Set(['original', 'user_authorized', 'redistributable_stock'])
  const missing = []
  const hashMismatch = []
  let schemaInvalid = false
  for (const a of assets) {
    for (const k of required) {
      if (a[k] === undefined || a[k] === null) {
        missing.push({ resource_id: a.resource_id || '(no-id)', field: k })
        schemaInvalid = true
      }
    }
    if (a.source_type && !allowedSourceTypes.has(a.source_type)) {
      missing.push({ resource_id: a.resource_id, field: 'source_type_invalid' })
      schemaInvalid = true
    }
    if (a.file && a.sha256) {
      const fp = path.isAbsolute(a.file) ? a.file : path.join(resourcesDir, a.file)
      if (await pathExists(fp)) {
        const buf = await fs.readFile(fp)
        const got = createHash('sha256').update(buf).digest('hex')
        if (got !== a.sha256) hashMismatch.push({ resource_id: a.resource_id, file: a.file, expected: a.sha256, actual: got })
      }
    }
  }
  report.provenance = {
    exists: true, assets_total: assets.length,
    schema_invalid: schemaInvalid, missing, hash_mismatch: hashMismatch,
  }
}

// ─── R3b starter 候选筛选(§5)─────────────────────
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
  }
}

async function main() {
  const args = parseArgs(process.argv)
  const resourcesDir = args.resources
    ? path.resolve(args.resources)
    : path.join(PROJECT_ROOT, 'resources')

  if (!(await pathExists(resourcesDir))) {
    console.error(`资源目录不存在: ${resourcesDir}`)
    process.exit(2)
  }

  const report = await scanResources(resourcesDir, args)
  await checkProvenance(resourcesDir, report)

  if (args.json) {
    console.log(JSON.stringify(report, null, 2))
  } else {
    printReport(report)
    // R3a:打印 provenance 结果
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

  // 退出码:
  //   0 - 全 ok,provenance 完整
  //   1 - 有 missing/corrupt 或 provenance schema_invalid/hash_mismatch 或 strict 模式下有 placeholder/remote
  //   2 - 路径等致命错误
  if (report.missing > 0 || report.corrupt > 0) process.exit(1)
  if (report.provenance) {
    if (report.provenance.schema_invalid || (report.provenance.hash_mismatch?.length ?? 0) > 0) process.exit(1)
  }
  if (args.strict && (report.placeholder_count + report.remote_preset_count) > 0) {
    console.error(`--strict 模式下存在 placeholder/remote_preset,视为不通过`)
    process.exit(1)
  }
  process.exit(0)
}

const isMain = import.meta.url === pathToFileURL(process.argv[1] ?? '').href
if (isMain) {
  main().catch((e) => {
    console.error('FATAL:', e.message)
    console.error(e.stack)
    process.exit(2)
  })
}

// 测试可安全 import 任何 export
export { parseArgs, ffprobeInfo, scanResources, checkProvenance, scanStarterProfile }
