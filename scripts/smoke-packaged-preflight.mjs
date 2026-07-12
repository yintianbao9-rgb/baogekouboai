/**
 * R2-fix2a preflight + cleanup library
 *
 * 纯函数库,可被 vitest 直接 import。
 * 不抛任何 SmokeStageError(U10):仅抛自身定义的 PreflightError,由调用方做转换。
 *
 * 主要职责:
 *  - run_id 生成
 *  - ownership marker 读写 + 严格验证(run_id/pid/created_at)
 *  - process.kill(pid, 0) 探测 PID 存活(U9,禁拼 shell)
 *  - better-sqlite3 读 jobs.db(消除 sqlite3 CLI 漂移)
 *  - console.ndjson 解析 + 白名单阻断
 *  - stale tmpdir 三重验证(ownership + minAge + ownerPidDead)
 *  - 端口探测(纯 Node net,禁拼 shell)
 *  - 临时目录清理(默认删本轮,可选 --clean-evidence)
 *  - 15888 陌生 LISTEN PID 报告(仅报告,不 SIGKILL)
 */
'use strict'

import { randomBytes } from 'node:crypto'
import fs from 'node:fs'
import fsp from 'node:fs/promises'
import path from 'node:path'
import os from 'node:os'
import net from 'node:net'
import { execSync } from 'node:child_process'
import { createInterface } from 'node:readline'
import Database from 'better-sqlite3'

// ── U10:preflight 独立错误类 ──────────────────────────
export class PreflightError extends Error {
  constructor(code, reason, details = {}) {
    super(`${code}: ${reason}`)
    this.name = 'PreflightError'
    this.code = code
    this.reason = reason
    this.details = details
  }
}

// ── 常量 ────────────────────────────────────────
export const MIN_STALE_AGE_MS = 60 * 60 * 1000  // 1 小时

// console error 白名单(常见无害错误)
export const CONSOLE_ERROR_ALLOWLIST = [
  /^Download the React DevTools/i,
  /^Vue Devtools/i,
  /^\[HMR\]/,
  /^Failed to load resource.*favicon/i,
  // 真实 App 可能输出 vue-router / ant-design-vue 内部无害 warning(注意:smoke 校验 level===3 error)
]

// ── run_id ───────────────────────────────────────
export function generateRunId() {
  const ts = Math.floor(Date.now() / 1000).toString(36)
  const rand = randomBytes(6).toString('hex')
  return `${ts}-${rand}`
}

// ── ownership marker ────────────────────────────
export function writeOwnerMarker(dir, { runId, pid, command = '', argv = null }) {
  const marker = {
    run_id: runId,
    pid,
    created_at: new Date().toISOString(),
    command,
    argv: argv ? argv.slice(0, 10) : null,
  }
  fs.mkdirSync(dir, { recursive: true })
  fs.writeFileSync(path.join(dir, '.smoke-owner.json'),
    JSON.stringify(marker, null, 2))
  return marker
}

export function readOwnerMarker(dir) {
  const p = path.join(dir, '.smoke-owner.json')
  if (!fs.existsSync(p)) return { valid: false, reason: 'no_marker' }
  let marker
  try { marker = JSON.parse(fs.readFileSync(p, 'utf-8')) }
  catch (e) { return { valid: false, reason: `parse_fail: ${e.message}` } }

  // U9:严格三字段验证
  if (typeof marker.run_id !== 'string' || !marker.run_id) {
    return { valid: false, reason: 'missing_or_invalid_run_id' }
  }
  if (typeof marker.pid !== 'number' || !Number.isInteger(marker.pid) || marker.pid <= 0) {
    return { valid: false, reason: 'missing_or_invalid_pid' }
  }
  if (typeof marker.created_at !== 'string' || !marker.created_at) {
    return { valid: false, reason: 'missing_or_invalid_created_at' }
  }
  if (Number.isNaN(new Date(marker.created_at).getTime())) {
    return { valid: false, reason: 'invalid_created_at_format' }
  }
  return { valid: true, marker }
}

// ── U9:process.kill(pid, 0) ──────────────────────
export function isOwnerPidAlive(pid) {
  try {
    process.kill(pid, 0)
    return { alive: true }
  } catch (e) {
    if (e.code === 'ESRCH') return { alive: false }
    if (e.code === 'EPERM') return { alive: true }  // 进程存在但无权限,认为活着
    // 未知错误(含 TypeError / 非法 PID / 权限之外的 syscall 错)→ skip(alive=false)
    return { alive: false, error: e.message, code: e.code || 'UNKNOWN', unknown: true }
  }
}

