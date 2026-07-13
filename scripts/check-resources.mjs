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
  const args = { json: false, strict: false, profile: null, resources: null, ffprobe: 'ffprobe', error: null }
  for (let i = 2; i < argv.length; i++) {
    const a = argv[i]
    if (a === '--json') args.json = true
    else if (a === '--strict') args.strict = true
    else if (a === '--profile') {
      const profile = argv[++i]
      if (profile !== 'starter') args.error = `不支持的 profile: ${profile ?? '(missing)'}`
      else args.profile = profile
    }
    else if (a === '--resources') {
      args.resources = argv[++i]
      if (!args.resources) args.error = '--resources 缺少目录参数'
    }
    else if (a === '--ffprobe') {
      args.ffprobe = argv[++i]
      if (!args.ffprobe) args.error = '--ffprobe 缺少可执行文件参数'
    }
    else if (a === '--help' || a === '-h') {
      console.log('Usage: node scripts/check-resources.mjs [--json] [--strict] [--profile starter] [--resources <dir>] [--ffprobe <path>]')
      process.exit(0)
    }
    else args.error = `未知参数: ${a}`
  }
  return args
}

// ─── 工具函数 ────────────────────────────────────
async function pathExists(p) {
  try { await fs.access(p); return true } catch { return false }
}

