'use strict'

const fs = require('fs')
const path = require('path')

const DB_FILES = ['qingyu.db', 'provider_accounts.db', 'jobs.db', 'projects.db']

function fileHasData(file) {
  try { return fs.statSync(file).size > 0 } catch { return false }
}

/**
 * R4-1 数据目录兼容：旧版 Python 写入 userData/db，主进程写入 userData 根目录。
 * 绝不覆盖根目录现有库；只在根库缺失时恢复，并始终保留旧库备份供人工核对。
 */
function migrateLegacyDbLayout(userData, now = new Date()) {
  const legacyDir = path.join(userData, 'db')
  if (!fs.existsSync(legacyDir)) return { migrated: [], backedUp: [] }

  const migrationsDir = path.join(userData, 'migrations')
  const markerPath = path.join(migrationsDir, 'legacy-db-layout-v1.json')
  let prior = {}
  try { prior = JSON.parse(fs.readFileSync(markerPath, 'utf8')) } catch {}
  const stamp = now.toISOString().replace(/[:.]/g, '-')
  const backupDir = path.join(migrationsDir, `legacy-db-${stamp}`)
  const migrated = []
  const backedUp = []
  const fingerprints = {}

  for (const name of DB_FILES) {
    const legacy = path.join(legacyDir, name)
    if (!fileHasData(legacy)) continue

    const stat = fs.statSync(legacy)
    const fingerprint = `${stat.size}:${stat.mtimeMs}`
    fingerprints[name] = fingerprint

    if (prior.files?.[name] !== fingerprint) {
      fs.mkdirSync(backupDir, { recursive: true })
      fs.copyFileSync(legacy, path.join(backupDir, name))
      backedUp.push(name)
    }

    const target = path.join(userData, name)
    if (!fileHasData(target)) {
      fs.copyFileSync(legacy, target)
      migrated.push(name)
    }
  }

  if (Object.keys(fingerprints).length) {
    fs.mkdirSync(migrationsDir, { recursive: true })
    fs.writeFileSync(markerPath, JSON.stringify({ version: 1, files: fingerprints }, null, 2))
  }

  return { migrated, backedUp }
}

module.exports = { migrateLegacyDbLayout }