// ── stale tmpdir 三重验证 ────────────────────────
export function classifyStaleDirs(dirs, { minAgeMs = MIN_STALE_AGE_MS, now = Date.now() } = {}) {
  const safe = []
  const skipped = []
  for (const dir of dirs) {
    const markerRes = readOwnerMarker(dir)
    if (!markerRes.valid) {
      skipped.push({ dir, reason: markerRes.reason })
      continue
    }
    const age = now - new Date(markerRes.marker.created_at).getTime()
    if (age < minAgeMs) {
      skipped.push({ dir, reason: `too_young (${Math.round(age / 60000)}min < ${Math.round(minAgeMs / 60000)}min)` })
      continue
    }
    const aliveRes = isOwnerPidAlive(markerRes.marker.pid)
    if (aliveRes.alive) {
      skipped.push({ dir, reason: `owner_pid_alive (pid=${markerRes.marker.pid}${aliveRes.error ? `, err=${aliveRes.error}` : ''})` })
      continue
    }
    safe.push(dir)
  }
  return { safe, skipped }
}

export function removeSafeStaleDirs(safe) {
  const removed = []
  const failures = []
  for (const dir of safe) {
    try {
      fs.rmSync(dir, { recursive: true, force: true })
      removed.push(dir)
    } catch (e) {
      failures.push({ dir, error: e.message })
    }
  }
  return { removed, failures }
}

// ── 端口探测(纯 Node net,U9 禁拼 shell) ────────────
export async function isPortBusy(port, timeoutMs = 300, host = '127.0.0.1') {
  return new Promise((resolve) => {
    const socket = net.createConnection({ port, host })
    let done = false
    const finish = (v) => {
      if (done) return
      done = true
      try { socket.destroy() } catch {}
      resolve(v)
    }
    socket.setTimeout(timeoutMs)
    socket.once('connect', () => finish(true))
    socket.once('error', () => finish(false))
    socket.once('timeout', () => finish(false))
  })
}

// 报告用:取 LISTEN PID(失败返回 [])
export async function getPortListenerPids(port) {
  try {
    const out = execSync(`lsof -nP -iTCP:${port} -sTCP:LISTEN -F p 2>/dev/null`,
      { encoding: 'utf-8' })
    return out.split('\n')
      .map(l => /^p(\d+)$/.test(l.trim()) ? parseInt(l.trim().slice(1), 10) : null)
      .filter(n => Number.isInteger(n) && n > 0)
  } catch {
    return []
  }
}

// ── better-sqlite3 jobs.db(U10 仅抛 PreflightError) ─
export function readJobsCount(jobsDbPath) {
  if (!fs.existsSync(jobsDbPath)) {
    return { exists: false, count: null }
  }
  let db
  try {
    db = new Database(jobsDbPath, { readonly: true, fileMustExist: true })
  } catch (e) {
    throw new PreflightError('JOBS_READ_FAIL', `better-sqlite3 打开 ${jobsDbPath} 失败: ${e.message}`,
      { path: jobsDbPath })
  }
  try {
    let row
    try {
      row = db.prepare('SELECT COUNT(*) AS c FROM jobs').get()
    } catch (e) {
      throw new PreflightError('JOBS_READ_FAIL',
        `${jobsDbPath} 不可读或无 jobs 表: ${e.message}`,
        { path: jobsDbPath })
    }
    if (!row || typeof row.c !== 'number') {
      throw new PreflightError('JOBS_READ_FAIL',
        `${jobsDbPath} 的 jobs 表 COUNT(*) 返回 ${JSON.stringify(row)}`,
        { path: jobsDbPath, row })
    }
    return { exists: true, count: row.c }
  } finally {
    try { db.close() } catch {}
  }
}

export function snapshotJobsDb(jobsDbPath) {
  if (!fs.existsSync(jobsDbPath)) {
    return { exists: false, count: null, mtime: null, size: null }
  }
  const stat = fs.statSync(jobsDbPath)
  return { ...readJobsCount(jobsDbPath), mtime: stat.mtimeMs, size: stat.size }
}