async function ffprobeInfo(file, executable = 'ffprobe') {
  return new Promise((resolve) => {
    const proc = spawn(executable, ['-v', 'quiet', '-print_format', 'json', '-show_format', '-show_streams', file], { timeout: 15000 })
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
        const probe = await ffprobeInfo(filePath, args.ffprobe)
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

// ─── R3b starter 资源门禁 ──────────────────────────
async function scanStarterProfile(resourcesDir, ffprobe = 'ffprobe') {
  const failures = []
  const requiredMoods = ['calm', 'business', 'upbeat']
  const requiredScenes = ['office', 'lifestyle', 'classroom']
  const readJson = async (file) => JSON.parse(await fs.readFile(file, 'utf-8'))
  const assetPath = (directory, file) => path.isAbsolute(file) ? file : path.join(resourcesDir, directory, file)

  let avatars = []
  let bgms = []
  let backgrounds = []
  let provenanceAssets = []
  try {
    avatars = (await readJson(path.join(resourcesDir, 'avatars/manifest.json'))).avatars || []
    bgms = (await readJson(path.join(resourcesDir, 'bgm/manifest.json'))).bgm || []
    backgrounds = (await readJson(path.join(resourcesDir, 'backgrounds/manifest.json'))).backgrounds || []
    provenanceAssets = (await readJson(path.join(resourcesDir, 'ASSET_PROVENANCE.json'))).assets || []
  } catch (error) {
    return {
      passed: false,
      failures: [{ category: 'starter_profile', reason: `无法读取资源清单: ${error.message}`, resource_id: null }],
      counts: { avatar_qualified: 0, bgm_qualified: 0, background_qualified: 0 },
      missing_moods: requiredMoods,
      missing_scenes: requiredScenes,
    }
  }

  const provenanceById = new Map()
  const provenanceByFile = new Map()
  for (const asset of provenanceAssets) {
    const byId = provenanceById.get(asset.resource_id) || []
    byId.push(asset)
    provenanceById.set(asset.resource_id, byId)
    const byFile = provenanceByFile.get(asset.file) || []
    byFile.push(asset)
    provenanceByFile.set(asset.file, byFile)
  }

  const checkProvenance = (item, directory, fileField) => {
    const file = item[fileField]
    const relativeFile = `${directory}/${file}`
    const byId = provenanceById.get(item.id) || []
    const exact = byId.filter((asset) => asset.file === relativeFile)
    if (exact.length !== 1) {
      failures.push({ category: 'provenance', reason: `need exactly one provenance record for ${relativeFile},found=${exact.length}`, resource_id: item.id })
      return false
    }
    const asset = exact[0]
    if (asset.source_type !== item.source_type) {
      failures.push({ category: 'provenance', reason: `source_type mismatch manifest=${item.source_type} provenance=${asset.source_type}`, resource_id: item.id })
      return false
    }
    return { asset, relativeFile }
  }

  const validateHash = async (item, directory, fileField, provenance) => {
    const content = await fs.readFile(assetPath(directory, item[fileField]))
    const actual = createHash('sha256').update(content).digest('hex')
    if (actual !== provenance.asset.sha256) {
      failures.push({ category: 'provenance', reason: `sha256 mismatch file=${provenance.relativeFile}`, resource_id: item.id })
      return false
    }
    return true
  }

  const avatarCandidates = avatars.filter((item) =>
    item.media_type === 'video' && item.availability === 'local' && item.source_type === 'user_authorized' && item.demo === true,
  )
  const bgmCandidates = bgms.filter((item) =>
    item.source_type === 'user_authorized' && item.demo !== true && item.content_kind === 'music',
  )
  const backgroundCandidates = backgrounds.filter((item) =>
    item.type === 'image' && item.source_type === 'user_authorized' && item.demo !== true && item.content_kind === 'real_scene',
  )

  for (const item of bgms) {
    if (!bgmCandidates.includes(item)) {
      failures.push({ category: 'bgm', reason: `not starter candidate: demo=${item.demo} source_type=${item.source_type} content_kind=${item.content_kind}`, resource_id: item.id })
    }
  }
  for (const item of backgrounds.filter((item) => item.type === 'image')) {
    if (!backgroundCandidates.includes(item)) {
      failures.push({ category: 'background', reason: `not starter candidate: demo=${item.demo} source_type=${item.source_type} content_kind=${item.content_kind}`, resource_id: item.id })
    }
  }

  const qualified = { avatar: [], bgm: [], background: [] }
  const mediaRules = [
    { category: 'avatar', items: avatarCandidates, directory: 'avatars', fileField: 'preview_file', check: (info) => [
      info.vcodec === 'h264' || `vcodec=${info.vcodec},need h264`,
      info.pix_fmt === 'yuv420p' || `pix_fmt=${info.pix_fmt},need yuv420p`,
      (info.width === 720 && info.height === 1280) || `size=${info.width}x${info.height},need 720x1280`,
      (info.duration >= 5 && info.duration <= 8) || `duration=${info.duration},need 5-8s`,
      info.size <= 12 * 1024 * 1024 || `size=${info.size},need<=12582912`,
    ] },
    { category: 'bgm', items: bgmCandidates, directory: 'bgm', fileField: 'file', check: (info) => [
      info.acodec === 'mp3' || `acodec=${info.acodec},need mp3`,
      (info.duration >= 20 && info.duration <= 60) || `duration=${info.duration},need 20-60s`,
      info.size <= 4 * 1024 * 1024 || `size=${info.size},need<=4194304`,
    ] },
    { category: 'background', items: backgroundCandidates, directory: 'backgrounds', fileField: 'file', check: (info) => [
      ['mjpeg', 'png'].includes(info.vcodec) || `vcodec=${info.vcodec},need jpeg/png`,
      Math.max(info.width || 0, info.height || 0) <= 1920 || `longest_edge=${Math.max(info.width || 0, info.height || 0)},need<=1920`,
      info.size <= 2 * 1024 * 1024 || `size=${info.size},need<=2097152`,
    ] },
  ]

  for (const rule of mediaRules) {
    for (const item of rule.items) {
      const file = item[rule.fileField]
      if (!file || !(await pathExists(assetPath(rule.directory, file)))) {
        failures.push({ category: `${rule.category}_media`, reason: `missing file field=${rule.fileField}`, resource_id: item.id })
        continue
      }
      const info = await ffprobeInfo(assetPath(rule.directory, file), ffprobe)
      if (!info.ok) {
        failures.push({ category: `${rule.category}_media`, reason: `ffprobe failed: ${info.error || info.stderr || 'unknown'}`, resource_id: item.id })
        continue
      }
      const reasons = rule.check(info).filter((result) => result !== true)
      if (reasons.length) {
        failures.push({ category: `${rule.category}_media`, reason: reasons.join('; '), resource_id: item.id })
        continue
      }
      const provenance = checkProvenance(item, rule.directory, rule.fileField)
      if (!provenance || !(await validateHash(item, rule.directory, rule.fileField, provenance))) continue
      qualified[rule.category].push(item)
    }
  }

  if (qualified.avatar.length < 3) failures.push({ category: 'avatar', reason: `qualified_count=${qualified.avatar.length},need>=3`, resource_id: null })
  if (qualified.bgm.length < 3) failures.push({ category: 'bgm', reason: `qualified_count=${qualified.bgm.length},need>=3`, resource_id: null })
  if (qualified.background.length < 3) failures.push({ category: 'background', reason: `qualified_count=${qualified.background.length},need>=3`, resource_id: null })

  const presentMoods = new Set(qualified.bgm.map((item) => item.mood).filter(Boolean))
  const presentScenes = new Set(qualified.background.map((item) => item.scene).filter(Boolean))
  const missingMoods = requiredMoods.filter((mood) => !presentMoods.has(mood))
  const missingScenes = requiredScenes.filter((scene) => !presentScenes.has(scene))
  for (const mood of missingMoods) failures.push({ category: 'bgm', reason: `missing mood=${mood}`, resource_id: null })
  for (const scene of missingScenes) failures.push({ category: 'background', reason: `missing scene=${scene}`, resource_id: null })

  const manifestRefs = new Set([
    ...avatars.filter((item) => item.preview_file).map((item) => `${item.id}|avatars/${item.preview_file}`),
    ...bgms.filter((item) => item.file).map((item) => `${item.id}|bgm/${item.file}`),
    ...backgrounds.filter((item) => item.type !== 'color' && item.file).map((item) => `${item.id}|backgrounds/${item.file}`),
  ])
  for (const asset of provenanceAssets) {
    if (!manifestRefs.has(`${asset.resource_id}|${asset.file}`)) {
      failures.push({ category: 'provenance', reason: `orphan provenance record file=${asset.file}`, resource_id: asset.resource_id })
    }
  }

  return {
    passed: failures.length === 0,
    failures,
    counts: {
      avatar_qualified: qualified.avatar.length,
      bgm_qualified: qualified.bgm.length,
      background_qualified: qualified.background.length,
    },
    missing_moods: missingMoods,
    missing_scenes: missingScenes,
  }
}

async function main() {
  const args = parseArgs(process.argv)
  if (args.error) {
    console.error(`参数错误: ${args.error}`)
    process.exit(2)
  }
  const resourcesDir = args.resources
    ? path.resolve(args.resources)
    : path.join(PROJECT_ROOT, 'resources')

  if (!(await pathExists(resourcesDir))) {
    console.error(`资源目录不存在: ${resourcesDir}`)
    process.exit(2)
  }

  const report = await scanResources(resourcesDir, args)
  await checkProvenance(resourcesDir, report)
  if (args.profile === 'starter') report.starter_profile = await scanStarterProfile(resourcesDir, args.ffprobe)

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
    if (report.starter_profile) {
      const starter = report.starter_profile
      console.log(`\n── starter profile: ${starter.passed ? 'PASS' : 'FAIL'}`)
      console.log(`   avatar=${starter.counts.avatar_qualified} bgm=${starter.counts.bgm_qualified} background=${starter.counts.background_qualified}`)
      for (const failure of starter.failures) console.log(`   - [${failure.category}] ${failure.resource_id ?? '-'}: ${failure.reason}`)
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
  if (report.starter_profile && !report.starter_profile.passed) process.exit(1)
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