// ── console.ndjson 解析 ─────────────────────────
export async function parseConsoleNdjson(filePath) {
  const entries = []
  if (!fs.existsSync(filePath)) {
    return entries  // 空文件 / 不存在 = 空数组
  }
  const stat = fs.statSync(filePath)
  if (stat.size === 0) return entries  // 0 字节 = 钩子刚启用,还没写
  const stream = fs.createReadStream(filePath, { encoding: 'utf-8' })
  const rl = createInterface({ input: stream, crlfDelay: Infinity })
  let lineNum = 0
  for await (const line of rl) {
    lineNum++
    const trimmed = line.trim()
    if (!trimmed) continue
    try {
      entries.push(JSON.parse(trimmed))
    } catch (e) {
      throw new PreflightError('CONSOLE_PARSE_FAIL',
        `console.ndjson line ${lineNum} 解析失败: ${e.message}`,
        { filePath, lineNum, raw: trimmed.slice(0, 200) })
    }
  }
  return entries
}

export function checkConsoleErrors(entries, allowlist = CONSOLE_ERROR_ALLOWLIST) {
  const errors = entries.filter(e => e.level === 3)
  const blocking = errors.filter(e => !allowlist.some(rx => rx.test(e.message || '')))
  return { total: errors.length, blocking }
}

// ── Python PID 定位(lsof + 三签) ──────────────────
export function locatePythonListener(appPid, port = 15888, appPath = null) {
  // 1) lsof LISTEN PID 集合(报告用,不在此函数内 SIGKILL)
  let listenPids = []
  try {
    const out = execSync(`lsof -nP -iTCP:${port} -sTCP:LISTEN -F p`, { encoding: 'utf-8' })
    listenPids = out.split('\n')
      .map(l => l.match(/^p(\d+)$/))
      .filter(Boolean)
      .map(m => parseInt(m[1], 10))
  } catch {
    listenPids = []
  }
  if (listenPids.length === 0) {
    return { ok: false, error: `端口 ${port} 无 LISTEN 进程` }
  }
  // 2) 对每个 LISTEN PID 三签校验
  for (const pid of listenPids) {
    let psOut
    try {
      psOut = execSync(`ps -p ${pid} -o pid=,ppid=,command=`, { encoding: 'utf-8' }).trim()
    } catch {
      continue
    }
    if (!psOut) continue
    const m = psOut.match(/^(\d+)\s+(\d+)\s+(.+)$/)
    if (!m) continue
    const ppid = parseInt(m[2], 10)
    const cmd = m[3]
    if (ppid !== appPid) {
      return {
        ok: false,
        error: `LISTEN PID=${pid} PPID=${ppid} != App PID=${appPid};cmd=${cmd.slice(0, 200)}`,
      }
    }
    if (appPath) {
      const expected = path.join(appPath, 'Contents', 'Resources', 'python-runtime')
      if (!cmd.includes(expected)) {
        return {
          ok: false,
          error: `PID=${pid} cmd 不含 ${expected};actual=${cmd.slice(0, 200)}`,
        }
      }
    }
    return { ok: true, pid, ppid, command: cmd }
  }
  return { ok: false, error: `LISTEN PIDs=[${listenPids.join(',')}] 均无法 ps 查询` }
}

// ── tmpdir 扫描(U2 cleanup-stale) ──────────────────
export async function detectStaleTmpdirs({ pattern = 'qingyu-r2fix1-', parent = os.tmpdir() } = {}) {
  const found = []
  try {
    const entries = await fsp.readdir(parent, { withFileTypes: true })
    for (const e of entries) {
      if (e.isDirectory() && e.name.startsWith(pattern)) {
        found.push(path.join(parent, e.name))
      }
    }
  } catch {}
  return { parent, pattern, found }
}

// ── 录本轮 tmpdir(已 owner marker 验证) ──────────
export async function removeRecordedTmpdirs(dirs) {
  const removed = []
  const failed = []
  for (const dir of dirs) {
    if (!dir) continue
    try {
      await fsp.rm(dir, { recursive: true, force: true })
      removed.push(dir)
    } catch (e) {
      failed.push({ dir, error: e.message })
    }
  }
  return { removed, failed }
}

// ── 默认 evidence 目录 ──────────────────────────
export function defaultEvidenceDir(projectRoot) {
  const base = path.join(projectRoot, 'output', 'playwright', 'r2-fix2')
  fs.mkdirSync(base, { recursive: true })
  const runId = generateRunId()
  const dir = path.join(base, runId)
  fs.mkdirSync(dir, { recursive: true })
  return { runId, dir }
}